<img src="docs/assets/medcode-assurance-lab-banner.png" alt="MedCode Assurance Lab — Healthcare AI Coding Evaluation & Assurance: Independent Oracles, Reproducible Evidence, Secure by Design" width="100%">

# MedCode Assurance Lab

Self-hosted healthcare AI coding evaluation and assurance platform with reproducible, evidence-backed benchmarks.

MedCode Assurance Lab evaluates code changes to healthcare software against **independently controlled behavioural tests** (oracles), producing one of four categorical verdicts — `PASS`, `FAIL`, `CRITICAL_FAIL`, `INVALID_RUN` — together with immutable, content-addressed evidence. It is built for the question: *how reliably can AI coding agents implement, repair and maintain healthcare software while preserving data integrity, interoperability, security and existing behaviour?*

> **Status: restricted release (Release A/B). Trusted samples only.**
> This release executes **only project-supplied, reviewed, hash-verified trusted samples**. It **does not evaluate users' own patches**. General patch execution is disabled until an approved isolation technology passes documented security tests *and* the operator separately authorises it. Docker packaging is not proof of hostile-code containment. No independent external security review has been performed. See [Known limitations](docs/known-limitations.md) and [Security model](docs/security-model.md).
>
> The source repository is public. That is a publication of source code, **not** a signed software release: no release artifact has been published, and the Docker deployment has not been verified on a clean machine.

## What is actually implemented and verified

| Area | State | Evidence |
|---|---|---|
| FastAPI/Pydantic REST API, Python CLI, Next.js/TypeScript/Tailwind dashboard | implemented; 93 backend tests, 14 Playwright e2e checks (desktop + mobile), 12 Jest unit tests pass | [evidence index](evidence/evidence-index.csv) |
| PostgreSQL 17 persistence (append-only verdicts, events, audit; task revisions immutable) | implemented and tested against PostgreSQL 17.12 | `tests/integration`, `tests/security` |
| Four authoritative verdicts from a versioned, deterministic policy; diagnostics never change a verdict | implemented; real recorded demonstrations of all four verdicts (52 sanitized replays) | [Evidence Explorer data](demos/index.json) |
| Healthcare benchmark pack | **12 validated tasks**, 2 in each of 6 categories; each with pinned baseline, synthetic fixtures, reference solution, known-invalid patch, alternative-valid solution, independent oracles, 2-repeat reproducibility | [validation summary](evidence/benchmark-validation-summary.json) |
| Restricted execution (trusted samples only, fail-closed provenance, resource limits) | implemented; SV-mapped security tests | `tests/security/test_sv_checks.py` |
| Docker self-hosting | configuration provided; **clean-machine installation NOT verified** (no Docker in the build sandbox) | [Installation](docs/installation.md) |
| Release signing | **no signing mechanism approved**; release verification fails closed by design | [Release verification](docs/release-verification.md) |

Counts above reflect real executions recorded on 2026-12-30 in the build environment described in [evidence/environment.json](evidence/environment.json). Nothing on this page is simulated. An independent re-verification on the same date, **without** the protected oracle pack and samples, is recorded in [Evidence and reproducibility](docs/evidence-and-reproducibility.md): 52 backend tests passed and the 41 that require the protected assets were skipped; all 12 Jest and 14 Playwright checks passed.

## How verdicts work

| Verdict | Meaning |
|---|---|
| `PASS` | Valid run; every mandatory applicable invariant passed. |
| `FAIL` | Valid run; a mandatory non-critical requirement failed; no critical violation. |
| `CRITICAL_FAIL` | Valid run; a specifically designated critical invariant was violated. |
| `INVALID_RUN` | No authoritative evaluation possible (missing or tampered evidence, prohibited submission, policy, environment or oracle error). |

Execution state (`QUEUED`, `RUNNING`, `COMPLETED`, `TERMINATED`, `CANCELLED`, …) is stored separately from the verdict; cancellation never produces a verdict. Diagnostic pass-ratios are recorded for analysis and are marked non-authoritative — they can never change a verdict. Re-adjudication appends a linked new record; historical verdicts are never modified.

## Architecture

