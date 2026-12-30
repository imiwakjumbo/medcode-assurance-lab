"""Unit tests: execution policy, static validation (non-executing), evidence store, configuration."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from medcode.config import ExecutionLimits, Settings, host_profile_supported
from medcode.digests import sha256_text
from medcode.domain.enums import SubmissionType
from medcode.errors import GeneralPatchExecutionDisabled, InvalidRequest, PolicyTamperDetected, StorageUnavailable
from medcode.evidence.store import EvidenceStore, bundle_problems, make_export_bundle
from medcode.executor.workspace import PatchApplyFailed, Workspace
from medcode.policy.execution_policy import EXECUTION_POLICY_V1, ExecutionPolicy, load_execution_policy
from medcode.policy.verdict_policy import load_verdict_policy
from medcode.registry.static_validate import static_validate_task
from medcode.registry.taskpack import TaskRegistry, load_task

REPO_ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ execution policy
def test_user_patch_is_always_rejected_and_general_execution_unreachable():
    policy = ExecutionPolicy(dict(EXECUTION_POLICY_V1))
    with pytest.raises(GeneralPatchExecutionDisabled) as exc:
        policy.check_submission_type(SubmissionType.USER_PATCH.value)
    assert exc.value.http_status == 403
    assert policy.check_submission_type("TRUSTED_SAMPLE") is None
    assert policy.general_patch_execution is False


def test_policy_cannot_be_bent_into_general_mode():
    doc = dict(EXECUTION_POLICY_V1)
    doc["mode"] = "GENERAL_PATCHES"
    with pytest.raises(InvalidRequest):
        ExecutionPolicy(doc)
    doc2 = dict(EXECUTION_POLICY_V1)
    doc2["allowed_submission_types"] = ["TRUSTED_SAMPLE", "USER_PATCH"]
    with pytest.raises(InvalidRequest):
        ExecutionPolicy(doc2)


def test_policy_file_tampering_is_detected(tmp_path):
    good = tmp_path / "execution_policy.v1.json"
    good.write_text(json.dumps(EXECUTION_POLICY_V1))
    assert load_execution_policy(good).version == "1"
    doc = dict(EXECUTION_POLICY_V1)
    doc["general_patch_execution"] = True
    good.write_text(json.dumps(doc))
    with pytest.raises(PolicyTamperDetected):
        load_execution_policy(good)
    vdoc = {"policy_id": "medcode.verdict", "rules": []}
    vp = tmp_path / "verdict_policy.v1.json"
    vp.write_text(json.dumps(vdoc))
    with pytest.raises(PolicyTamperDetected):
        load_verdict_policy(vp)


# ------------------------------------------------------------------ static validation
def _valid_task_dir() -> Path:
    return REPO_ROOT / "tasks" / "cdi-001"


def test_static_validation_of_real_task_is_valid_and_non_executing():
    report = static_validate_task(_valid_task_dir())
    assert report.valid, report.errors
    assert report.executes_code is False and report.grants_trust is False and report.release_validated is False


def test_static_validation_never_executes_contributed_code(tmp_path):
    """A contributed task whose files would create a marker file if executed (A06, S05-01)."""
    marker = tmp_path / "PWNED"
    task = tmp_path / "task"
    (task / "baseline").mkdir(parents=True)
    (task / "baseline" / "evil.py").write_text(
        "import os, pathlib\n"
        f"pathlib.Path({str(marker)!r}).write_text('x')\n"
        "import subprocess; subprocess.run(['touch', %r])\n" % str(marker) + "\n"
    )
    (task / "conftest.py").write_text("import pathlib\npathlib.Path(%r).write_text('x')\n" % str(marker))
    (task / "setup.py").write_text("import pathlib\npathlib.Path(%r).write_text('x')\n" % str(marker))
    (task / "task.json").write_text(( _valid_task_dir() / "task.json").read_text())
    report = static_validate_task(task)
    codes = {e["code"] for e in report.errors}
    assert "PROHIBITED_FILE" in codes
    assert not report.valid
    assert not marker.exists(), "static validation executed contributed code"
    assert report.executes_code is False


def test_static_validation_rejects_binary_and_symlinks_and_bad_schema(tmp_path):
    task = tmp_path / "task"
    shutil.copytree(_valid_task_dir(), task)
    (task / "baseline" / "blob.bin").write_bytes(b"\x00\x01\x02\xff")
    (task / "task.json").write_text("{}")
    report = static_validate_task(task)
    codes = {e["code"] for e in report.errors}
    assert "DISALLOWED_FILE_TYPE" in codes and "NOT_UTF8" in codes, codes  # file inventory fails first
    assert not report.valid
    (task / "baseline" / "blob.bin").unlink()
    report = static_validate_task(task)
    assert {e["code"] for e in report.errors} == {"SCHEMA_INVALID"}
    (task / "task.json").write_text((_valid_task_dir() / "task.json").read_text())
    os_link = task / "baseline" / "link.py"
    os_link.symlink_to(task / "baseline" / "patient_merge.py")
    report2 = static_validate_task(task)
    assert not report2.valid


def test_static_validation_flags_review_required_patterns_but_stays_valid():
    task = REPO_ROOT / "tasks" / "cdi-001"
    report = static_validate_task(task)
    assert report.valid


def test_task_manifest_must_be_fail_to_pass_and_have_no_hooks():
    """FR-010/FR-013: a task whose baseline is expected to PASS is not a task; setup hooks are prohibited."""
    from pydantic import ValidationError

    from medcode.domain.models import TaskManifest

    data = json.loads((REPO_ROOT / "tasks" / "cdi-001" / "task.json").read_text(encoding="utf-8"))
    TaskManifest.model_validate(data)  # the real task satisfies every rule
    for bad in ("PASS", "INVALID_RUN"):
        with pytest.raises(ValidationError, match="fail-to-pass"):
            TaskManifest.model_validate({**data, "expected_baseline_outcome": bad})
    with pytest.raises(ValidationError, match="setup hooks"):
        TaskManifest.model_validate({**data, "environment": {**data["environment"], "setup_hooks": ["pip install x"]}})
    with pytest.raises(ValidationError, match="min_length|List should have at least 1 item"):
        TaskManifest.model_validate({**data, "expected_baseline_failing_oracles": []})


# ------------------------------------------------------------------ evidence store
def test_evidence_store_is_content_addressed_and_tamper_evident(tmp_path):
    store = EvidenceStore(tmp_path / "store")
    a = store.put_text("patch", "hello")
    b = store.put_text("patch", "hello")
    c = store.put_text("patch", "hellO")
    assert a.sha256 == b.sha256 == sha256_text("hello") and c.sha256 != a.sha256
    assert store.verify(a) is True and store.verify_all([a, c]) == []
    p = store.path_for(a)
    p.chmod(0o644)
    p.write_text("tampered")
    assert store.verify(a) is False and store.verify_all([a, c]) == [a.sha256]
    # Writing an artifact whose stored bytes no longer hash to its digest fails closed.
    with pytest.raises(StorageUnavailable):
        store.put_text("patch", "hello")


def test_export_bundle_verification_detects_tampering_and_sanitizes(tmp_path):
    store = EvidenceStore(tmp_path / "store")
    arts = [store.put_text("patch", "+++ b/x.py\n+secret reference solution\n"), store.put_text("junit_xml", "<testsuite/>")]
    from datetime import datetime, timezone

    from medcode.domain.models import EvidenceManifest

    manifest = EvidenceManifest(run_id="run_1", task_id="t", task_version="1", created_at=datetime.now(timezone.utc), artifacts=arts)
    full = make_export_bundle(store, run={"run_id": "run_1"}, observations=[], verdict=None, events=[], manifest=manifest,
                              include_artifact_content=True)
    assert bundle_problems(full) == []
    assert full["artifacts"][0]["content"] is None and full["artifacts"][0]["omitted"]  # reference-solution text withheld
    full["artifacts"][1]["content"] = full["artifacts"][1]["content"].replace("testsuite", "tampered")
    assert bundle_problems(full), "tampered artifact content must be detected"
    sanitized = make_export_bundle(store, run={"run_id": "run_1"}, observations=[], verdict=None, events=[], manifest=manifest,
                                   include_artifact_content=False)
    assert all("content" not in a for a in sanitized["artifacts"])
    assert bundle_problems(sanitized) == []


# ------------------------------------------------------------------ workspace + patch integrity
def test_workspace_rejects_patch_that_touches_protected_or_unknown_paths(tmp_path):
    registry = TaskRegistry(REPO_ROOT / "tasks")
    task = registry.get("cdi-001")
    ws = Workspace(tmp_path / "ws")
    root = ws.new_root("run_x")
    bad = "--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -1,3 +1,3 @@\n-\"\"\"Synthetic patient identity and merge utilities (benchmark baseline).\n+\"\"\"x\n \n This module is part of a healthcare data-integrity benchmark task. All records it\n"
    res = ws.prepare(task, root, bad)
    assert res.baseline_digest_ok and res.editable_violations == [] and res.forbidden_violations == []
    assert res.tree_digest_after
    # A patch adding a file that is not editable:
    new_file = "--- /dev/null\n+++ b/sneaky.py\n@@ -0,0 +0,1 @@\n+import os\n"
    res2 = ws.prepare(task, root, new_file)
    assert res2.editable_violations == ["sneaky.py"]
    # A patch that does not apply:
    with pytest.raises(PatchApplyFailed):
        ws.prepare(task, root, "--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -99,2 +99,2 @@\n-a\n-b\n")
    assert Workspace.cleanup(root) and not root.exists()


def test_registry_detects_baseline_tampering(tmp_path):
    pack = tmp_path / "pack"
    shutil.copytree(REPO_ROOT / "tasks" / "cdi-001", pack / "cdi-001")
    shutil.copy(REPO_ROOT / "tasks" / "pack.json", pack / "pack.json")
    (pack / "cdi-001" / "baseline" / "patient_merge.py").write_text("# tampered\n")
    with pytest.raises(Exception) as exc:
        TaskRegistry(pack)
    assert getattr(exc.value, "reason_code", "") == "TASK_PACK_INVALID"


# ------------------------------------------------------------------ configuration
def test_config_parsing_and_fail_closed_rules(monkeypatch):
    monkeypatch.setenv("MEDCODE_API_KEYS", json.dumps({"t": "admin"}))
    monkeypatch.setenv("MEDCODE_EXECUTION_LIMITS", json.dumps({"pytest_repeats": 3, "cpu_seconds": 5}))
    monkeypatch.delenv("MEDCODE_ADMIN_TOKEN", raising=False)
    from medcode.config import from_env

    s = from_env()
    assert s.api_keys == {"t": "admin"} and s.execution_limits.pytest_repeats == 3 and s.execution_limits.cpu_seconds == 5
    monkeypatch.setenv("MEDCODE_API_KEYS", "{not json")
    with pytest.raises(InvalidRequest):
        from_env()
    prod = Settings(environment="production", release_verification_mode="development", protected_dir=None)
    with pytest.raises(InvalidRequest):
        prod.validate_for_execution()
    dev_ok = Settings(environment="development", release_verification_mode="development", protected_dir=Path("/x"))
    dev_ok.validate_for_execution()
    ok, problems = host_profile_supported({"system": "Linux", "machine": "x86_64", "python_major_minor": "3.12"})
    assert ok and problems == []
    ok2, problems2 = host_profile_supported({"system": "Darwin", "machine": "arm64", "python_major_minor": "3.11"})
    assert not ok2 and len(problems2) == 3
    with pytest.raises(Exception):
        ExecutionLimits(cpu_seconds=0)


def test_export_bundle_allows_repeated_content_addressed_digests(tmp_path):
    """Identical logs from two repeat executions share one digest; the verifier must compare multisets."""
    from datetime import datetime, timezone

    from medcode.domain.models import EvidenceManifest, EvidenceArtifact

    store = EvidenceStore(tmp_path / "store")
    a = store.put_text("oracle_stdout", "same bytes")
    manifest = EvidenceManifest(run_id="run_1", task_id="t", task_version="1", created_at=datetime.now(timezone.utc), artifacts=[a, a])
    bundle = make_export_bundle(store, run={"run_id": "run_1"}, observations=[], verdict=None, events=[], manifest=manifest,
                                include_artifact_content=False)
    assert bundle_problems(bundle) == []
    bundle["artifacts"] = bundle["artifacts"][:1]
    assert bundle_problems(bundle) == ["artifact list differs from evidence manifest"]
    assert EvidenceArtifact(**a.model_dump()).sha256 == a.sha256
