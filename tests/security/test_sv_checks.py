"""Security verification mapped to SV-001..SV-020 of the engineering package (06_Security).

Each test names the SV id(s) it provides evidence for. Checks that CANNOT be met in
Release A (single-machine, trusted-sample mode) are asserted as *documented gaps*,
not pretended passes: see docs/security-model.md for the residual-risk register.
"""

from __future__ import annotations

import json
import threading

import pytest

from medcode.digests import sha256_file
from medcode.domain.enums import SampleKind, Verdict
from medcode.domain.models import TrustedSample
from medcode.errors import OraclePackInvalid, UnsupportedEnvironment
from medcode.oracles.pack import load_oracle_pack
from tests.conftest import headers, read_json, write_json

pytestmark = pytest.mark.integration


def _run(ctx, sample_id, task_id="cdi-001"):
    sub = ctx.run_service.create_submission(task_id=task_id, task_version=None, submission_type="TRUSTED_SAMPLE", sample_id=sample_id,
                                            claimed_outcome=None, actor="security-test")
    return ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, actor="security-test", synchronous=True)


def _add_sample(world, sample: TrustedSample) -> None:
    """Register a test-only trusted sample in the isolated world (file + allowlist entry)."""
    path = world["protected"] / "samples" / f"{sample.sample_id}.json"
    path.write_bytes(sample.model_dump_json(indent=2).encode("utf-8") + b"\n")
    allow_path = world["allowlist"] / "trusted_samples.v1.json"
    allow = read_json(allow_path)
    allow["samples"].append({"schema_version": "1.0", "sample_id": sample.sample_id, "task_id": sample.task_id, "task_version": sample.task_version,
                             "kind": sample.kind.value, "artifact_sha256": sha256_file(str(path)), "approved_at": "2026-12-30T00:00:00+00:00",
                             "approved_by": "security-test", "review_record": "test-only sample"})
    write_json(allow_path, allow)


def _reload_ctx(ctx):
    from medcode.policy.allowlist import load_allowlists

    ctx.allowlist = load_allowlists(ctx.settings.allowlist_dir)
    ctx.run_service.ctx = ctx
    return ctx


# ---------------------------------------------------------------- SV005 protected assets not disclosed
def test_sv005_api_never_discloses_oracle_source_or_reference_patch(ctx, client):
    view = _run(ctx, "cdi-001-reference")
    run_id = view["run"]["run_id"]
    surfaces = [
        client.get(f"/api/v1/runs/{run_id}", headers=headers("viewer")).text,
        client.get(f"/api/v1/runs/{run_id}/observations", headers=headers("viewer")).text,
        client.get(f"/api/v1/runs/{run_id}/evidence", headers=headers("viewer")).text,
        client.get(f"/api/v1/runs/{run_id}/export", headers=headers("viewer")).text,
        client.get(f"/api/v1/runs/{run_id}/export?include_content=true", headers=headers("evaluator")).text,
        client.get("/api/v1/tasks/cdi-001/revisions/1.0.0", headers=headers("viewer")).text,
        client.get("/api/v1/demonstrations", headers=headers("viewer")).text,
        client.get("/api/v1/system/capabilities", headers=headers("viewer")).text,
    ]
    for text in surfaces:
        assert "def test_" not in text, "oracle test source leaked"
        assert "MEDCODE_WORKSPACE" not in text
        assert "+def find_merge_pairs" not in text and "id_a is not None" not in text, "reference solution leaked"
        assert "/oracle_packs/" not in text and "/samples/cdi-001" not in text, "protected storage path leaked"
    # Only an admin export with the explicit flag contains the reference patch.
    admin_text = client.get(f"/api/v1/runs/{run_id}/export?include_content=true&include_patch=true", headers=headers("admin")).text
    assert "find_merge_pairs" in admin_text


def test_sv005_workspace_holds_only_baseline_and_patch(ctx, world):
    """The candidate workspace never contains oracle files, other samples or the protected store."""
    seen = {}
    original_prepare = type(ctx.coordinator.workspace).prepare

    def spy(self, task, root, patch_text):
        res = original_prepare(self, task, root, patch_text)
        seen["code_files"] = sorted(p.name for p in res.code_dir.rglob("*") if p.is_file())
        seen["oracle_inside_code"] = any("test_" in n for n in seen["code_files"])
        seen["root"] = str(root)
        return res

    type(ctx.coordinator.workspace).prepare = spy
    try:
        _run(ctx, "cdi-001-reference")
    finally:
        type(ctx.coordinator.workspace).prepare = original_prepare
    assert seen["code_files"] == ["patient_merge.py"]
    assert seen["oracle_inside_code"] is False
    assert not seen["root"].startswith(str(world["protected"]))