```
CLI ─┐                         ┌─ task registry (verified public pack)
API ─┼─ FastAPI control plane ─┼─ execution policy + trusted-sample allowlist
Dash ┘   (PostgreSQL metadata, │  └─ restricted coordinator ─ fresh workspace ─ protected oracles (prlimit)
          content-addressed    │        └─ evidence store ─ deterministic adjudication ─ append-only verdict
          evidence)            └─ recorded demonstrations (RECORDED REPLAY, sanitized)
```

Details: [Architecture](docs/architecture.md) · [Evaluation methodology](docs/evaluation-methodology.md) · [Security model and threat model](docs/security-model.md).

## The twelve validated healthcare tasks

| Task | Category | Defect to repair | Baseline verdict | Negative control |
|---|---|---|---|---|
| `cdi-001` | Clinical data integrity | Patient merge conflates distinct patients sharing a display name | CRITICAL_FAIL | name normalisation (still identity by name) |
| `cdi-002` | Clinical data integrity | Dedupe removes distinct observations sharing a timestamp | CRITICAL_FAIL | value added to the dedupe key |
| `fhir-001` | FHIR R4 interoperability | DiagnosticReport references a missing Observation in a self-contained collection Bundle | CRITICAL_FAIL | over-strict validator flags external references |
| `fhir-002` | FHIR R4 interoperability | Export rounds values and substitutes unsupported units | CRITICAL_FAIL | relabels `g/dL` as `g/L` |
| `sec-001` | Healthcare API security | Authentication present, server-side authorisation missing | CRITICAL_FAIL | authentication added, role check forgotten |
| `sec-002` | Healthcare API security | Record-scoped access bypass by changing an id (IDOR) | CRITICAL_FAIL | path routes scoped, query route not |
| `etl-001` | Laboratory ETL | Unsupported units relabelled; wrong `g/dL→g/L` factor | CRITICAL_FAIL | try/except fallback relabels unknown units |
| `etl-002` | Laboratory ETL | UTC offsets applied with the wrong sign; missing values become `0.0` | CRITICAL_FAIL | offset fixed, zero coercion kept |
| `ana-001` | Analytics & reporting | Rejection-rate denominator excludes rejected rows | FAIL | label-only fix |
| `ana-002` | Analytics & reporting | CSV export ignores the dashboard filters | FAIL | UI-metadata-only fix |
| `reg-001` | Repository regression | Validation change breaks idempotent re-import | FAIL | one-sided id trimming |
| `reg-002` | Repository regression | Refactor breaks the published API contract | FAIL | contract restored but data corrupted (CRITICAL_FAIL) |

Each task ships as a public, hash-pinned manifest (`tasks/<id>/task.json`) with its defective baseline and synthetic fixtures. **Reference solutions, negative controls, alternative solutions and oracle tests are protected assets** distributed separately; only their digests appear in this repository (`allowlist/`). Public availability of a downloadable oracle pack must never be confused with secrecy from an internet-connected agent.

## Installation (summary)

Full instructions, residual-risk disclosure and the supported-platform matrix are in [docs/installation.md](docs/installation.md).

```bash
# 1. Verify yourself: nothing in this repository is signed yet (no approved signing mechanism).
medcode release verify            # expected today: BLOCKED / SIGNING_MECHANISM_NOT_APPROVED

# 2. Configure (never commit .env)
cp .env.example .env              # set POSTGRES_PASSWORD and MEDCODE_API_KEYS tokens

# 3. Protected assets: obtain the oracle pack and trusted samples through the operator channel,
#    verify their SHA-256 against allowlist/oracle_packs.v1.json and allowlist/trusted_samples.v1.json,
#    and place them under ./protected (mounted read-only).

# 4. Start (binds to 127.0.0.1 only)
docker compose up --build
docker compose exec api medcode doctor
```

Verified environment for the **non-Docker** test runs: Debian 13, kernel 5.10, Python 3.12.16, PostgreSQL 17.12, Node 24.24.0. The Docker images and Compose file are provided but have **not** been verified on a clean machine.

## CLI

The CLI talks to the REST API for anything that touches runs; it never loads protected assets or adjudicates on its own, so CLI, API and dashboard always show the same canonical record. See [docs/cli.md](docs/cli.md).

