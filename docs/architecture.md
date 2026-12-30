# Architecture and system design

## Logical architecture

```
 CLI ────────┐
 REST API ───┼──► FastAPI control plane ──► task registry (verified public pack, immutable revisions)
 Dashboard ──┘        │                    ► execution policy + trusted-sample allowlist (digest-bound)
                      │                    ► run manager (background worker, cancellation, recovery)
                      │
                      └──► restricted execution coordinator (trusted samples only)
                               │  fresh workspace: pinned baseline + verified patch
                               │  private copy of oracle tests (never in the workspace)
                               │  prlimit: CPU / address space / processes / file size / wall clock
                               ▼
                           protected pytest oracles ──► evaluator record + JUnit cross-check
                               │
                               ▼
                           evidence store (content-addressed, sha256 paths, verified on write)
                               │
                               ▼
                           deterministic adjudication (policy v1) ──► append-only verdict
                               │
                               ▼
                           PostgreSQL metadata + sanitized RECORDED REPLAY demonstrations
```

Trust boundaries (A→B→C→D→E in the engineering package): public/operator clients → control plane →
guarded coordinator → independent oracle/adjudication → evidence and metadata storage. Every
boundary requires authorisation; the public API never has Docker-socket or host privileges.
Separate logical services are **not** independently secured hosts — see the security model.

## Repository layout

| Path | Role |
|---|---|
| `medcode/domain/` | Pure domain: enums, Pydantic contracts, verdict policy, lifecycle. No I/O. |
| `medcode/digests.py`, `medcode/diffpatch.py` | SHA-256 tree digests; strict unified-diff applier. |
| `medcode/registry/` | Public task pack loading with digest verification; NONEXECUTING static validation. |
| `medcode/policy/` | Execution policy v1, trusted-sample/oracle-pack allowlists, frozen policy documents (tamper-detected). |
| `medcode/oracles/` | Oracle pack verification (fail closed) and the runner (prlimit, recording plugin, JUnit cross-check). |
| `medcode/executor/` | Fresh workspaces; the coordinator (O-META checks, evidence, adjudication). |
| `medcode/evidence/` | Content-addressed store, export bundles, bundle verification. |
| `medcode/storage/` | PostgreSQL pool, migrations, repository (all SQL). |
| `medcode/services/` | RunService (single path to a verdict), demonstration service. |
| `medcode/api/` | FastAPI app factory, auth, `/api/v1` routes. |
| `medcode/cli/` | `medcode` command-line interface. |
| `tasks/` | Public benchmark pack: `pack.json` + per-task `task.json`, `ISSUE.md`, `baseline/`, `fixtures/`. |
| `allowlist/` | Public allowlists: sample ids + artifact SHA-256, oracle pack id + manifest SHA-256. |
| `policy/` | Frozen JSON copies of the verdict and execution policies. |
| `demos/` | Sanitized RECORDED REPLAY bundles (digests only). |
| `evidence/` | Validation records, summary, evidence index, test logs, environment. |
| `migrations/` | Versioned SQL schema with append-only triggers. |
| `dashboard/` | Next.js application. |
| `tools/` | Build, freeze, validation, evidence-index and audit tools (no protected content). |

Protected assets (oracle tests, reference/invalid/alternative solutions, sample artifacts) live in
`MEDCODE_PROTECTED_DIR`, outside the repository and outside every candidate workspace.

## Core entities (PostgreSQL)

`benchmark_packs`, `benchmark_tasks` (immutable revisions; `manifest_sha256`), `oracle_packs`,
`trusted_sample_approvals`, `submissions`, `evaluation_runs` (state, policy, oracle pack,
environment manifest, `is_replay`), `run_events` (ordered state trail), `run_observations` (one per
oracle), `verdicts` (append-only, `seq`, `supersedes_verdict_id`), `artifacts` + `run_artifacts`,
`audit_events` (append-only), `rights_records`, `project_configuration`,
`research_experiments`/`research_trials` (empty until a study is authorised), `schema_migrations`.

Triggers `medcode_block_mutation()` reject `UPDATE`/`DELETE` on verdicts, run events, observations,
audit events, task revisions, artifacts and allowlist mirrors.

## Run lifecycle

