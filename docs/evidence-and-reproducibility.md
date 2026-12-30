# Evidence and reproducibility

Every number in the README and changelog is backed by a file in `evidence/`. Nothing was
fabricated: records come from real executions of the commands below on the build host described in
`evidence/environment.json`.

## Layout

| Path | Content |
|---|---|
| `evidence/benchmark-validation-summary.json` | Release-B gate result: tasks considered / validated / quarantined, per category, gate met |
| `evidence/task-validation/<task_id>.validation.json` | Per task: every sample's run ids, verdicts, failing oracles, repeats, evidence digests |
| `evidence/evidence-index.csv` | One row per test and per validation run: requirement ids, command, exit status, artifact hash, run id, date, reviewer, status, limitation |
| `evidence/environment.json` | Host profile and tool versions used for the recorded runs |
| `evidence/test-logs/backend-junit.xml` | JUnit record of the backend test suite (93 tests) |
| `evidence/test-logs/dashboard-playwright-junit.xml` | JUnit record of the dashboard end-to-end suite (14 checks) |
| `evidence/test-logs/dashboard-jest.txt` | Dashboard unit tests (12) |
| `evidence/test-logs/validation-final.txt` | Console record of the Release-B validation pipeline |
| `evidence/test-logs/invalid-run-demos.txt` | INVALID_RUN demonstration scenarios and their outcomes |
| `evidence/test-logs/check-task-all-variants.txt` | Per-task oracle check across baseline / reference / invalid / alternative |
| `evidence/test-logs/build-protected-assets.txt` | Protected-asset build log (digests only) |
| `demos/*.json`, `demos/index.json` | 52 sanitized RECORDED REPLAY bundles of real runs (digests only) |
| `docs/screenshots/*.png` | Dashboard screenshots taken from a live server during the e2e run |

## Recorded results (2026-12-30)

| Check | Result |
|---|---|
| Backend tests (`pytest tests`) | **93 passed**, 1 upstream deprecation warning, exit 0 |
| Dashboard unit tests (`jest`) | **12 passed** |
| Dashboard end-to-end (`playwright test`, desktop + mobile) | **14 passed** |
| Release-B validation (`tools/validate_tasks.py`) | **12 / 12 validated**, 0 quarantined, gate met |
| Real validation executions | 96 (12 tasks × 4 samples × 2 repeats), identical repeat outcomes |
| Recorded demonstrations | 52 replays: 24 PASS · 16 CRITICAL_FAIL · 8 FAIL · 4 INVALID_RUN |
| Repository audit (`tools/audit_repo.py`) | PASS, 0 findings |
| Release verification (`medcode release verify`) | **BLOCKED** (no approved signing mechanism) — expected |

## Re-verification in the publication session (2026-12-30)

A second session recovered the repository from GitHub at commit `a0f09bfe` and re-ran the checks it
could **without the protected oracle pack and trusted samples** (that session had no access to them).
Environment: Debian 13, kernel 5.10.134, x86_64, Python 3.12.16, PostgreSQL 17.12 (Debian package, run
from a user prefix), Node 24.24.0, `prlimit` from util-linux 2.41.5, Chromium via Playwright 1.57.0;
no root, no Docker.

| Check | Result | Note |
|---|---|---|
| Backend tests (`pytest tests -o addopts="" -q`) | **52 passed, 41 skipped, 0 failed** | 93 collected. Every skip is `protected directory not available`; the 41 are the API integration, execution-pipeline and SV security tests that need the protected assets. The recorded full run above (93 passed) remains the last complete execution. |
| Resource-limit enforcement (independent probes through `OracleRunner`) | 6 of 6 behaved as required | Missing `prlimit` → `LIMITS_NOT_APPLIED` before any process starts; 600 MB allocation under a 200 MB limit → `FAILED`; 10 MB write under a 1 MB limit → `FAILED`; CPU-bound process killed at the CPU limit; `fork()` capped by the process limit; wall-clock limit → `ORACLE_TIMEOUT` with no leftover process. These probes use scratch test files, not protected oracles. |
| CLI against an unreachable API | `API_UNREACHABLE`, exit code 7 | Human-readable and JSON output |
| Task manifest whose baseline is expected to `PASS` | rejected, `SCHEMA_INVALID`, exit 3 | fail-to-pass rule |
| Replay consistency (`bundle_problems` over all 52 replays) | 52 of 52 verify | 49 contain repeated content-addressed digests; no artifact content in any replay |
| Dashboard typecheck (`tsc --noEmit`) | clean | |
| Dashboard unit tests (`jest`) | **12 passed** | |
| Dashboard end-to-end (`playwright test`, desktop + mobile) | **14 passed** | Real API + production build, replay-only database. Before the correction described below, 12 passed and 2 failed. |
| Repository audit (`tools/audit_repo.py`) | PASS, 0 findings | Its protected-content fingerprint check needs `--protected-src` and was therefore inactive; the replays were inspected independently instead. |
| Release-B validation (`tools/validate_tasks.py`) | **not run** | requires the protected assets |
| Docker / Compose | **not run** | Docker unavailable |

