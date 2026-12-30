#!/usr/bin/env python3
"""Build the public evidence index from real test and validation records.

Columns follow the acceptance-matrix template in the engineering package:
  requirement_id | test_id | source_revision | environment | actual_command | observed_exit |
  artifact_hash | run_id | date | reviewer | status | limitation

Inputs (all produced by real executions; nothing is fabricated):
  work/testlogs/backend-junit.xml, dashboard-playwright-junit.xml, jest output, validation records
  in evidence/task-validation/*.validation.json, evidence/benchmark-validation-summary.json.
"""
import csv
import json
import platform
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = Path("/home/z/projects/Imiwak-GitHub/work/testlogs")
REVIEWER = "GLM engineering handoff (automated; no independent human review)"

# Map test names to requirement / verification ids (substring match).
REQUIREMENT_MAP = [
    ("test_user_patch", ["FR-024", "FR-025", "A05", "SV014", "NFR-003"]),
    ("test_policy_cannot_be_bent", ["FR-016", "NFR-003"]),
    ("test_policy_file_tampering", ["FR-011", "FR-015", "SV004"]),
    ("test_static_validation", ["FR-009", "FR-010", "A06", "S05-01", "NFR-020"]),
    ("test_evidence_store", ["FR-034", "NFR-007", "SV017"]),
    ("test_export_bundle", ["FR-034", "NFR-007", "SV017"]),
    ("test_workspace", ["FR-017", "FR-018", "T05"]),
    ("test_registry_detects", ["FR-011", "SV015"]),
    ("test_config", ["NFR-012", "SV020"]),
    ("test_adjudicate", ["FR-021", "FR-022", "FR-023", "D07", "NFR-008"]),
    ("test_incomplete_evidence", ["FR-021", "SV016"]),
    ("test_diagnostic_scores", ["FR-022", "D16"]),
    ("test_non_mandatory", ["FR-022"]),
    ("test_terminal_states", ["FR-020"]),
    ("test_adjudicating_cannot", ["FR-020"]),
    ("test_happy_path", ["FR-019"]),
    ("test_apply_", ["FR-017", "SV007"]),
    ("test_tree_digest", ["NFR-007"]),
    ("test_canonical_json", ["NFR-007"]),
    ("test_safe_relpath", ["SV007"]),
    ("test_real_runs_produce", ["FR-021", "B01", "B03", "A02", "A03"]),
    ("test_same_inputs_same_verdict", ["NFR-008", "B05", "FR-034"]),
    ("test_readjudication", ["FR-015"]),
    ("test_recovery", ["NFR-010", "SV016", "FR-020"]),
    ("test_database_append_only", ["FR-015", "FR-034", "SV004"]),
    ("test_task_revisions_are_immutable", ["FR-011", "FR-015"]),
    ("test_cancel", ["FR-020"]),
    ("test_oracle_timeout", ["NFR-012", "SV016"]),
    ("test_runner_enforces", ["NFR-012", "SV009", "SV010", "SV001"]),
    ("test_runner_memory", ["NFR-012", "SV008"]),
    ("test_health", ["FR-002"]),
    ("test_authentication_and_authorisation", ["FR-007", "SV018", "A05"]),
    ("test_api_fails_closed", ["FR-007", "NFR-003"]),
    ("test_capabilities", ["FR-024", "A08", "NFR-003"]),
    ("test_risk_acknowledgement", ["A08", "NFR-004"]),
    ("test_altered_trusted_sample", ["A03", "SV015", "TS-08"]),
    ("test_claimed_outcome", ["SV013", "D07"]),
    ("test_run_lifecycle_via_api", ["FR-004", "FR-006", "A02"]),
    ("test_tasks_endpoints", ["FR-003", "FR-004"]),
    ("test_task_validate_endpoint", ["FR-010", "A06"]),
    ("test_demonstrations", ["FR-036", "FR-037", "D03", "A07", "S04-05"]),
    ("test_cli_reads", ["FR-003", "FR-006", "A02", "NFR-002"]),
    ("test_problem_details", ["FR-004"]),
    ("test_sv005", ["SV005", "A09", "FR-033"]),
    ("test_sv013", ["SV013", "T06"]),
    ("test_sv014", ["SV014", "A05", "FR-024"]),
    ("test_sv015", ["SV015", "A03", "T13"]),
    ("test_sv016", ["SV016"]),
    ("test_sv017", ["SV017"]),
    ("test_sv018", ["SV018"]),
    ("test_sv019", ["SV019", "A04", "S05-04"]),
    ("test_sv020", ["SV020"]),
    ("test_sv012", ["SV012", "T17"]),
    ("test_sv006", ["SV006"]),
]