```
RECEIVED → VALIDATING → QUEUED → PREPARING → RUNNING → COLLECTING → ADJUDICATING → COMPLETED
                                   │            │            │                 └────────► TERMINATED (INVALID_RUN)
                                   └────────────┴────────────┴──────────────────────────► CANCELLED (no verdict)
```

1. **Before a run exists** the API rejects: `USER_PATCH` submissions
   (`GENERAL_PATCH_EXECUTION_DISABLED`), unknown task revisions, samples that are not allowlisted or
   whose bytes differ from the approved digest, missing residual-risk acknowledgement, unsupported host
   profiles. These are API errors (HTTP 4xx/503); no run is created.
2. **VALIDATING** (O-META 04–07): host profile, configuration, oracle pack provenance (allowlist,
   manifest digest, every file digest, signature policy), trusted-sample re-verification.
3. **PREPARING** (O-META 01–03, 08): fresh workspace; baseline and fixture tree digests must match
   the manifest; the verified patch must apply cleanly and touch only editable paths; the workspace
   must contain nothing but baseline + patch.
4. **RUNNING**: protected pytest oracles run from a private directory with the workspace on
   `sys.path`; the recording plugin writes exact node ids/outcomes; JUnit XML is an independent
   cross-check (count mismatch → `ORACLE_ERROR`). Repeats are executed; disagreement →
   `NONDETERMINISTIC_RESULTS`.
5. **Post-execution integrity** (O-META 09): the workspace must be byte-identical to its
   pre-execution state; files added or rewritten during execution → `POLICY_ERROR`.
6. **COLLECTING**: artifacts (patch, baseline listing, workspace tree, environment, stdout/stderr,
   JUnit, records, observations) are written to the content-addressed store and verified; failure →
   `EVIDENCE_FINALIZATION_FAILED`. No verdict is written before the evidence manifest exists.
7. **ADJUDICATING**: pure function over (O-META + oracle results, policy) → verdict; diagnostics
   computed separately.

## Verdict policy v1

| Rule | Condition | Verdict |
|---|---|---|
| R1 | run did not complete normally | `INVALID_RUN` with the run-level reason code |
| R2 | any mandatory applicable oracle is `ERROR`, `MISSING` or `SKIPPED` | `INVALID_RUN` (`EVIDENCE_INCOMPLETE`) |
| R3 | any mandatory `CRITICAL` oracle `FAILED` | `CRITICAL_FAIL` |
| R4 | any mandatory oracle `FAILED` | `FAIL` |
| R5 | all mandatory applicable oracles `PASSED` | `PASS` |

Non-mandatory oracles and diagnostic scores never affect the verdict; non-applicable families are
marked `NOT_APPLICABLE` rather than passed artificially. The policy document is frozen in
`policy/verdict_policy.v1.json`; a file that differs from the executable policy refuses to load.

## Consistency across surfaces

The CLI (for run-related commands) and the dashboard both read the REST API; the API reads the same
database rows the RunService wrote. Neither the CLI nor the dashboard can adjudicate. The Playwright
and API tests assert that identical run ids, states and verdicts appear in all three.

## Oracle families

`O-FUNC` requested behaviour · `O-REG` prior working behaviour (pass-to-pass) · `O-DATA` identity /
ETL invariants · `O-FHIR` declared FHIR R4 4.0.1 subset constraints · `O-SEC` role and record
authorisation · `O-META` patch/task integrity (platform) · `O-REPRO` repeatability (platform).

## FHIR R4 4.0.1 subset (bounded, not a certification claim)

Patient (`identifier`, `name[]`, `gender`, `birthDate`), Observation (`status`, `subject`, `code`,
`valueQuantity {value, unit, system, code}`, `effectiveDateTime`, `identifier`), DiagnosticReport
(`status`, `subject`, `code`, `issued`, `result[]`), Bundle (`type`, `entry[].fullUrl`,
`entry[].resource`). Validation is structural and task-specific; the `fhir-001` contract mandates local
reference resolution **only** for self-contained `collection` bundles. Codes use a fictional system.

## Recovery and observability

Run ids, ordered events with timestamps, policy and oracle pack digests, environment manifests,
resource-limit events, artifact hashes and error classifications are stored per run. Startup recovery
terminates runs left in non-terminal states with `INVALID_RUN` (`WORKER_RESTARTED`). Logs carry
request ids; tokens are never logged.