The two end-to-end failures led to one correction: the test *runs list and run detail expose one
canonical verdict record* asserted that the first listed run's events contain `RECEIVED`. On a
replay-only installation the first run is always the worker-restart replay, whose history starts at
`QUEUED` (see below), so the assertion depended on incidental database state. The assertion now
accepts either `RECEIVED` or `QUEUED`; the canonical-record checks in that test are unchanged.

Nothing in the recorded evidence files under `evidence/` was regenerated by this session; the table
above is the record of that session's own runs.

## Reproducing

Prerequisites: Linux x86_64, Python 3.12, PostgreSQL 17, Node.js 24, `prlimit`; protected assets in
`MEDCODE_PROTECTED_DIR`; the environment variables in `.env.example`.

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"

# 1. backend tests (needs MEDCODE_TEST_PG_ADMIN_URL pointing at a maintenance database)
pytest -q -p no:cacheprovider --rootdir . --confcutdir . -o addopts= --junitxml=backend-junit.xml

# 2. static validation never executes task code
for t in tasks/*/; do medcode tasks validate "$t" >/dev/null || echo "INVALID $t"; done

# 3. Release-B validation: real runs, two repeats each (development verification mode required)
python tools/validate_tasks.py
python tools/record_invalid_run_demos.py

# 4. dashboard
cd dashboard && npm ci && npm run build && npx jest && npx playwright test

# 5. evidence index and repository audit
python tools/build_evidence_index.py
python tools/audit_repo.py --staged
```

Re-runs reproduce the same verdicts and oracle outcomes (fixtures are deterministic; oracle
execution is repeated and compared). Run ids, timestamps and log hashes naturally differ; the
validation records are therefore *records of specific executions*, not reproducible byte-for-byte.

## Verifying a replay or an export

```bash
medcode evidence verify demos/<demo_id>.json        # re-hashes every listed artifact against the manifest
medcode runs export <run_id> --verify                # export from a live API and verify in one step
```

## Limits of this evidence (read before relying on it)

* All records were produced on **one** host (Debian 13, kernel 5.10, x86_64, Python 3.12.16,
  PostgreSQL 17.12, Node 24.24.0) by the implementer. No independent party has reproduced them.
* Validation runs used **digest-only** verification (`UNSIGNED_DEVELOPMENT_MODE`).
* Docker was **not available** on the build host: container builds, the Compose stack and the
  GitHub Actions workflow were not executed.
* The evidence index was recorded **before the first commit** from the working tree that became that
  commit; rows therefore say `see git commit` / `uncommitted working tree (recorded before first
  commit)` rather than embedding a hash of a commit that could not yet exist.
* The reviewer field is "automated; no independent human review" for every row — because that is
  the truth.
* One INVALID_RUN scenario (wall-clock timeout) could not be recorded as a replay because the oracle
  completed within the limit; it is covered by automated tests instead.
* The worker-restart replay (`platform-invalid-run-worker-restart`) exercises the **real** startup
  recovery path, but the interruption itself was staged: `tools/record_invalid_run_demos.py` creates a
  run directly in the `QUEUED` state, moves it to `RUNNING` without executing an oracle, and then
  runs recovery, which terminates the run with `INVALID_RUN` / `WORKER_RESTARTED`. Its event history
  therefore starts at `QUEUED`, and it has no observations or artifacts. The other three
  `INVALID_RUN` replays are recordings of real runs.
