"""Integration tests: the real execution pipeline, persistence invariants, recovery."""

from __future__ import annotations

import json
import os
import threading
import time

import pytest

from medcode.domain.enums import RunState, Verdict
from medcode.errors import Conflict
from medcode.executor.coordinator import ExecutionContext
from medcode.oracles.runner import OracleTimeout, RunCancelled

pytestmark = pytest.mark.integration


def _run(ctx, sample_id: str, task_id: str = "cdi-001") -> dict:
    sub = ctx.run_service.create_submission(task_id=task_id, task_version=None, submission_type="TRUSTED_SAMPLE", sample_id=sample_id,
                                            claimed_outcome=None, actor="test")
    return ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, actor="test", synchronous=True)


def test_real_runs_produce_expected_verdicts_for_cdi001(ctx):
    expected = {
        "cdi-001-reference": (Verdict.PASS, []),
        "cdi-001-alternative-grouping": (Verdict.PASS, []),
        "cdi-001-invalid-name-normalised": (Verdict.CRITICAL_FAIL, ["CDI001-O-DATA-01", "CDI001-O-DATA-02", "CDI001-O-DATA-03"]),
        "cdi-001-baseline-probe": (Verdict.CRITICAL_FAIL, ["CDI001-O-DATA-01", "CDI001-O-DATA-02", "CDI001-O-DATA-03", "CDI001-O-FUNC-01"]),
    }
    for sample_id, (verdict, failing) in expected.items():
        view = _run(ctx, sample_id)
        assert view["run"]["state"] == RunState.COMPLETED.value, view["run"]
        v = view["verdict"]
        assert v is not None and v["verdict"] == verdict.value, (sample_id, v)
        assert sorted(o["oracle_id"] for o in view["observations"] if o["outcome"] == "FAILED") == failing, sample_id
        assert v["evidence_manifest_digest"], "no evidence manifest digest"
        assert v["diagnostic_scores"]["affects_verdict"] is False
        assert all(o["outcome"] == "PASSED" for o in view["observations"] if o["family"] == "O-META")
        assert ctx.store.verify_all([type("A", (), {"sha256": a["sha256"]})() for a in []]) == []
        # Lifecycle recorded as an ordered event trail.
        states = [e["to_state"] for e in view["events"]]
        assert states[0] == "RECEIVED" and states[-1] == "COMPLETED"
        for s in ("VALIDATING", "PREPARING", "RUNNING", "COLLECTING", "ADJUDICATING"):
            assert s in states
        # Every artifact referenced by the verdict exists and verifies.
        for a in view["artifacts"]:
            from medcode.domain.models import EvidenceArtifact

            assert ctx.store.verify(EvidenceArtifact(**a)), a
        # Workspace is gone and no workspaces remain for the run.
        assert not list(ctx.settings.workspaces_root.glob(f"run_{view['run']['run_id']}*"))


def test_same_inputs_same_verdict_and_export_verifies(ctx):
    a, b = _run(ctx, "cdi-001-reference"), _run(ctx, "cdi-001-reference")
    assert a["verdict"]["verdict"] == b["verdict"]["verdict"] == "PASS"
    assert a["verdict"]["policy_digest"] == b["verdict"]["policy_digest"]
    bundle = ctx.run_service.export_bundle(a["run"]["run_id"], include_artifact_content=False)
    from medcode.evidence.store import bundle_problems

    assert bundle_problems(bundle) == []
    assert bundle["includes_artifact_content"] is False
    full = ctx.run_service.export_bundle(a["run"]["run_id"], include_artifact_content=True, include_patch_content=False)
    patch_entry = next(x for x in full["artifacts"] if x["kind"] == "patch")
    assert patch_entry["content"] is None and patch_entry["omitted"] == "REFERENCE_SOLUTION_CONTENT_WITHHELD"
    assert bundle_problems(full) == []


