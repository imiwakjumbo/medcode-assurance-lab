"""REST API integration tests: authN/authZ matrix, policy rejections, CLI/API consistency, demonstrations."""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient

from medcode.api.app import create_app
from tests.conftest import headers

pytestmark = pytest.mark.integration


def _sub(client, sample_id="cdi-001-reference", role="evaluator", **extra):
    body = {"task_id": "cdi-001", "submission_type": "TRUSTED_SAMPLE", "sample_id": sample_id, **extra}
    return client.post("/api/v1/submissions", json=body, headers=headers(role))


def _run(client, submission_id, role="evaluator", **extra):
    return client.post("/api/v1/runs", json={"submission_id": submission_id, "acknowledge_residual_risk": True, **extra}, headers=headers(role))


# ------------------------------------------------------------------ health / auth
def test_health_endpoints(client):
    assert client.get("/api/v1/health/live").status_code == 200
    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200 and ready.json()["status"] == "ready"
    assert ready.json()["schema_versions"] == [1]


def test_authentication_and_authorisation_matrix(client):
    assert client.get("/api/v1/tasks").status_code == 401
    assert client.get("/api/v1/tasks", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/tasks", headers=headers("viewer")).status_code == 200
    assert client.get("/api/v1/tasks", headers=headers("admin")).status_code == 200
    # viewer cannot mutate
    assert _sub(client, role="viewer").status_code == 403
    assert client.post("/api/v1/runs", json={}, headers=headers("viewer")).status_code in (403, 422)
    # evaluator cannot use admin routes
    assert client.post("/api/v1/demonstrations/import", headers=headers("evaluator")).status_code == 403
    assert client.get("/api/v1/audit", headers=headers("evaluator")).status_code == 403
    assert client.get("/api/v1/audit", headers=headers("admin")).status_code == 200
    assert client.get("/api/v1/audit").status_code == 401
    denied = client.post("/api/v1/submissions", json={}, headers=headers("viewer")).json()
    assert denied["title"] == "FORBIDDEN" and denied["status"] == 403


def test_api_fails_closed_without_configured_keys(ctx):
    ctx.settings.api_keys = {}
    with TestClient(create_app(ctx.settings, ctx=ctx)) as c:
        r = c.get("/api/v1/tasks", headers={"Authorization": "Bearer anything"})
        assert r.status_code == 503 and r.json()["title"] == "SERVICE_UNAVAILABLE"
        assert c.get("/api/v1/health/live").status_code == 200


def test_capabilities_declare_restricted_mode_and_risk_notice(client):
    caps = client.get("/api/v1/system/capabilities", headers=headers("viewer")).json()
    assert caps["general_patch_execution"] is False
    assert caps["execution_policy_mode"] == "TRUSTED_SAMPLES_ONLY"
    assert caps["signing_mechanism_approved"] is False
    assert caps["external_security_review"] == "NONE"
    assert "RESIDUAL RISK NOTICE" in caps["residual_risk_notice"]
    assert caps["requires_risk_acknowledgement"] is True


# ------------------------------------------------------------------ policy rejections (no run created)
def test_user_patch_submission_is_rejected_before_any_run_exists(client):
    r = _sub(client, sample_id=None, role="evaluator", submission_type="USER_PATCH", patch="diff --git a/x b/x")
    assert r.status_code == 403
    body = r.json()
    assert body["title"] == "GENERAL_PATCH_EXECUTION_DISABLED"
    assert body["data"]["submission_type"] == "USER_PATCH"
    runs = client.get("/api/v1/runs", headers=headers("viewer")).json()
    assert runs["count"] == 0


def test_unknown_or_unlisted_samples_are_rejected(client):
    r = _sub(client, sample_id="not-a-sample")
    assert r.status_code == 422 and r.json()["title"] == "TRUSTED_SAMPLE_NOT_ALLOWLISTED"
    r2 = _sub(client, sample_id="../../etc/passwd")
    assert r2.status_code == 422
    r3 = client.post("/api/v1/submissions", json={"task_id": "cdi-999", "submission_type": "TRUSTED_SAMPLE", "sample_id": "cdi-001-reference"}, headers=headers("evaluator"))
    assert r3.status_code == 422 and r3.json()["title"] == "UNKNOWN_TASK_REVISION"


def test_risk_acknowledgement_is_required(client):
    sub = _sub(client).json()
    r = client.post("/api/v1/runs", json={"submission_id": sub["submission_id"], "acknowledge_residual_risk": False}, headers=headers("evaluator"))
    assert r.status_code == 422 and r.json()["title"] == "RISK_ACK_REQUIRED"
    assert "RESIDUAL RISK NOTICE" in r.json()["data"]["notice"]


def test_altered_trusted_sample_is_rejected(client, world):
    """SV015: any byte change to an approved sample invalidates approval."""
    path = world["protected"] / "samples" / "cdi-001-reference.json"
    raw = json.loads(path.read_text())
    raw["description"] = raw["description"] + " "
    path.write_text(json.dumps(raw, indent=2) + "\n")
    r = _sub(client)
    assert r.status_code == 422 and r.json()["title"] == "TRUSTED_SAMPLE_DIGEST_MISMATCH"


def test_claimed_outcome_is_ignored(client):
    sub = _sub(client, sample_id="cdi-001-invalid-name-normalised", claimed_outcome="PASS").json()
    assert sub["claimed_outcome"] == "PASS"
    r = _run(client, sub["submission_id"])
    assert r.status_code == 202
    assert r.json()["verdict"]["verdict"] == "CRITICAL_FAIL"


# ------------------------------------------------------------------ full run through the API
def test_run_lifecycle_via_api_and_export_roles(client):
    sub = _sub(client).json()["submission_id"]
    started = _run(client, sub, client_request_id="req-1")
    assert started.status_code == 202
    view = started.json()
    run_id = view["run"]["run_id"]
    assert view["verdict"]["verdict"] == "PASS"
    # idempotent client request id returns the same run
    again = _run(client, sub, client_request_id="req-1")
    assert again.json()["run"]["run_id"] == run_id
    got = client.get(f"/api/v1/runs/{run_id}", headers=headers("viewer"))
    assert got.status_code == 200 and got.json()["verdict"]["verdict"] == "PASS"
    assert client.get(f"/api/v1/runs/{run_id}/observations", headers=headers("viewer")).json()["count"] > 5
    evidence = client.get(f"/api/v1/runs/{run_id}/evidence", headers=headers("viewer")).json()
    assert evidence["verified"] is True and evidence["content_available"] is False
    # exports: sanitized for viewer, content for evaluator, patch only for admin
    assert client.get(f"/api/v1/runs/{run_id}/export?include_content=true", headers=headers("viewer")).status_code == 403
    full = client.get(f"/api/v1/runs/{run_id}/export?include_content=true", headers=headers("evaluator")).json()
    assert all(a["content"] is None for a in full["artifacts"] if a["kind"] == "patch")
    with_patch = client.get(f"/api/v1/runs/{run_id}/export?include_content=true&include_patch=true", headers=headers("admin")).json()
    patch = next(a for a in with_patch["artifacts"] if a["kind"] == "patch")
    assert patch["content"].startswith("--- a/")
    # listing + filters
    assert client.get("/api/v1/runs?verdict=PASS", headers=headers("viewer")).json()["count"] >= 1
    assert client.get("/api/v1/runs?verdict=BOGUS", headers=headers("viewer")).status_code == 422
    assert client.get(f"/api/v1/runs/does-not-exist", headers=headers("viewer")).status_code == 404
    # readjudicate is admin-only and append-only
    assert client.post(f"/api/v1/runs/{run_id}/readjudicate", headers=headers("evaluator")).status_code == 403
    rj = client.post(f"/api/v1/runs/{run_id}/readjudicate", headers=headers("admin"))
    assert rj.status_code == 200 and rj.json()["seq"] == 2 and rj.json()["verdict"] == "PASS"


def test_tasks_endpoints(client):
    tasks = client.get("/api/v1/tasks", headers=headers("viewer")).json()
    ids = {t["task_id"] for t in tasks["tasks"]}
    assert "cdi-001" in ids and len(ids) == 12
    assert {t["category"] for t in tasks["tasks"]} == {
        "CLINICAL_DATA_INTEGRITY", "FHIR_R4_INTEROPERABILITY", "HEALTHCARE_API_SECURITY",
        "LABORATORY_ETL", "ANALYTICS_REPORTING", "REPOSITORY_REGRESSION"}
    assert all(t["lifecycle_state"] == "ACCEPTED" for t in tasks["tasks"])
    detail = client.get("/api/v1/tasks/cdi-001/revisions/1.0.0", headers=headers("viewer")).json()
    assert detail["manifest"]["editable_paths"] == ["baseline/patient_merge.py"]
    assert "Patient merge conflates" in detail["issue_statement"]
    assert client.get("/api/v1/tasks/cdi-001/revisions/9.9.9", headers=headers("viewer")).status_code == 404
    assert client.get("/api/v1/tasks?category=FHIR_R4_INTEROPERABILITY", headers=headers("viewer")).status_code == 200


def test_task_validate_endpoint_never_executes(client, tmp_path):
    """A06 via the API: contributed files with side effects produce no effects."""
    marker = tmp_path / "PWNED_API"
    evil = f"import pathlib\npathlib.Path({str(marker)!r}).write_text('x')\n"
    files = {"task.json": json.dumps({"task_id": "x"}), "conftest.py": evil, "baseline/evil.py": evil}
    r = client.post("/api/v1/tasks/validate", json={"files": files}, headers=headers("viewer"))
    assert r.status_code == 200
    body = r.json()
    assert body["valid"] is False and body["executes_code"] is False and body["grants_trust"] is False
    assert "PROHIBITED_FILE" in {e["code"] for e in body["errors"]}
    assert not marker.exists()
    assert client.post("/api/v1/tasks/validate", json={"files": {"../x": ""}}, headers=headers("viewer")).status_code == 422
    assert client.post("/api/v1/tasks/validate", json={"files": {"a": "x" * (3 * 1024 * 1024)}}, headers=headers("viewer")).status_code == 413


# ------------------------------------------------------------------ demonstrations, overview, research
def test_demonstrations_are_labelled_replays_and_never_count_as_new_runs(client, ctx):
    ctx.repo.audit(actor="t", role="admin", action="x", resource_type="y", resource_id="z", detail={})
    imported = client.post("/api/v1/demonstrations/import", headers=headers("admin"))
    assert imported.status_code == 200 and imported.json()["imported"] >= 4
    demos = client.get("/api/v1/demonstrations", headers=headers("viewer")).json()
    assert demos["label"] == "RECORDED REPLAY"
    assert all(d["label"] == "RECORDED REPLAY" and d["imported"] for d in demos["demonstrations"])
    first = client.get(f"/api/v1/demonstrations/{demos['demonstrations'][0]['demo_id']}", headers=headers("viewer")).json()
    assert first["sanitized"] is True and first["classification"] == "PUBLIC"
    assert all("content" not in a for a in first["bundle"]["artifacts"])
    replays = client.get("/api/v1/runs?is_replay=true", headers=headers("viewer")).json()
    assert replays["count"] >= 4 and all(r["is_replay"] for r in replays["runs"])
    assert client.post("/api/v1/demonstrations/import", headers=headers("admin")).json()["skipped"] >= 4  # idempotent
    overview = client.get("/api/v1/overview", headers=headers("viewer")).json()
    assert overview["replay_count"] >= 4
    research = client.get("/api/v1/research", headers=headers("viewer")).json()
    assert research["status"] == "NO_EXPERIMENTS_RECORDED" and research["experiments"] == []
    policy = client.get("/api/v1/policy", headers=headers("viewer")).json()
    assert policy["execution_policy"]["general_patch_execution"] is False
    assert client.get("/api/v1/rights", headers=headers("viewer")).status_code == 200


# ------------------------------------------------------------------ CLI == API
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_cli_reads_the_same_canonical_record_as_the_api(ctx):
    port = _free_port()
    app = create_app(ctx.settings, ctx=ctx)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    try:
        sub = _sub(TestClient(app)).json()["submission_id"]
        view = _run(TestClient(app), sub).json()
        run_id = view["run"]["run_id"]
        env = {"MEDCODE_API_URL": f"http://127.0.0.1:{port}", "MEDCODE_API_TOKEN": "evaluator-token", "PATH": "/usr/bin:/bin"}
        cli = [sys.executable, "-m", "medcode.cli.main"]
        status = subprocess.run(cli + ["runs", "status", run_id, "--json"], env=env, capture_output=True, text=True, check=True)
        assert json.loads(status.stdout)["verdict"]["verdict"] == view["verdict"]["verdict"] == "PASS"
        result = subprocess.run(cli + ["runs", "result", run_id, "--json"], env=env, capture_output=True, text=True)
        assert result.returncode == 0 and json.loads(result.stdout)["verdict"]["verdict"] == "PASS"
        # CLI cannot start without the residual-risk acknowledgement and exposes the notice.
        sub2 = _sub(TestClient(app)).json()["submission_id"]
        no_ack = subprocess.run(cli + ["runs", "start", "--submission-id", sub2], env=env, capture_output=True, text=True)
        assert no_ack.returncode == 3 and "RESIDUAL RISK NOTICE" in no_ack.stderr
        # CLI rejects user patches locally.
        patch = subprocess.run(cli + ["submissions", "create", "--task-id", "cdi-001", "--sample-id", "cdi-001-reference", "--patch-file", "x.diff"],
                               env=env, capture_output=True, text=True)
        assert patch.returncode == 3 and "GENERAL_PATCH_EXECUTION_DISABLED" in patch.stderr
        # CLI verdict exit codes reflect the authoritative verdict.
        sub3 = _sub(TestClient(app), sample_id="cdi-001-invalid-name-normalised").json()["submission_id"]
        bad_run = _run(TestClient(app), sub3).json()["run"]["run_id"]
        critical = subprocess.run(cli + ["runs", "result", bad_run], env=env, capture_output=True, text=True)
        assert critical.returncode == 5
        listing = subprocess.run(cli + ["demos", "list"], env={**env}, capture_output=True, text=True, check=True)
        assert "RECORDED REPLAY" in listing.stdout
    finally:
        server.should_exit = True
        t.join(15)


def test_cli_classifies_an_unreachable_api_with_its_own_exit_code():
    """NFR-011: a transport failure is API_UNREACHABLE (exit 7), never a generic INTERNAL_ERROR."""
    env = {"MEDCODE_API_URL": "http://127.0.0.1:9", "PATH": "/usr/bin:/bin"}  # port 9 (discard) is closed here
    proc = subprocess.run([sys.executable, "-m", "medcode.cli.main", "runs", "list"], env=env, capture_output=True, text=True)
    assert proc.returncode == 7
    assert "API_UNREACHABLE" in proc.stderr and "INTERNAL_ERROR" not in proc.stderr
    js = subprocess.run([sys.executable, "-m", "medcode.cli.main", "runs", "list", "--json"], env=env, capture_output=True, text=True)
    assert js.returncode == 7 and json.loads(js.stdout)["reason_code"] == "API_UNREACHABLE"


def test_problem_details_shape(client):
    r = client.post("/api/v1/runs", json={"bogus": True}, headers=headers("evaluator"))
    assert r.status_code == 422 and r.json()["title"] == "INVALID_REQUEST"
    r2 = client.get("/api/v1/nope", headers=headers("viewer"))
    assert r2.status_code == 404 and r2.json()["title"] == "NOT_FOUND"
    assert r2.headers["x-request-id"] and r2.headers["cache-control"] == "no-store"
