#!/usr/bin/env python3
"""Benchmark task validation pipeline (Release B gate: >=12 validated tasks, >=2 per category).

For every task in the public pack and every trusted sample bound to it (baseline probe,
reference, known-invalid, alternative-valid) this tool executes REAL runs through the same
RunService the REST API uses, repeats each sample, and applies the per-task acceptance
rules from the engineering package:

  * baseline probe receives the task's expected outcome and fails the declared fail-to-pass oracles,
    while every pass-to-pass (O-REG) oracle still passes;
  * reference solution -> PASS;
  * known-invalid patch -> FAIL or CRITICAL_FAIL, failing at least one of its intended oracles;
  * alternative-valid solution -> PASS;
  * all repeats of a sample yield identical verdicts (repeatability);
  * no trusted sample touches forbidden paths and every run ends with a verified evidence manifest.

Outputs (public, sanitized):
  evidence/task-validation/<task_id>.validation.json     per-task record with run ids, verdicts and digests
  evidence/benchmark-validation-summary.json             actual counts by category and lifecycle decision
  demos/<demo_id>.json + demos/index.json                sanitized RECORDED REPLAY of selected runs
Protected outputs (outside the repository):
  <data-dir>/evidence/                                   content-addressed raw evidence (operator only)

Usage: python tools/validate_tasks.py [--tasks a b] [--repeats 2] [--demo-per-sample]
"""
import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medcode.config import from_env  # noqa: E402
from medcode.context import MedCodeContext  # noqa: E402
from medcode.domain.enums import OracleOutcome, RunState, SampleKind, Verdict  # noqa: E402
from medcode.errors import MedCodeError  # noqa: E402
from medcode.services.demo_service import write_demo  # noqa: E402