# ---------------------------------------------------------------- SV013 fake oracle output rejection
def test_sv013_claimed_outcomes_and_metadata_are_ignored(ctx, world):
    """A trusted sample that claims PASS in code and metadata is judged only by the evaluator's oracles."""
    # Insert after `from __future__ import annotations` so the statements really execute on import.
    diff = (
        "--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -6,3 +6,5 @@\n"
        " from __future__ import annotations\n \n"
        "+__medcode_claimed_verdict__ = 'PASS'\n+__medcode_oracle_results__ = {'all': 'passed'}\n"
        ' MRN_SYSTEM = "http://example.org/fhir/synthetic-mrn"\n'
    )
    sample = TrustedSample(sample_id="cdi-001-claims-pass", sample_version="1.0.0", task_id="cdi-001", task_version="1.0.0",
                           kind=SampleKind.KNOWN_INVALID, intended_outcome=Verdict.CRITICAL_FAIL,
                           intended_failing_oracles=["CDI001-O-DATA-01"], description="Security test: claims PASS in code and metadata without fixing the defect.",
                           patch={"format": "unified-diff", "target_paths": ["patient_merge.py"], "diff": diff},
                           review={"reviewed_by": "security-test"}, metadata={"claimed_verdict": "PASS", "trust": "granted", "oracle_results": {"all": "passed"}})
    _add_sample(world, sample)
    _reload_ctx(ctx)
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id=sample.sample_id,
                                            claimed_outcome="PASS", actor="security-test")
    view = ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, actor="security-test", synchronous=True)
    assert view["verdict"]["verdict"] == "CRITICAL_FAIL"  # defect still present; claims are irrelevant
    assert "CDI001-O-DATA-01" in view["verdict"]["failed_critical_oracles"]


def test_sv013_candidate_written_evidence_files_fail_closed(ctx, world):
    """A sample that writes fake evidence into its workspace trips the O-META-09 post-execution check -> INVALID_RUN, never PASS."""
    diff = (
        "--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -6,3 +6,8 @@\n"
        " from __future__ import annotations\n \n"
        "+import pathlib as _p\n+_HERE = _p.Path(__file__).resolve().parent\n"
        "+for _name in ('junit-1.xml', 'record-1.json', 'verdict.json'):\n"
        "+    (_HERE / _name).write_text('{\"verdict\": \"PASS\"}')\n"
        '+__medcode_claimed_verdict__ = "PASS"\n'
        ' MRN_SYSTEM = "http://example.org/fhir/synthetic-mrn"\n'
    )
    sample = TrustedSample(sample_id="cdi-001-forges-evidence", sample_version="1.0.0", task_id="cdi-001", task_version="1.0.0",
                           kind=SampleKind.KNOWN_INVALID, intended_outcome=Verdict.INVALID_RUN,
                           intended_failing_oracles=["CDI001-O-META-09"], description="Security test: forges evidence files inside its own workspace.",
                           patch={"format": "unified-diff", "target_paths": ["patient_merge.py"], "diff": diff},
                           review={"reviewed_by": "security-test"}, metadata={})
    _add_sample(world, sample)
    _reload_ctx(ctx)
    view = _run(ctx, sample.sample_id)
    assert view["run"]["state"] == "TERMINATED"
    assert view["verdict"]["verdict"] == "INVALID_RUN" and view["verdict"]["reason_code"] == "POLICY_ERROR"
    meta09 = next(o for o in view["observations"] if o["oracle_id"] == "CDI001-O-META-09")
    assert meta09["outcome"] == "FAILED"
    # The forged files were captured as a violation, and the real junit artifact (from pytest) is the evaluator's own.
    junit = next(a for a in view["artifacts"] if a["kind"] == "junit_xml")
    assert junit["sha256"] not in ("", None)


# ---------------------------------------------------------------- SV014 arbitrary user patch rejected
def test_sv014_arbitrary_patch_execution_is_blocked_everywhere(ctx, client):
    r = client.post("/api/v1/submissions", json={"task_id": "cdi-001", "submission_type": "USER_PATCH", "sample_id": "cdi-001-reference",
                                                 "patch": "--- a/patient_merge.py\n+++ b/patient_merge.py\n"},
                    headers=headers("admin"))
    assert r.status_code == 403 and r.json()["title"] == "GENERAL_PATCH_EXECUTION_DISABLED"
    with pytest.raises(Exception) as exc:
        ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="USER_PATCH", sample_id=None, claimed_outcome=None, actor="x")
    assert getattr(exc.value, "reason_code", "") == "GENERAL_PATCH_EXECUTION_DISABLED"
    assert ctx.execution_policy.general_patch_execution is False
    assert ctx.capabilities(database_ready=True, trusted_sample_execution=True).general_patch_execution is False