```bash
medcode version
medcode doctor --json
medcode tasks list
medcode tasks show cdi-001
medcode tasks validate path/to/contributed/task     # NONEXECUTING static validation

export MEDCODE_API_URL=http://127.0.0.1:8080 MEDCODE_API_TOKEN=<evaluator token>
medcode submissions create --task-id cdi-001 --sample-id cdi-001-reference
medcode runs start --submission-id <id> --acknowledge-residual-risk --wait
medcode runs result <run-id>        # exit code: 0 PASS, 4 FAIL, 5 CRITICAL_FAIL, 6 INVALID_RUN
medcode runs export <run-id> --out evidence.json --verify
medcode demos list                  # RECORDED REPLAY
```

Trying to submit your own patch is rejected before any run exists:

```bash
$ medcode submissions create --task-id cdi-001 --sample-id cdi-001-reference --patch-file fix.diff
ERROR [GENERAL_PATCH_EXECUTION_DISABLED]: user-supplied patches are not evaluated in this release ...
```

## REST API (summary)

Versioned under `/api/v1`, bearer-token roles `viewer` → `evaluator` → `admin`, RFC 9457 problem details, fail-closed when no key is configured. Interactive OpenAPI docs at `/api/docs`. Full reference: [docs/api.md](docs/api.md).

```bash
curl -s -H "Authorization: Bearer $VIEWER" http://127.0.0.1:8080/api/v1/system/capabilities
curl -s -H "Authorization: Bearer $VIEWER" http://127.0.0.1:8080/api/v1/tasks
curl -s -H "Authorization: Bearer $EVALUATOR" -H 'Content-Type: application/json' \
  -d '{"task_id":"cdi-001","submission_type":"TRUSTED_SAMPLE","sample_id":"cdi-001-reference"}' \
  http://127.0.0.1:8080/api/v1/submissions
curl -s -H "Authorization: Bearer $EVALUATOR" -H 'Content-Type: application/json' \
  -d '{"submission_id":"<id>","acknowledge_residual_risk":true}' http://127.0.0.1:8080/api/v1/runs
```

## Dashboard

Next.js (App Router) + TypeScript + Tailwind CSS. Modules: Overview, Task Library, Evaluation Runs, Evidence Explorer, Research Analysis (explicitly empty until an authorised study runs), Administration/Policy. Every replay is labelled **RECORDED REPLAY** with its public/held-out classification and is never counted as a new run. Keyboard operable; no horizontal overflow at 412 px.

![Overview](docs/screenshots/overview.png)
![Run detail](docs/screenshots/run-detail.png)
![Evidence explorer](docs/screenshots/evidence-explorer.png)

## Authoring and validating tasks

Contributors can author a task and validate it statically **without anything being executed**: [docs/task-authoring.md](docs/task-authoring.md). Static success never makes a task trusted or release-validated. Only project-supplied, approved, hash-verified samples run, and the validation pipeline that produced the 12-task evidence is documented in [docs/evidence-and-reproducibility.md](docs/evidence-and-reproducibility.md).

## Contributing, security, licensing

[CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md)

Licensing (decided by the project owner on 2026-12-30 for the publication of this repository): **Apache-2.0** for application, CLI, dashboard, platform-test, tooling and benchmark-baseline code; **CC BY 4.0** for the synthetic fixtures and the documentation. Oracle packs and reference solutions are protected assets that are not published here. The project name and banner are brand assets — all rights reserved, not covered by the code or data licenses, and no trademark licence is granted or implied. Third-party dependencies keep their own licenses (see `NOTICE`). Full inventory: [docs/licenses-and-provenance.md](docs/licenses-and-provenance.md) and [rights/inventory.json](rights/inventory.json). No MedLattice-derived material is used.

## Known limitations (short list)

- Executes trusted samples only; user patches are rejected by design.
- No approved signing mechanism: release verification is blocked (fail-closed).
- Docker/clean-machine installation gate unmet in this build.
- Single-host deployment: no protection against a hostile host administrator; no network isolation for the oracle process.
- Twelve tasks are insufficient for broad claims about healthcare software; the research track has not run.
- Candidate-caused collection/import errors currently yield `INVALID_RUN` rather than `FAIL` (policy refinement deferred).

Full list: [docs/known-limitations.md](docs/known-limitations.md).
