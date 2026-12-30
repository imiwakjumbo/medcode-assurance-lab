# Changelog

All notable changes to MedCode Assurance Lab are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). Entries describe what was
actually implemented and verified; unverified items are labelled as such.

## [Unreleased]

### Changed
- Source repository made public (operator decision, 2026-12-30). Publication of the source code is
  not a signed software release: no release artifact exists, the Docker deployment is still unverified
  on a clean machine, and general patch execution remains disabled.
- Licensing policy for project-owned material recorded: Apache-2.0 for application, CLI, dashboard,
  platform-test, tooling and benchmark-baseline code; CC BY 4.0 for synthetic fixtures and
  documentation. Brand assets and protected material are excluded from those licenses.
  `rights/inventory.json` 1.1.0 adds records for `tools/` and the adapted code of conduct, corrects
  the license of the psycopg packages to LGPL-3.0-only, and records the MPL-2.0 / LGPL-3.0-or-later /
  CC BY 4.0 packages in the dashboard build tree (relevant to any distributed image, not to the
  source repository).
- Documentation updated for the public repository: A12 status, the resolved visibility conflict,
  third-party notices, and a re-verification record for the publication session in
  `docs/evidence-and-reproducibility.md`.

### Fixed
- Dashboard end-to-end check *runs list and run detail expose one canonical verdict record* no longer
  depends on which run happens to be listed first. On a replay-only installation the first run is the
  staged worker-restart replay, whose event history starts at `QUEUED`; the check previously asserted
  `RECEIVED` and failed in that state (12 passed, 2 failed).

### Re-verified in the publication session (without protected assets)
- Backend: 52 passed, 41 skipped (the 41 need the protected oracle pack and samples), 0 failed.
- Resource-limit enforcement exercised independently through the oracle runner: 6 of 6 behaved as
  required, including the fail-closed `LIMITS_NOT_APPLIED` path when `prlimit` is unavailable.
- Dashboard: typecheck clean, 12 Jest checks and 14 Playwright checks passed.
- Not re-run: Release-B validation of the 12 tasks and the Docker deployment.

## [0.1.0] - 2026-12-30

Restricted release (Release A + Release B of the engineering package). **Not a general
patch evaluator.** No release artifact has been published; this changelog describes the
state of the `main` branch.

### Added
- FastAPI/Pydantic control plane with versioned REST API (`/api/v1`), bearer-token roles
  (`viewer`, `evaluator`, `admin`), RFC 9457 problem details, request auditing and fail-closed
  behaviour when authentication is not configured.
- Python CLI (`medcode`) with stable exit codes; run-related commands read the same canonical
  records as the API and dashboard.
- Restricted execution coordinator: fresh per-run workspaces, strict unified-diff applier,
  protected pytest oracles executed under `prlimit`-enforced CPU/memory/process/file-size limits and a
  wall-clock timeout, pre- and post-execution workspace integrity checks (O-META), repeatability
  checks (O-REPRO) and content-addressed evidence.
- Deterministic verdict policy v1 (`PASS`, `FAIL`, `CRITICAL_FAIL`, `INVALID_RUN`); diagnostic scores
  are non-authoritative; append-only verdicts with linked re-adjudication; startup recovery turns
  interrupted runs into `INVALID_RUN`; cancellation carries no verdict.
- Trusted-sample allowlist bound to artifact SHA-256; oracle pack verification with fail-closed
  signature policy (strict mode blocks until an approved signing mechanism exists).
- PostgreSQL 17 schema with append-only triggers and immutable task revisions; migration runner with
  tamper detection.
- Next.js 16 / React 19 / TypeScript / Tailwind CSS 4 dashboard: Overview, Task Library, Evaluation
  Runs, Evidence Explorer (RECORDED REPLAY), Research Analysis (explicitly empty), Administration/Policy.
- Public healthcare benchmark pack `public-healthcare-v1@1.0.0`: **12 validated tasks**, two in each
  of clinical data integrity, FHIR R4 interoperability, healthcare API security, laboratory ETL,
  analytics/reporting and repository regression, with pinned baselines, synthetic fixtures and
  FHIR R4 4.0.1 subset records.
- 52 sanitized recorded demonstrations covering all four verdicts (24 PASS, 16 CRITICAL_FAIL, 8 FAIL,
  4 INVALID_RUN), plus `evidence/` with the validation summary, per-task validation records and a
  208-row evidence index.
- Non-executing static task validation (`medcode tasks validate`, `POST /api/v1/tasks/validate`) with
  an execution guard.
- Docker images and Compose configuration (loopback-only, non-root, read-only rootfs, dropped
  capabilities, resource limits); GitHub Actions workflow (disabled by default).
- Documentation: installation, architecture, API, CLI, task authoring, evaluation methodology,
  security model, release verification, licensing/provenance, evidence and reproducibility, known
  limitations, requirements traceability.

### Verified in this revision
- 93 backend tests (unit, integration against PostgreSQL 17.12, SV-mapped security checks), 14 Playwright
  end-to-end checks (desktop and mobile), 12 Jest unit tests — all passing.
- 96 real validation executions (12 tasks × 4 samples × 2 repeats) with identical repeat outcomes; every
  resource limit is exercised by a test (CPU, wall-clock, memory, process count, file size).

### Not verified / blocked (see docs/known-limitations.md)
- Docker clean-machine installation (no Docker available in the build environment).
- Release signing: no mechanism approved; `medcode release verify` reports BLOCKED by design.
- General user-patch execution: disabled; isolation technology not approved.
- Independent external security review: none.
- Research track (AI coding-agent comparison): not run.

### Security
- The oracle runner no longer falls back to a weaker `setrlimit` hook when `prlimit` is unavailable: it fails
  closed with `LIMITS_NOT_APPLIED` (`INVALID_RUN`) before any process starts (NFR-012, SV-008..SV-011).
- `medcode doctor`'s residual-risk notice key is now `residual_risk_notice` in every code path.
- The CLI classifies an unreachable API as `API_UNREACHABLE` with exit code 7 (previously a generic
  `INTERNAL_ERROR` with exit code 1).
- A task manifest whose unrepaired baseline is expected to `PASS` is rejected (tasks must be fail-to-pass).

### Known issues
- Candidate-caused pytest collection or import errors produce `INVALID_RUN` rather than `FAIL`
  (deliberate fail-closed choice in Release A; to be refined with the Release C policy).
- The GitHub social preview cannot be set through the REST API; it must be uploaded manually.