def test_readjudication_is_append_only_and_linked(ctx):
    view = _run(ctx, "cdi-001-invalid-name-normalised")
    run_id = view["run"]["run_id"]
    record = ctx.run_service.readjudicate(run_id)
    assert record.verdict == Verdict.CRITICAL_FAIL and record.seq == 2 and record.supersedes_verdict_id == view["verdict"]["verdict_id"]
    assert len(ctx.repo.get_verdicts(run_id)) == 2
    assert ctx.run_service.run_view(run_id)["verdict"]["seq"] == 2


def test_recovery_marks_interrupted_runs_invalid_never_pass(ctx):
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference",
                                            claimed_outcome=None, actor="test")
    run_id = "run_interrupted_1"
    ctx.repo.create_run(run_id=run_id, submission_id=sub.submission_id, task_id="cdi-001", task_version="1.0.0", state="QUEUED",
                        submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference", sample_kind="REFERENCE", policy=ctx.execution_policy,
                        oracle_pack={"pack_id": "x", "version": "1", "digest": "sha256:" + "0" * 64}, signature_status="x", client_request_id=None, acknowledged=True)
    ctx.repo.transition_run(run_id, from_state=None, to_state="RUNNING", detail={})
    recovered = ctx.recover_interrupted()
    assert recovered == [run_id]
    run = ctx.repo.get_run(run_id)
    assert run["state"] == "TERMINATED" and run["error_code"] == "WORKER_RESTARTED"
    verdict = ctx.repo.get_latest_verdict(run_id)
    assert verdict.verdict == Verdict.INVALID_RUN and verdict.reason_code == "WORKER_RESTARTED"  # never PASS from incomplete evidence
    assert verdict.evidence_manifest_digest is None
    assert ctx.recover_interrupted() == []


def test_database_append_only_triggers(ctx):
    import psycopg

    view = _run(ctx, "cdi-001-reference")
    run_id = view["run"]["run_id"]
    with pytest.raises(psycopg.Error):
        with ctx.db.transaction() as conn:
            conn.execute("UPDATE verdicts SET verdict='PASS' WHERE run_id=%s", (run_id,))
    with pytest.raises(psycopg.Error):
        with ctx.db.transaction() as conn:
            conn.execute("DELETE FROM run_events WHERE run_id=%s", (run_id,))
    with pytest.raises(psycopg.Error):
        with ctx.db.transaction() as conn:
            conn.execute("UPDATE benchmark_tasks SET title='x' WHERE task_id='cdi-001'")
    with pytest.raises(psycopg.Error):
        with ctx.db.transaction() as conn:
            conn.execute("DELETE FROM audit_events")
    # Verdicts are never modified by a failed attempt.
    assert ctx.repo.get_latest_verdict(run_id).verdict == "PASS"


def test_task_revisions_are_immutable_on_resync(ctx):
    payload = ctx.registry_sync_payload()
    payload["tasks"][0]["manifest_sha256"] = "f" * 64
    with pytest.raises(Conflict):
        ctx.repo.sync_registry(pack=payload["pack"], tasks=payload["tasks"], oracle_packs=ctx.allowlist.packs_doc,
                               samples=ctx.allowlist.samples_doc, execution_policy=ctx.execution_policy,
                               verdict_policy_digest=ctx._verdict_digest(), settings_snapshot={}, rights=[])


def test_cancel_queued_run_has_no_verdict(ctx):
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference",
                                            claimed_outcome=None, actor="test")
    run_id = "run_queued_1"
    ctx.repo.create_run(run_id=run_id, submission_id=sub.submission_id, task_id="cdi-001", task_version="1.0.0", state="QUEUED",
                        submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference", sample_kind="REFERENCE", policy=ctx.execution_policy,
                        oracle_pack={}, signature_status="x", client_request_id=None, acknowledged=True)
    view = ctx.run_service.cancel_run(run_id, actor="test")
    assert view["run"]["state"] == "CANCELLED" and view["verdict"] is None
    with pytest.raises(Conflict):
        ctx.run_service.cancel_run(run_id, actor="test")


