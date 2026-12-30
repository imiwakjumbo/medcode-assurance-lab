# Requirements traceability

Requirement ids are those of the engineering package (`03_Requirements`, `06_Security`,
`09_Assurance`). Status meanings:

* **MET** — implemented and exercised by an automated test that passes in this repository.
* **MET (config)** — implemented through configuration or documentation that cannot be executed in this build (inspected only).
* **PARTIAL** — mechanism exists, but part of the requirement is unverified or undecided.
* **NOT MET / LOCKED** — gate unmet or deliberately not enabled.

Test names refer to `tests/` (backend), `dashboard/e2e/` (Playwright) and `dashboard/src/lib/*.test.ts`
(Jest); execution records are in `evidence/evidence-index.csv`.

## Functional requirements

| ID | Requirement | Component | Evidence | Status |
|---|---|---|---|---|
| FR-001 | Docker install on verified Linux | `Dockerfile.*`, `docker-compose.yml`, `docs/installation.md` | — (Docker unavailable) | **PARTIAL** (A01) |
| FR-002 | Preflight | `medcode doctor`, `GET /health/ready` | `test_health_endpoints` | MET |
| FR-003 | CLI: list/show, static validate, run samples, status, export | `medcode/cli` | `test_cli_reads_the_same_canonical_record_as_the_api` | MET |
| FR-004 | Versioned REST API, equivalent actions | `medcode/api` | `tests/integration/test_api.py` | MET |
| FR-005 | Dashboard: tasks, runs, verdicts, evidence | `dashboard/` | `e2e/dashboard.spec.ts` (14 checks) | MET |
| FR-006 | Same canonical run and verdict on every surface | `RunService`, API, CLI, dashboard | `test_cli_reads_the_same_canonical_record_as_the_api`, e2e "one canonical verdict record" | MET |
| FR-007 | Server-side authorisation for admin/evaluator | `medcode/api/auth.py` | `test_authentication_and_authorisation_matrix`, `test_sv018_*` | MET |
| FR-008 | Persistence, backup, recovery, upgrade | migrations, `docs/installation.md` | `test_database_append_only_triggers`, `test_recovery_*`; restore not rehearsed | MET (procedure documented) |
| FR-009 | Versioned machine-validated public task format | `TaskManifest` schema 1.0 | `test_static_validation_*`, `test_task_manifest_must_be_fail_to_pass_and_have_no_hooks` | MET |
| FR-010 | Static validation **without** running contributed code | `registry/static_validate.py` | `test_static_validation_never_executes_contributed_code`, `test_task_validate_endpoint_never_executes` | MET |
| FR-011 | Immutable baseline, version, fixture digests, policy | `registry/taskpack.py`, `storage` | `test_registry_detects_baseline_tampering`, `test_task_revisions_are_immutable_on_resync`, `test_policy_file_tampering_is_detected` | MET |
| FR-012 | Evaluator-controlled tests, editable paths, limits | oracle pack, `Workspace`, `OracleRunner` | `test_workspace_rejects_patch_that_touches_protected_or_unknown_paths`, limit tests | MET |
| FR-013 | Reference / known-invalid / alternative per task | protected samples | `evidence/task-validation/*.json` (12 tasks) | MET |
| FR-014 | Accepted / rejected / quarantined / superseded states | `TaskLifecycleState`, `tools/validate_tasks.py` | quarantine logic; no task has needed quarantine | MET |
| FR-015 | Task lineage; no silent modification of history | append-only triggers, immutable revisions | `test_database_append_only_triggers` | MET |
| FR-016 | Execution policy restricts submission types | `policy/execution_policy.py` | `test_user_patch_is_always_rejected_and_general_execution_is_unreachable` | MET |
| FR-017 | Reject changes to protected tests, policies, prohibited files | coordinator, `Workspace`, policy loaders | SV015/SV019 tests, `test_workspace_rejects_*` | MET |
| FR-018 | Fresh controlled workspace | `executor/workspace.py` | `test_sv012_*` | MET |
| FR-019 | Capture commands, exit codes, errors, timeouts, observations | coordinator, evidence store | every run record; `test_oracle_timeout_terminates_as_invalid_run` | MET |
| FR-020 | Distinguish invalid submission / infrastructure from coding failure | `domain/verdict.py` | `test_adjudicate_matrix` | MET |
| FR-021 | Deterministic, versioned, categorical verdict | `domain/verdict.py`, policy v1 | `test_adjudication_is_deterministic_and_policy_stamped` | MET |
| FR-022 | Diagnostic scores never alter the verdict | `diagnostic_scores` | `test_diagnostic_scores_do_not_change_verdict` | MET |
| FR-023 | Independent critical invariant gates | `severity_invariants`, adjudication | `test_incomplete_evidence_never_passes_even_if_critical_fails`, `test_non_mandatory_critical_failure_is_not_a_critical_fail` | MET |
| FR-024 | Deny arbitrary execution before the full security gate | API, `RunService`, CLI | `test_sv014_*`, `test_user_patch_submission_is_rejected_before_any_run_exists` | MET |
| FR-025 | General untrusted patches only after approval **and** isolation tests | — | — | **LOCKED** (Release C) |
| FR-026 | Patient identity and record association tests | `cdi-001`, `cdi-002` | validation records | MET |
| FR-027 | Declared FHIR R4 resource / reference constraints | `fhir-001`, `fhir-002` | validation records | MET |
| FR-028 | API authorisation and record-scope tests | `sec-001`, `sec-002` | validation records | MET |
| FR-029 | ETL correctness: units, missingness, timestamps, duplicates, provenance | `etl-001`, `etl-002` | validation records | MET |
| FR-030 | Analytics denominator, filter, aggregation reconciliation | `ana-001`, `ana-002` | validation records | MET |
| FR-031 | Protected pass-to-pass regression tests | 25 `O-REG` oracles | validation records (baseline probe keeps `O-REG` green) | MET |
| FR-032 | ≥ 12 validated tasks, ≥ 2 per category | `tools/validate_tasks.py` | `evidence/benchmark-validation-summary.json` (12 / 12) | MET |
| FR-033 | Held-out tests/sources/answers outside public repo and workspace | `TaskVisibility`, `MEDCODE_HELDOUT_ENABLED` | — (no held-out pack authored) | PARTIAL |
| FR-034 | Immutable evidence and manifests with provenance | `evidence/store.py` | `test_evidence_store_is_content_addressed_and_tamper_evident`, `test_sv017_*` | MET |
| FR-035 | Machine-readable research results | `research_*` tables, `GET /research` | — (study not run; endpoint reports empty) | **NOT MET** |
| FR-036 | Real four-verdict demonstrations | `demos/` (52 replays) | `test_demonstrations_are_labelled_replays_and_never_count_as_new_runs` | MET |
| FR-037 | Replays labelled, provenance-linked, sanitized | `services/demo_service.py` | same test + audit rule 4 | MET |
| FR-038 | Hosted demo without arbitrary patch upload/execution | dashboard (read-only, `GET` only) | e2e suite; no upload feature exists | MET (self-hosted) |
| FR-039 | Public README, docs, security, contributor and release guidance | `README.md`, `docs/`, community docs | — | MET (source repository public since 2026-12-30; operator decision) |
| FR-040 | Rights inventory for all code/data/tests/brand/external material | `rights/inventory.json` (18 records, inventory 1.1.0) | `/api/v1/rights` asserted in `tests/integration/test_api.py`; audit tool | MET for project-owned material (operator decision 2026-12-30); not legal clearance of third-party rights |
| FR-041 | Task authoring tutorial + non-executing validation | `docs/task-authoring.md` | `test_static_validation_*` | MET |
| FR-042 | Versioned releases, compatibility, artifact verification | version stamps, `medcode evidence verify` | `test_export_bundle_verification_detects_tampering_and_sanitizes` | PARTIAL (no release published; no signing) |