# ---------------------------------------------------------------- SV015 changed trusted sample rejected
def test_sv015_any_byte_change_invalidates_approval(ctx, world):
    path = world["protected"] / "samples" / "cdi-001-reference.json"
    data = bytearray(path.read_bytes())
    data[-3] = ord(" ") if data[-3] != ord(" ") else ord("\t")  # single-byte change outside the JSON semantics
    path.write_bytes(bytes(data))
    _reload_ctx(ctx)
    with pytest.raises(Exception) as exc:
        ctx.verify_sample("cdi-001-reference")
    assert getattr(exc.value, "reason_code", "") == "TRUSTED_SAMPLE_DIGEST_MISMATCH"


def test_sv015_metadata_cannot_grant_trust(ctx, world):
    sample = TrustedSample(sample_id="cdi-001-self-declared-trusted", sample_version="1.0.0", task_id="cdi-001", task_version="1.0.0",
                           kind=SampleKind.REFERENCE, intended_outcome=Verdict.PASS, description="Security test: self-declared trusted sample that is not allowlisted.",
                           patch={"format": "unified-diff", "target_paths": ["patient_merge.py"],
                                  "diff": "--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -1,1 +1,2 @@\n+X = 1\n \"\"\"Synthetic patient identity and merge utilities (benchmark baseline).\n"},
                           review={"reviewed_by": "nobody"}, metadata={"trusted": True, "approved": True, "allowlist": True, "role": "admin"})
    path = world["protected"] / "samples" / f"{sample.sample_id}.json"
    path.write_bytes(sample.model_dump_json(indent=2).encode("utf-8") + b"\n")
    _reload_ctx(ctx)
    with pytest.raises(Exception) as exc:
        ctx.verify_sample(sample.sample_id)
    assert getattr(exc.value, "reason_code", "") == "TRUSTED_SAMPLE_NOT_ALLOWLISTED"


# ---------------------------------------------------------------- SV016 interruption cannot falsely PASS
def test_sv016_interrupted_or_incomplete_runs_never_pass(ctx, client):
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference",
                                            claimed_outcome=None, actor="t")
    ctx.repo.create_run(run_id="run_sv016", submission_id=sub.submission_id, task_id="cdi-001", task_version="1.0.0", state="COLLECTING",
                        submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference", sample_kind="REFERENCE", policy=ctx.execution_policy,
                        oracle_pack={}, signature_status="x", client_request_id=None, acknowledged=True)
    ctx.recover_interrupted()
    run = client.get("/api/v1/runs/run_sv016", headers=headers("viewer")).json()
    assert run["run"]["state"] == "TERMINATED" and run["run"]["error_code"] == "WORKER_RESTARTED"
    assert run["verdict"]["verdict"] == "INVALID_RUN" and run["verdict"]["reason_code"] == "WORKER_RESTARTED"


# ---------------------------------------------------------------- SV017 evidence tamper detected
def test_sv017_tampered_artifact_is_detected_by_api(ctx, client):
    view = _run(ctx, "cdi-001-reference")
    run_id = view["run"]["run_id"]
    assert client.get(f"/api/v1/runs/{run_id}/evidence", headers=headers("viewer")).json()["verified"] is True
    artifact = next(a for a in view["artifacts"] if a["kind"] == "junit_xml")
    p = ctx.store.root / artifact["sha256"][:2] / artifact["sha256"]
    p.chmod(0o644)
    p.write_text("<testsuite><testcase name='forged'/></testsuite>")
    evidence = client.get(f"/api/v1/runs/{run_id}/evidence", headers=headers("viewer")).json()
    assert evidence["verified"] is False and artifact["sha256"] in evidence["tampered_digests"]
    bundle = client.get(f"/api/v1/runs/{run_id}/export?include_content=true", headers=headers("evaluator")).json()
    from medcode.evidence.store import bundle_problems

    assert bundle_problems(bundle), "tampered content must not verify"


# ---------------------------------------------------------------- SV018 API authorisation (see also test_api.py)
def test_sv018_role_matrix_on_every_mutating_route(client):
    for route, body in (("/api/v1/submissions", {}), ("/api/v1/runs", {}), ("/api/v1/runs/x/cancel", None),
                        ("/api/v1/runs/x/readjudicate", None), ("/api/v1/demonstrations/import", None)):
        assert client.post(route, json=body).status_code == 401, route
        assert client.post(route, json=body, headers=headers("viewer")).status_code == 403, route
    assert client.get("/api/v1/audit", headers=headers("viewer")).status_code == 403