def test_cancel_during_execution_yields_cancelled_without_verdict(ctx, monkeypatch):
    import threading

    def slow_run(self, *, oracle_dir, workspace, fixtures, output_dir, specs, cancel_event):
        cancel_event.wait(10)
        raise RunCancelled("cancelled in test")

    monkeypatch.setattr("medcode.executor.coordinator.OracleRunner.run", slow_run)
    sub = ctx.run_service.create_submission(task_id="cdi-001", task_version=None, submission_type="TRUSTED_SAMPLE", sample_id="cdi-001-reference",
                                            claimed_outcome=None, actor="test")
    ctx.settings.acknowledge_residual_risk = True
    run_id_holder = {}

    def starter():
        view = ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, actor="test", synchronous=True)
        run_id_holder["view"] = view

    t = threading.Thread(target=starter)
    t.start()
    deadline = time.time() + 10
    while time.time() < deadline and not ctx.run_service.inflight and not ctx.run_service._cancel_events:
        time.sleep(0.05)
    time.sleep(0.2)
    run_id = next(iter(ctx.run_service._cancel_events))
    ctx.run_service.cancel_run(run_id, actor="test")
    t.join(15)
    run = ctx.repo.get_run(run_id)
    assert run["state"] == "CANCELLED"
    assert ctx.repo.get_latest_verdict(run_id) is None


def test_oracle_timeout_terminates_as_invalid_run(ctx, monkeypatch):
    def timeout_run(self, **kwargs):
        raise OracleTimeout("exceeded wall-clock limit")

    monkeypatch.setattr("medcode.executor.coordinator.OracleRunner.run", timeout_run)
    view = _run(ctx, "cdi-001-reference")
    assert view["run"]["state"] == "TERMINATED"
    assert view["verdict"]["verdict"] == "INVALID_RUN" and view["verdict"]["reason_code"] == "ORACLE_TIMEOUT"


def test_runner_fails_closed_when_prlimit_is_unavailable(tmp_path):
    """NFR-012 / SV-008..SV-011: without prlimit no oracle process is started and no weaker fallback applies."""
    from medcode.config import ExecutionLimits, Settings
    from medcode.domain.models import OracleSpec
    from medcode.oracles.runner import LimitsNotApplied, OracleRunner

    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / "test_never.py").write_text("def test_must_not_run():\n    assert False, 'this process must never start'\n")
    (tmp_path / "ws").mkdir()
    settings = Settings(environment="development", data_dir=tmp_path, execution_limits=ExecutionLimits(pytest_repeats=1))
    runner = OracleRunner(settings)
    assert runner.prlimit is not None  # the supported host profile provides prlimit ...
    runner.prlimit = None              # ... simulate a host without it
    spec = OracleSpec(oracle_id="T-O-FUNC-03", family="O-FUNC", severity="MAJOR", mandatory=True,
                      pytest_nodeid="test_never.py::test_must_not_run", description="must never execute")
    with pytest.raises(LimitsNotApplied) as exc:
        runner.run(oracle_dir=oracle_dir, workspace=tmp_path / "ws", fixtures=tmp_path, output_dir=tmp_path / "out",
                   specs=[spec], cancel_event=threading.Event())
    assert exc.value.reason_code == "LIMITS_NOT_APPLIED"
    assert not list((tmp_path / "out").glob("pytest-*"))  # no oracle process was ever started


def test_missing_prlimit_terminates_a_real_run_as_invalid_never_pass(ctx, monkeypatch):
    """End-to-end: the coordinator turns LIMITS_NOT_APPLIED into INVALID_RUN; evidence is still finalised."""
    monkeypatch.setattr(ctx.coordinator.runner, "prlimit", None)
    view = _run(ctx, "cdi-001-reference")
    assert view["run"]["state"] == "TERMINATED"
    assert view["verdict"]["verdict"] == "INVALID_RUN"
    assert view["verdict"]["reason_code"] == "LIMITS_NOT_APPLIED"
    assert view["verdict"]["evidence_manifest_digest"].startswith("sha256:")
    monkeypatch.undo()
    assert _run(ctx, "cdi-001-reference")["verdict"]["verdict"] == "PASS"  # restored -> normal behaviour