## Non-functional requirements

| ID | Requirement | Evidence | Status |
|---|---|---|---|
| NFR-001 | Clean supported Linux install reproduced independently | — | **NOT MET** |
| NFR-002 | API / CLI / UI consistent outcome and evidence | CLI-vs-API test, Playwright | MET |
| NFR-003 | Safe default restricted execution; never auto-enable | `Capabilities` literal `False`, policy tests | MET |
| NFR-004 | Residual-risk disclosure before execution | `test_risk_acknowledgement_is_required`, `test_capabilities_declare_restricted_mode_and_risk_notice`, e2e | MET |
| NFR-005 | No unrestricted Docker socket / host privilege | Compose file (inspection) | MET (config) |
| NFR-006 | Synthetic data only | `fixtures.synthetic: Literal[True]`, generator | MET |
| NFR-007 | Immutable, verifiable evidence identifiers | content-addressed store tests | MET |
| NFR-008 | Same evidence + policy ⇒ same verdict | `test_same_inputs_same_verdict_and_export_verifies` | MET |
| NFR-009 | Deterministic samples repeat; discrepancies quarantine | O-REPRO, validation rule 5 | MET |
| NFR-010 | Crash, cancel, duplicate and restart recovery | recovery / cancel / idempotency tests | MET |
| NFR-011 | Sanitised, correlated logs and error classification | request ids, reason codes, `test_problem_details_shape` | MET |
| NFR-012 | Tested resource limits; fail closed if absent | CPU, wall-clock, memory, process-count and file-size tests; `test_runner_fails_closed_when_prlimit_is_unavailable` | MET |
| NFR-013 | Precisely bounded FHIR R4 4.0.1 claims | subset declared in `docs/architecture.md`, `fhir-*` tasks | MET |
| NFR-014 | Keyboard-accessible, operable core dashboard | e2e "navigation is keyboard operable" (desktop + mobile) | MET |
| NFR-015 | Tool, API, task, pack and policy versions recorded separately | environment manifest, `/health/ready`, `evidence/environment.json` | MET |
| NFR-016 | Rights and license disposition before publication | inventory complete; decisions pending; nothing published | PARTIAL |
| NFR-017 | Single-developer realistic maintainability | modular layout, typed contracts, tooling (design judgement) | MET (judgement) |
| NFR-018 | Vulnerability disclosure documentation | `SECURITY.md` | MET |
| NFR-019 | Evidence-based research and uncertainty disclosure | — (research not started) | **NOT MET** |
| NFR-020 | Contributor can author and statically validate without help | `docs/task-authoring.md`, CLI/API validation | MET |

