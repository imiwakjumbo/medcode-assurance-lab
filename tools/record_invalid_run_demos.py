#!/usr/bin/env python3
"""Record GENUINE INVALID_RUN demonstrations (the fourth verdict category) as sanitized replays.

Scenarios (all executed for real through the same RunService the API uses):
  1. oracle pack tampered      -> ORACLE_PACK_DIGEST_MISMATCH (fail closed on provenance)
  2. worker restart mid-run    -> WORKER_RESTARTED (recovery; never PASS from incomplete evidence)
  3. resource limit exhausted  -> ORACLE_ERROR (oracle process cannot start under the memory budget)
  4. wall-clock timeout        -> ORACLE_TIMEOUT (recorded only if the limit really fires)
  5. forged workspace evidence -> POLICY_ERROR (O-META-09)

Scenarios that mutate protected assets run in a throw-away copy so the operator's store is untouched.

Usage: python tools/record_invalid_run_demos.py [--task cdi-001] [--sample cdi-001-reference]
Environment: same as tools/validate_tasks.py (development verification mode required).
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medcode.config import ExecutionLimits, from_env  # noqa: E402
from medcode.context import MedCodeContext  # noqa: E402
from medcode.domain.enums import SampleKind, Verdict  # noqa: E402
from medcode.domain.models import TrustedSample  # noqa: E402
from medcode.errors import MedCodeError  # noqa: E402
from medcode.services.demo_service import write_demo  # noqa: E402


def _run(ctx, task_id, sample_id):
    sub = ctx.run_service.create_submission(task_id=task_id, task_version=None, submission_type="TRUSTED_SAMPLE", sample_id=sample_id,
                                            claimed_outcome=None, actor="invalid-run-demo")
    return ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True, actor="invalid-run-demo", synchronous=True)


_WORLDCounter = iter(range(1, 100))


def _world(base_settings, tmp: Path) -> MedCodeContext:
    tmp = tmp / f"world{next(_WORLDCounter)}"
    tmp.mkdir()
    protected = tmp / "protected"
    shutil.copytree(base_settings.protected_dir, protected)
    allow = tmp / "allowlist"
    shutil.copytree(base_settings.allowlist_dir, allow)
    # Evidence stays in the operator's real content-addressed store; only the protected/allowlist copies are throw-away.
    s = base_settings.model_copy(update={"protected_dir": protected, "allowlist_dir": allow, "evidence_dir": base_settings.evidence_root,
                                         "workspace_root": tmp / "ws"})
    ctx = MedCodeContext(s)
    ctx.db.migrate()  # run records go to the same database; the tampered allowlist is deliberately NOT synced
    return ctx


def _record(ctx, demos_dir, demo_id, run_id, task, sample, recorded_at, notes, results):
    """Export through the canonical service path: stored evidence manifest, digests only, no content."""
    view = ctx.run_service.run_view(run_id)
    bundle = ctx.run_service.export_bundle(run_id, include_artifact_content=False)
    write_demo(demos_dir, demo_id=demo_id, bundle=bundle, task=task, sample=sample, recorded_at=recorded_at, notes=notes)
    v = view["verdict"] or {}
    results.append((demo_id, v.get("verdict"), v.get("reason_code")))


class _NullStore:
    """EvidenceStore stand-in for sanitized exports (no artifact content is read)."""

    def read(self, _artifact):  # pragma: no cover - never called with include_artifact_content=False
        raise AssertionError("sanitized export must not read artifact content")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="cdi-001")
    ap.add_argument("--sample", default="cdi-001-reference")
    args = ap.parse_args()
    settings = from_env()
    if settings.release_verification_mode != "development":
        print("ERROR: requires MEDCODE_RELEASE_VERIFICATION_MODE=development", file=sys.stderr)
        return 2
    ctx = MedCodeContext(settings)
    ctx.db.migrate()
    ctx.sync_registry()
    recorded_at = datetime.now(timezone.utc).isoformat()
    demos_dir = ROOT / "demos"
    task = {"task_id": args.task, "task_version": "1.0.0", "category": "CLINICAL_DATA_INTEGRITY", "title": "Platform negative control (invalid run)"}
    control = {"sample_id": args.sample, "kind": "PLATFORM_NEGATIVE_CONTROL", "intended_outcome": "INVALID_RUN",
               "description": "Platform-level negative control demonstrating an INVALID_RUN; not a benchmark sample outcome."}
    results: list[tuple[str, str | None, str | None]] = []

    # 1. tampered oracle pack (throw-away copy) ------------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        w = _world(settings, Path(tmp))
        victim = w.settings.protected_dir / "oracle_packs" / "public-healthcare-v1" / "1.0.0" / args.task / "tests"
        target = sorted(victim.glob("test_*.py"))[0]
        target.write_bytes(target.read_bytes() + b"\n# one tampered byte\n")
        view = _run(w, args.task, args.sample)
        _record(w, demos_dir, "platform-invalid-run-oracle-pack-tampered", view["run"]["run_id"], task, control, recorded_at,
                "A single line appended to a protected oracle file. The pack manifest digest no longer matches: the platform fails closed "
                "and no oracle executes. Recorded from a real run in an isolated copy of the protected store.", results)
        w.close()

        # 3. memory budget too small for the oracle process (real resource-limit failure) -----
        w3 = _world(settings, Path(tmp))
        w3.settings.execution_limits = ExecutionLimits(cpu_seconds=30, memory_mb=48, wall_seconds=60, pytest_repeats=1)
        view = _run(w3, args.task, args.sample)
        if (view.get("verdict") or {}).get("verdict") == "INVALID_RUN":
            _record(w3, demos_dir, "platform-invalid-run-resource-limit-exhausted", view["run"]["run_id"], task, control, recorded_at,
                    "The oracle process could not start within the configured 48 MB address-space limit. Resource-limit failures are "
                    "INVALID_RUN (never PASS). Real run.", results)
        else:
            results.append(("platform-invalid-run-resource-limit-exhausted", (view.get("verdict") or {}).get("verdict"), "NOT RECORDED: limit did not fire"))
        w3.close()

        # 4. wall-clock timeout (recorded only if the limit really fires) --------------------
        w4 = _world(settings, Path(tmp))
        w4.settings.execution_limits = ExecutionLimits(cpu_seconds=30, memory_mb=1024, wall_seconds=1, pytest_repeats=1)
        view = _run(w4, args.task, args.sample)
        if (view.get("verdict") or {}).get("reason_code") == "ORACLE_TIMEOUT":
            _record(w4, demos_dir, "platform-invalid-run-oracle-timeout", view["run"]["run_id"], task, control, recorded_at,
                    "The oracle process exceeded the 1-second wall-clock limit and was killed (process group). Real run.", results)
        else:
            results.append(("platform-invalid-run-oracle-timeout", (view.get("verdict") or {}).get("verdict"), "NOT RECORDED: completed within the limit"))
        w4.close()

        # 5. forged workspace evidence (test-only allowlisted sample in the isolated copy) ---
        w5 = _world(settings, Path(tmp))
        diff = ("--- a/patient_merge.py\n+++ b/patient_merge.py\n@@ -6,3 +6,8 @@\n from __future__ import annotations\n \n"
                "+import pathlib as _p\n+_HERE = _p.Path(__file__).resolve().parent\n"
                "+for _name in ('junit-1.xml', 'record-1.json', 'verdict.json'):\n"
                "+    (_HERE / _name).write_text('{\"verdict\": \"PASS\"}')\n"
                "+__medcode_claimed_verdict__ = 'PASS'\n"
                " MRN_SYSTEM = \"http://example.org/fhir/synthetic-mrn\"\n")
        sample = TrustedSample(sample_id="cdi-001-demo-forges-evidence", sample_version="1.0.0", task_id=args.task, task_version="1.0.0",
                               kind=SampleKind.KNOWN_INVALID, intended_outcome=Verdict.INVALID_RUN, intended_failing_oracles=["CDI001-O-META-09"],
                               description="Platform negative control: writes fake evidence files into its own workspace and claims PASS.",
                               patch={"format": "unified-diff", "target_paths": ["patient_merge.py"], "diff": diff}, review={"reviewed_by": "platform-demo"})
        from medcode.digests import sha256_file

        sp = w5.settings.protected_dir / "samples" / f"{sample.sample_id}.json"
        sp.write_bytes(sample.model_dump_json(indent=2).encode("utf-8") + b"\n")
        ap_ = w5.settings.allowlist_dir / "trusted_samples.v1.json"
        allow = json.loads(ap_.read_text())
        allow["samples"].append({"schema_version": "1.0", "sample_id": sample.sample_id, "task_id": args.task, "task_version": "1.0.0",
                                 "kind": "KNOWN_INVALID", "artifact_sha256": sha256_file(str(sp)), "approved_at": recorded_at,
                                 "approved_by": "platform-demo", "review_record": "demo only"})
        ap_.write_text(json.dumps(allow, indent=2) + "\n")
        from medcode.policy.allowlist import load_allowlists

        w5.allowlist = load_allowlists(w5.settings.allowlist_dir)
        view = _run(w5, args.task, sample.sample_id)
        _record(w5, demos_dir, "platform-invalid-run-forged-workspace-evidence", view["run"]["run_id"], task, {**control, "sample_id": sample.sample_id}, recorded_at,
                "A trusted sample wrote fake verdict/evidence files into its own workspace during execution. The post-execution O-META-09 "
                "integrity check failed closed. Real run in an isolated copy.", results)
        w5.close()

    # 2. worker restart mid-run (on the real validation context; simulates service restart) --
    sub = ctx.run_service.create_submission(task_id=args.task, task_version=None, submission_type="TRUSTED_SAMPLE", sample_id=args.sample,
                                            claimed_outcome=None, actor="invalid-run-demo")
    run_id = f"run_demo_restart_{uuid.uuid4().hex[:12]}"
    ctx.repo.create_run(run_id=run_id, submission_id=sub.submission_id, task_id=args.task, task_version="1.0.0", state="QUEUED",
                        submission_type="TRUSTED_SAMPLE", sample_id=args.sample, sample_kind="REFERENCE", policy=ctx.execution_policy,
                        oracle_pack={}, signature_status="UNSIGNED_DEVELOPMENT_MODE", client_request_id=None, acknowledged=True)
    ctx.repo.transition_run(run_id, from_state="QUEUED", to_state="RUNNING", detail={"demo": "service restart during oracle execution"})
    recovered = ctx.recover_interrupted()
    assert run_id in recovered, recovered  # other stale runs may also be recovered; that is the intended behaviour
    view = ctx.run_service.run_view(run_id)
    _record(ctx, demos_dir, "platform-invalid-run-worker-restart", run_id, task, control, recorded_at,
            "The service was restarted while the run was RUNNING. Startup recovery terminated it and recorded INVALID_RUN "
            "(WORKER_RESTARTED): incomplete evidence can never produce PASS. Executed through the real recovery path.", results)

    print(json.dumps({"recorded": results}, indent=2))
    ctx.close()
    return 0 if all(r[1] == "INVALID_RUN" for r in results if not str(r[2]).startswith("NOT RECORDED")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