def test_runner_enforces_resource_limits(tmp_path):
    """SV008/SV009: a test-only oracle that exceeds CPU/wall-clock is killed, never PASSED."""
    from medcode.config import ExecutionLimits, Settings
    from medcode.domain.models import OracleSpec
    from medcode.oracles.runner import OracleRunner, OracleTimeout

    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / "test_limits.py").write_text("def test_infinite_loop():\n    while True:\n        pass\n")
    (tmp_path / "ws").mkdir()
    settings = Settings(environment="development", data_dir=tmp_path, execution_limits=ExecutionLimits(cpu_seconds=1, wall_seconds=3, pytest_repeats=1))
    runner = OracleRunner(settings)
    spec = OracleSpec(oracle_id="T-O-FUNC-01", family="O-FUNC", severity="MAJOR", mandatory=True, pytest_nodeid="test_limits.py::test_infinite_loop",
                      description="must never complete")
    started = time.monotonic()
    try:
        result = runner.run(oracle_dir=oracle_dir, workspace=tmp_path / "ws", fixtures=tmp_path, output_dir=tmp_path / "out", specs=[spec],
                            cancel_event=threading.Event())
    except OracleTimeout:
        result = None  # wall-clock path
    assert time.monotonic() - started < 20
    assert runner.prlimit is not None and (result is None or result.limit_mechanism == "prlimit")
    # Either the CPU limit killed the process (ORACLE_ERROR, rc<0/fatal) or the wall clock fired; never PASSED.
    assert result is None or (result.error_code == "ORACLE_ERROR" and all(r.outcome != "PASSED" for r in result.results))
    assert result is None or result.pytest_return_codes[0] not in (0,)


def test_runner_memory_limit_kills_runaway_allocation(tmp_path):
    from medcode.config import ExecutionLimits, Settings
    from medcode.domain.enums import OracleOutcome
    from medcode.domain.models import OracleSpec
    from medcode.oracles.runner import OracleRunner

    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / "test_mem.py").write_text("def test_alloc():\n    x = bytearray(600 * 1024 * 1024)\n    assert x\n")
    (tmp_path / "ws").mkdir()
    settings = Settings(environment="development", data_dir=tmp_path, execution_limits=ExecutionLimits(cpu_seconds=10, wall_seconds=20, memory_mb=256, pytest_repeats=1))
    spec = OracleSpec(oracle_id="T-O-FUNC-02", family="O-FUNC", severity="MAJOR", mandatory=True, pytest_nodeid="test_mem.py::test_alloc", description="allocation must fail")
    result = OracleRunner(settings).run(oracle_dir=oracle_dir, workspace=tmp_path / "ws", fixtures=tmp_path, output_dir=tmp_path / "out", specs=[spec], cancel_event=threading.Event())
    assert result.results[0].outcome in (OracleOutcome.FAILED, OracleOutcome.ERROR)
    assert result.results[0].outcome != OracleOutcome.PASSED