## Acceptance matrix

| ID | Status | Note |
|---|---|---|
| A01 clean-machine Docker install | **NOT MET** | Docker unavailable |
| A02 CLI / API / dashboard same run, status, verdict, evidence | MET | automated |
| A03 only reviewed trusted samples execute; altered copies rejected | MET | SV015 |
| A04 missing / mismatched manifest, hash, signature fails closed | MET | SV019; signature leg closed |
| A05 user patch, executable custom task, public code execution blocked | MET | SV014, static-validation guard tests |
| A06 static validation has no code-execution effects | MET | guard tests |
| A07 genuine recorded four verdicts with raw logs and sanitized replays | MET | 52 replays; timeout scenario covered by test only |
| A08 residual risks in installer docs and pre-execution notice | MET | |
| A09 no protected oracle / reference / held-out / secret / key in source or replays | MET | `tools/audit_repo.py` |
| A10 rights inventory, approved licenses, public docs, vulnerability process | MET (operator decision 2026-12-30) | licenses decided for project-owned material; brand and protected assets excluded; third-party notices in `NOTICE` |
| A11 version / tag / artifact checks and release compatibility tested | PARTIAL | no release or tag published |
| A12 explicit public release authorisation | **GRANTED (source repository)** | operator decision 2026-12-30; signed release, Docker verification and general execution remain unauthorised |
| B01 ≥ 12 validated tasks, ≥ 2 per category | MET | 12 / 12 |
| B02 pinned baseline and synthetic fixture provenance | MET | |
| B03 reference passes, invalid rejected for intended reason, alternative passes | MET | |
| B04 critical invariants and error taxonomy justified | MET | `severity_invariants[].justification` |
| B05 repeated runs stable; ambiguity, nondeterminism, failed rights quarantined | MET (mechanism) | rights decided at inventory level; per-task rights fields frozen with the hash-pinned manifests |
| B06 public vs held-out classification, separate packs | PARTIAL | classification present; no held-out pack |
| B07 real count reported; no unsupported benchmark claim | MET | |
| C01 isolation technology approved | **NOT MET** | |
| C02 all applicable SV-001…020 pass with evidence | PARTIAL | 15 tested, 3 applied/unverified or partial, SV-006 open, signatures absent |
| C03 residual risks accepted; no missing privileged boundaries | NOT MET | not sought |
| C04 operator authorises arbitrary patch feature | NOT MET | not granted |
| C05 absence of independent external review disclosed | MET | README, SECURITY, this repository |

## Trusted-sample requirements TS-01 … TS-09

| ID | Requirement | Evidence |
|---|---|---|
| TS-01 | exact approved project-supplied sample | allowlist binds `sample_id` ↔ task/version/kind |
| TS-02 | full artifact (and dependency) digests | `artifact_sha256`; oracle pack manifest digest; tasks declare no dependencies |
| TS-03 | reviewer record | `approved_by`, `review_record` (automated review — disclosed) |
| TS-04 | no arbitrary install / build hooks | `setup_hooks` must be empty (model + test) |
| TS-05 | approved resource profile | `ExecutionLimits`, recorded in the environment manifest |
| TS-06 | authorised execution-policy mapping | `allowed_execution_policy: TRUSTED_SAMPLES_ONLY` |
| TS-07 | startup preflight | `medcode doctor`, O-META-04…07 on every run |
| TS-08 | evidence collection | content-addressed store, verified before the verdict |
| TS-09 | any byte change invalidates approval | `test_sv015_any_byte_change_invalidates_approval` |

## Traceability seeds (package)

O01 (platform) → FR-001…008, FR-036…042 · O02 (execution and verdicts) → FR-012…025 ·
O03 (benchmark) → FR-026…032 · O04 (assurance and research) → FR-011, FR-021…023, FR-033…035 ·
O05 (format, docs, rights) → FR-009…015, FR-039…042.