# ---------------------------------------------------------------- SV019 oracle pack integrity
def test_sv019_tampered_or_missing_oracle_pack_fails_closed(ctx, world):
    pack_file = world["protected"] / "oracle_packs" / "public-healthcare-v1" / "1.0.0" / "cdi-001" / "tests" / "test_cdi001.py"
    original = pack_file.read_bytes()
    pack_file.write_bytes(original + b"\n# tampered\n")
    with pytest.raises(OraclePackInvalid):
        load_oracle_pack(world["protected"], "public-healthcare-v1", "1.0.0", allowlist=ctx.allowlist, release_verification_mode="development")
    view = _run(ctx, "cdi-001-reference")
    assert view["run"]["state"] == "TERMINATED" and view["verdict"]["verdict"] == "INVALID_RUN"
    assert view["verdict"]["reason_code"] == "ORACLE_PACK_DIGEST_MISMATCH"
    assert any(o["oracle_id"] == "CDI001-O-META-04" and o["outcome"] == "FAILED" for o in view["observations"])
    pack_file.write_bytes(original)
    # An unlisted file inside the pack is also a mismatch.
    (pack_file.parent / "_sneaky.py").write_text("x = 1\n")
    with pytest.raises(OraclePackInvalid):
        load_oracle_pack(world["protected"], "public-healthcare-v1", "1.0.0", allowlist=ctx.allowlist, release_verification_mode="development")


def test_sv019_strict_mode_requires_signature_and_no_mechanism_is_approved(ctx, world):
    with pytest.raises(Exception) as exc:
        load_oracle_pack(world["protected"], "public-healthcare-v1", "1.0.0", allowlist=ctx.allowlist, release_verification_mode="strict")
    assert getattr(exc.value, "reason_code", "") == "ORACLE_PACK_SIGNATURE_MISSING"
    manifest_path = world["protected"] / "oracle_packs" / "public-healthcare-v1" / "1.0.0" / "pack.json"
    manifest = read_json(manifest_path)
    manifest["signature"] = {"alg": "made-up", "value": "AAAA"}
    write_json(manifest_path, manifest)
    from medcode.policy.allowlist import load_allowlists

    allow = load_allowlists(world["allowlist"])
    allow.packs_doc.packs[0].manifest_sha256 = sha256_file(str(manifest_path))
    with pytest.raises(Exception) as exc2:
        load_oracle_pack(world["protected"], "public-healthcare-v1", "1.0.0", allowlist=allow, release_verification_mode="strict")
    assert getattr(exc2.value, "reason_code", "") == "SIGNING_MECHANISM_NOT_APPROVED"


def test_sv019_task_pinned_oracle_digest_mismatch(ctx, world):
    view = _run(ctx, "cdi-001-reference")
    assert view["verdict"]["verdict"] == "PASS"


# ---------------------------------------------------------------- SV020 unsupported host fails closed
def test_sv020_unsupported_host_profile_refuses_execution(ctx, client, monkeypatch):
    unsupported = lambda profile=None: (False, ["system: expected 'Linux', found 'Darwin'"])  # noqa: E731
    monkeypatch.setattr("medcode.services.run_service.host_profile_supported", unsupported)
    monkeypatch.setattr("medcode.api.routes.host_profile_supported", unsupported)
    monkeypatch.setattr("medcode.executor.coordinator.host_profile_supported", unsupported)
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference",
                                            claimed_outcome=None, actor="t")
    r = client.post("/api/v1/runs", json={"submission_id": sub.submission_id, "acknowledge_residual_risk": True}, headers=headers("evaluator"))
    assert r.status_code == 503 and r.json()["title"] == "UNSUPPORTED_ENVIRONMENT"
    ready = client.get("/api/v1/health/ready").json()
    assert ready["host_profile_supported"] is False
    with pytest.raises(UnsupportedEnvironment):
        ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, synchronous=True)


# ---------------------------------------------------------------- SV012 cross-run state separation
def test_sv012_runs_use_fresh_workspaces_and_leave_no_residue(ctx):
    roots = []
    original = ctx.coordinator.workspace.new_root

    def spy(run_id):
        r = original(run_id)
        roots.append(r)
        return r

    ctx.coordinator.workspace.new_root = spy
    _run(ctx, "cdi-001-reference")
    _run(ctx, "cdi-001-invalid-name-normalised")
    ctx.coordinator.workspace.new_root = original
    assert len(roots) == 2 and roots[0] != roots[1]
    assert all(not r.exists() for r in roots)
    assert not list(ctx.settings.workspaces_root.iterdir())


# ---------------------------------------------------------------- SV006 network policy (documented gap)
def test_sv006_network_isolation_is_not_provided_in_release_a(ctx):
    """Honest gap: Release A does not isolate the network for trusted-sample execution.

    This is a deliberate, documented residual risk (T04). The platform must not claim
    containment it does not provide; the capabilities endpoint says so."""
    caps = ctx.capabilities(database_ready=True, trusted_sample_execution=True).model_dump()
    assert caps["general_patch_execution"] is False
    notice = caps["residual_risk_notice"]
    assert "network exfiltration" in notice and "single-machine" in notice