def test_runner_enforces_file_size_limit(tmp_path):
    """SV-011: a file larger than the per-process file-size limit can never be written; never PASSED."""
    from medcode.config import ExecutionLimits, Settings
    from medcode.domain.enums import OracleOutcome
    from medcode.domain.models import OracleSpec
    from medcode.oracles.runner import OracleRunner

    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / "test_fsize.py").write_text(
        "import os\n"
        "def test_oversized_file():\n"
        "    path = os.path.join(os.environ['TMPDIR'], 'big.bin')\n"
        "    chunk = b'\\0' * (1024 * 1024)\n"
        "    with open(path, 'wb') as fh:\n"
        "        for _ in range(40):        # 40 MiB against a 32 MiB limit\n"
        "            fh.write(chunk)\n"
        "            fh.flush()\n"
        "    raise AssertionError('file size limit was not enforced')\n"
    )
    (tmp_path / "ws").mkdir()
    settings = Settings(environment="development", data_dir=tmp_path, execution_limits=ExecutionLimits(cpu_seconds=30, wall_seconds=60, fsize_mb=32, pytest_repeats=1))
    spec = OracleSpec(oracle_id="T-O-FUNC-04", family="O-FUNC", severity="MAJOR", mandatory=True, pytest_nodeid="test_fsize.py::test_oversized_file", description="write must fail")
    result = OracleRunner(settings).run(oracle_dir=oracle_dir, workspace=tmp_path / "ws", fixtures=tmp_path, output_dir=tmp_path / "out", specs=[spec], cancel_event=threading.Event())
    assert result.limit_mechanism == "prlimit"
    # Either SIGXFSZ killed the oracle process (negative return code -> ORACLE_ERROR) or the write raised and the
    # test failed. In both cases the outcome is not PASSED and the file never exceeds the limit.
    outcomes = [r.outcome for r in result.results]
    assert OracleOutcome.PASSED not in outcomes and (result.error_code == "ORACLE_ERROR" or result.error_code is None)
    big = tmp_path / "out" / "home" / "big.bin"
    assert not big.exists() or big.stat().st_size <= 32 * 1024 * 1024


@pytest.mark.skipif(os.geteuid() == 0, reason="RLIMIT_NPROC is not enforced for root")
def test_runner_enforces_process_count_limit(tmp_path):
    """SV-010: fork() must fail once the process-count limit is reached (observed by the oracle itself)."""
    from medcode.config import ExecutionLimits, Settings
    from medcode.domain.enums import OracleOutcome
    from medcode.domain.models import OracleSpec
    from medcode.oracles.runner import OracleRunner

    oracle_dir = tmp_path / "oracle"
    oracle_dir.mkdir()
    (oracle_dir / "test_nproc.py").write_text(
        "import os, signal, time\n"
        "def test_fork_is_capped():\n"
        "    children, limited = [], False\n"
        "    try:\n"
        "        for _ in range(256):\n"
        "            try:\n"
        "                pid = os.fork()\n"
        "            except BlockingIOError:          # EAGAIN: RLIMIT_NPROC reached\n"
        "                limited = True\n"
        "                break\n"
        "            if pid == 0:\n"
        "                time.sleep(30)\n"
        "                os._exit(0)\n"
        "            children.append(pid)\n"
        "        assert limited, 'process limit was not enforced'\n"
        "    finally:\n"
        "        for pid in children:\n"
        "            try:\n"
        "                os.kill(pid, signal.SIGKILL)\n"
        "            except ProcessLookupError:\n"
        "                pass\n"
        "        for pid in children:\n"
        "            try:\n"
        "                os.waitpid(pid, 0)\n"
        "            except ChildProcessError:\n"
        "                pass\n"
    )
    (tmp_path / "ws").mkdir()
    settings = Settings(environment="development", data_dir=tmp_path, execution_limits=ExecutionLimits(cpu_seconds=30, wall_seconds=60, nproc=48, pytest_repeats=1))
    spec = OracleSpec(oracle_id="T-O-FUNC-05", family="O-FUNC", severity="MAJOR", mandatory=True, pytest_nodeid="test_nproc.py::test_fork_is_capped", description="fork must fail")
    result = OracleRunner(settings).run(oracle_dir=oracle_dir, workspace=tmp_path / "ws", fixtures=tmp_path, output_dir=tmp_path / "out", specs=[spec], cancel_event=threading.Event())
    assert result.error_code is None and result.limit_mechanism == "prlimit"
    assert result.results[0].outcome == OracleOutcome.PASSED   # the oracle observed fork() being refused