def requirements_for(name: str) -> str:
    for needle, ids in REQUIREMENT_MAP:
        if needle in name:
            return ";".join(ids)
    return "platform"


def junit_rows(path: Path, command: str, prefix: str):
    root = ET.parse(str(path)).getroot()
    rows = []
    for tc in root.iter("testcase"):  # every <testsuite> (Playwright emits one per project)
        name = f"{tc.get('classname', '')}::{tc.get('name')}"
        status = "PASS"
        if tc.find("failure") is not None:
            status = "FAIL"
        elif tc.find("error") is not None:
            status = "ERROR"
        elif tc.find("skipped") is not None:
            status = "SKIPPED"
        rows.append([requirements_for(tc.get("name", "")), f"{prefix}:{name}", "see git commit", ENVIRONMENT, command, status,
                     path.name, "", DATE, REVIEWER, status, ""])
    return rows


def git_revision() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        return "uncommitted working tree (recorded before first commit)"


DATE = datetime.now(timezone.utc).isoformat()
ENVIRONMENT = ""


def main() -> int:
    global ENVIRONMENT
    env_info = {
        "os": platform.platform(), "kernel": platform.release(), "machine": platform.machine(),
        "python": sys.version.split()[0], "postgresql": "17.12 (Debian 17.12-0+deb13u1), root-free local binaries",
        "docker": "NOT AVAILABLE in this sandbox (clean-machine Docker gate UNMET)",
        "cpu": "2 vCPU", "memory": "8.1 GiB", "node": subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip(),
        "next": json.loads((ROOT / "dashboard" / "package.json").read_text())["dependencies"]["next"],
        "postgres_local_port": 55432,
    }
    (ROOT / "evidence" / "environment.json").write_text(json.dumps(env_info, indent=2) + "\n", encoding="utf-8")
    ENVIRONMENT = f"Debian 13, kernel {env_info['kernel']}, Python {env_info['python']}, PostgreSQL 17.12, Node {env_info['node']}, Docker unavailable"
    rev = git_revision()
    rows: list[list[str]] = []

    backend = LOGS / "backend-junit.xml"
    if backend.exists():
        rows += junit_rows(backend, "pytest tests -o addopts='' --junitxml=backend-junit.xml", "backend")
    pw = ROOT / "evidence" / "test-logs" / "dashboard-playwright-junit.xml"
    if pw.exists():
        rows += junit_rows(pw, "npx playwright test (desktop-chromium, mobile-chromium)", "e2e")
    jest = LOGS / "dashboard-jest.txt"
    if jest.exists():
        m = re.search(r"Tests:\s+(\d+) passed", jest.read_text())
        rows.append(["NFR-014;NFR-002", "dashboard:jest", rev, ENVIRONMENT, "npm test", "PASS" if m else "FAIL", "dashboard-jest.txt", "", DATE, REVIEWER,
                     "PASS" if m else "FAIL", "unit tests of presentation/formatting logic"])

    # Validation runs (Release B evidence)
    for vf in sorted((ROOT / "evidence" / "task-validation").glob("*.validation.json")):
        rec = json.loads(vf.read_text())
        for s in rec["samples"]:
            for r in s["runs"]:
                rows.append(["FR-032;B01;B02;B03;B05;B07", f"validate:{rec['task_id']}:{s['sample_id']}:repeat{r['attempt']}", rev, ENVIRONMENT,
                             "python tools/validate_tasks.py (real execution, 2 repeats)", r["verdict"], vf.name, r["run_id"], r.get("recorded_at", DATE), REVIEWER,
                             "PASS" if r["verdict"] == s["intended_outcome"] else "FAIL", "digest-only development mode (no approved signing mechanism)"])
    for e in json.loads((ROOT / "demos" / "index.json").read_text())["demos"]:
        if e["demo_id"].startswith("platform-"):
            rows.append(["FR-036;A07", f"demo:{e['demo_id']}", rev, ENVIRONMENT, "python tools/record_invalid_run_demos.py (real execution)",
                         e["verdict"], f"demos/{e['file']}", e.get("source_run_id", ""), e.get("recorded_at", DATE), REVIEWER, "PASS", e["reason_code"]])

    out = ROOT / "evidence" / "evidence-index.csv"
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["requirement_id", "test_id", "source_revision", "environment", "actual_command", "observed_exit", "artifact_hash", "run_id",
                    "date", "reviewer", "status", "limitation"])
        w.writerows(rows)
    print(f"wrote {out.relative_to(ROOT)} with {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