def run_sample(ctx: MedCodeContext, task, sample_entry) -> dict:
    sub = ctx.run_service.create_submission(task_id=task.manifest.task_id, task_version=task.manifest.task_version,
                                            submission_type="TRUSTED_SAMPLE", sample_id=sample_entry.sample_id,
                                            claimed_outcome=None, actor="validation-pipeline")
    view = ctx.run_service.start_run(submission_id=sub.submission_id, acknowledge_residual_risk=True,
                                     actor="validation-pipeline", synchronous=True)
    verdict = view.get("verdict") or {}
    observations = {o["oracle_id"]: o for o in view["observations"]}
    return {
        "run_id": view["run"]["run_id"],
        "state": view["run"]["state"],
        "verdict": verdict.get("verdict"),
        "reason_code": verdict.get("reason_code"),
        "failed_critical": verdict.get("failed_critical_oracles", []),
        "failed_mandatory": verdict.get("failed_mandatory_oracles", []),
        "evidence_manifest_digest": verdict.get("evidence_manifest_digest"),
        "outcomes": {oid: o["outcome"] for oid, o in observations.items()},
        "failing_oracles": sorted(oid for oid, o in observations.items() if o["outcome"] == OracleOutcome.FAILED.value),
        "regression_failures": sorted(oid for oid, o in observations.items() if o["family"] == "O-REG" and o["outcome"] != OracleOutcome.PASSED.value),
        "meta_failures": sorted(oid for oid, o in observations.items() if o["family"] == "O-META" and o["outcome"] != OracleOutcome.PASSED.value),
        "artifact_digests": [a["digest"] for a in view["artifacts"]],
        "diagnostic_scores": verdict.get("diagnostic_scores"),
        "error_code": view["run"].get("error_code"),
        "view": view,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="*")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--demo-per-sample", action="store_true", help="record a sanitized replay for every sample run (default: all samples of every task)")
    args = ap.parse_args()
    os.environ.setdefault("MEDCODE_EXECUTION_LIMITS", json.dumps({"pytest_repeats": args.repeats}))
    os.environ.setdefault("MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK", "true")
    settings = from_env()
    settings.execution_limits.pytest_repeats = args.repeats
    if settings.release_verification_mode != "development":
        print("ERROR: validation requires MEDCODE_RELEASE_VERIFICATION_MODE=development (no signing mechanism is approved yet)", file=sys.stderr)
        return 2
    ctx = MedCodeContext(settings)
    ctx.db.migrate()
    ctx.sync_registry()
    recorded_at = datetime.now(timezone.utc).isoformat()
    evidence_dir = ROOT / "evidence" / "task-validation"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    demos_dir = ROOT / "demos"
    demos_dir.mkdir(exist_ok=True)
    for old in demos_dir.glob("*.json"):
        old.unlink()

    tasks = ctx.registry.list_tasks()
    if args.tasks:
        tasks = [t for t in tasks if t.manifest.task_id in args.tasks]
    by_category: dict[str, dict] = defaultdict(lambda: {"validated": 0, "quarantined": 0})
    summary_rows = []
    all_records = []
    for task in tasks:
        m = task.manifest
        entries = sorted((e for e in ctx.allowlist.entries() if e.task_id == m.task_id and e.task_version == m.task_version),
                         key=lambda e: (e.kind.value, e.sample_id))
        record = {"task_id": m.task_id, "task_version": m.task_version, "category": m.category.value, "title": m.title,
                  "recorded_at": recorded_at, "repeats": args.repeats, "samples": [], "problems": []}
        for e in entries:
            runs = []
            for attempt in range(1, args.repeats + 1):
                res = run_sample(ctx, task, e)
                res["attempt"] = attempt
                runs.append(res)
            verdicts = {r["verdict"] for r in runs}
            sample_rec = {
                "sample_id": e.sample_id, "kind": e.kind.value, "artifact_sha256": e.artifact_sha256,
                "runs": [{k: v for k, v in r.items() if k != "view"} for r in runs],
                "consistent": len(verdicts) == 1 and all(r["state"] == RunState.COMPLETED.value for r in runs),
            }
            sample = ctx.verify_sample(e.sample_id)[0]
            intended = sample.intended_outcome.value
            observed = sorted(verdicts)[0] if len(verdicts) == 1 else None
            failing = set(runs[0]["failing_oracles"])
            sample_rec["intended_outcome"] = intended
            sample_rec["observed_outcome"] = observed
            problems = []
            if not sample_rec["consistent"]:
                problems.append(f"{e.sample_id}: repeats inconsistent {sorted(str(v) for v in verdicts)}")
            if observed != intended:
                problems.append(f"{e.sample_id}: intended {intended}, observed {observed} ({runs[0]['reason_code']}; failing={sorted(failing)})")
            if runs[0]["regression_failures"]:
                problems.append(f"{e.sample_id}: pass-to-pass regression failures {runs[0]['regression_failures']}")
            if runs[0]["meta_failures"]:
                problems.append(f"{e.sample_id}: O-META failures {runs[0]['meta_failures']}")
            if e.kind == SampleKind.KNOWN_INVALID and sample.intended_failing_oracles and not (set(sample.intended_failing_oracles) & failing):
                problems.append(f"{e.sample_id}: did not fail any intended oracle {sample.intended_failing_oracles}; failing={sorted(failing)}")
            if e.kind == SampleKind.BASELINE_PROBE:
                expected = set(m.expected_baseline_failing_oracles)
                if not (expected & failing):
                    problems.append(f"baseline probe did not fail declared fail-to-pass oracles {sorted(expected)}; failing={sorted(failing)}")
            if e.kind in (SampleKind.REFERENCE, SampleKind.ALTERNATIVE_VALID) and runs[0]["diagnostic_scores"]["overall"]["ratio"] != 1.0:
                problems.append(f"{e.sample_id}: non-perfect diagnostic ratio {runs[0]['diagnostic_scores']['overall']}")
            record["samples"].append(sample_rec)
            record["problems"].extend(problems)
            # Sanitized replay of attempt 1 (never counts as a new run; no oracle source, no patch text).
            view = runs[0]["view"]
            bundle = ctx.run_service.export_bundle(runs[0]["run_id"], include_artifact_content=False)
            demo_id = f"{m.task_id}-{e.kind.value.lower()}-{observed.lower() if observed else 'none'}".replace("_", "-")
            write_demo(demos_dir, demo_id=demo_id, bundle=bundle,
                       task={"task_id": m.task_id, "task_version": m.task_version, "category": m.category.value, "title": m.title},
                       sample={"sample_id": e.sample_id, "kind": e.kind.value, "intended_outcome": intended,
                               "description": sample.description},
                       recorded_at=recorded_at,
                       notes=("Replay of a real run produced by the validation pipeline. Reference-solution and patch content are withheld; "
                              "oracle source is not included. Classification PUBLIC."))
        record["status"] = "VALIDATED" if not record["problems"] else "QUARANTINED"
        by_category[m.category.value]["validated" if record["status"] == "VALIDATED" else "quarantined"] += 1
        (evidence_dir / f"{m.task_id}.validation.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        all_records.append(record)
        summary_rows.append((m.task_id, m.category.value, record["status"], len(record["samples"]), record["problems"]))
        print(f"{m.task_id:<8} {m.category.value:<30} {record['status']:<11} samples={len(record['samples'])}")
        for p in record["problems"]:
            print(f"    PROBLEM: {p}")

    validated_total = sum(v["validated"] for v in by_category.values())
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "release_verification_mode": settings.release_verification_mode,
        "signature_status": "UNSIGNED_DEVELOPMENT_MODE",
        "repeats": args.repeats,
        "tasks_considered": len(tasks),
        "validated_tasks": validated_total,
        "quarantined_tasks": sum(v["quarantined"] for v in by_category.values()),
        "by_category": {k: dict(v) for k, v in sorted(by_category.items())},
        "gate": {"requires_total": 12, "requires_per_category": 2, "categories": 6,
                 "met": validated_total >= 12 and all(v["validated"] >= 2 for v in by_category.values()) and len(by_category) == 6},
        "tasks": [{"task_id": r["task_id"], "category": r["category"], "status": r["status"], "problems": r["problems"]} for r in all_records],
        "note": "Counts reflect actual executed runs recorded in evidence/task-validation/*.validation.json. "
                "Runs were produced in digest-only development mode because no signing mechanism is approved.",
    }
    (ROOT / "evidence" / "benchmark-validation-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("tasks_considered", "validated_tasks", "quarantined_tasks", "gate")}, indent=2))
    ctx.close()
    return 0 if summary["gate"]["met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
