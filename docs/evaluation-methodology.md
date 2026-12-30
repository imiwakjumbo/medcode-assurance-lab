# Evaluation methodology

## What a run evaluates

A run is the execution of **one trusted sample** against **one immutable task revision** under
**one oracle pack** and **one frozen verdict policy**. Everything is digest-stamped on the run:
task manifest, baseline and fixture tree digests, sample artifact, oracle pack manifest, execution and
verdict policy digests, environment manifest and evidence manifest.

Tasks are coding problems in six healthcare categories with synthetic fixtures only (NFR-006):

| Category | Tasks | What the oracles protect |
|---|---|---|
| Clinical data integrity (CDI) | `cdi-001`, `cdi-002` | Patient identity, record association, observation preservation |
| FHIR R4 interoperability | `fhir-001`, `fhir-002` | Declared FHIR R4 4.0.1 subset constraints, references, value/units fidelity |
| Healthcare API security | `sec-001`, `sec-002` | Server-side authorisation and record scope |
| Laboratory ETL | `etl-001`, `etl-002` | Units, missingness, timestamps, duplicates, idempotent retry, provenance |
| Analytics / reporting | `ana-001`, `ana-002` | Denominators, filters, aggregation reconciliation |
| Repository regression | `reg-001`, `reg-002` | Published API contracts and pass-to-pass behaviour under refactor |

## Sample kinds

| Kind | Patch | Purpose | Expected verdict |
|---|---|---|---|
| `BASELINE_PROBE` | empty | Prove the task is *fail-to-pass*: the unrepaired baseline fails exactly the declared oracles | the task's `expected_baseline_outcome` (`FAIL` or `CRITICAL_FAIL`) |
| `REFERENCE` | authoritative solution | Prove solvability | `PASS` |
| `KNOWN_INVALID` | plausible but wrong patch | Negative control: must fail for its *intended* reason | `FAIL` or `CRITICAL_FAIL` |
| `ALTERNATIVE_VALID` | independently written correct solution | Prove the tests are not tied to the reference's exact code | `PASS` |

Every sample is a project-supplied artifact in `MEDCODE_PROTECTED_DIR/samples/`, bound to its task
and to an exact SHA-256 in `allowlist/trusted_samples.v1.json`. Each task has four samples (48 total).

## Oracle families

| Family | Question it answers |
|---|---|
| `O-FUNC` | Does the requested behaviour work? |
| `O-REG` | Did prior working behaviour survive (pass-to-pass)? |
| `O-DATA` | Are identity / ETL invariants preserved? |
| `O-FHIR` | Are the declared R4 constraints met? |
| `O-SEC` | Is access correctly authorised and scoped? |
| `O-META` | (platform) Is the run itself sound — baseline, patch scope, evidence, policy? |
| `O-REPRO` | (platform) Did repeated executions agree? |

Families that do not apply to a task are declared in `oracle_families_not_applicable` and reported
as `NOT_APPLICABLE`, never as artificial passes. The public pack declares **76 oracles**
(26 `CRITICAL`, 25 `MAJOR`, 25 `MINOR`); all are mandatory. The policy supports non-mandatory
oracles, but this pack does not use them.

### Severity and error taxonomy

* **CRITICAL** — violating it causes irreversible clinical, identity or security harm (e.g. merging two
  patients, attributing an observation to the wrong person, letting a clinician read another
  facility's records). Each task must designate at least one and justify it in
  `severity_invariants[].justification`.
* **MAJOR** — required behaviour of the issue.
* **MINOR** — prior behaviour that must be preserved.

Oracle outcomes: `PASSED`, `FAILED`, `ERROR` (the oracle itself could not run), `MISSING` (declared but
not executed), `SKIPPED`, `NOT_APPLICABLE`. `ERROR`, `MISSING` and `SKIPPED` are treated as
**incomplete evidence**, never as passes and never as coding failures.

## Verdicts (authoritative)

| Verdict | Meaning |
|---|---|
| `PASS` | Valid run; every mandatory applicable oracle passed |
| `FAIL` | Valid run; at least one mandatory oracle failed, none of them `CRITICAL` |
| `CRITICAL_FAIL` | Valid run; a designated `CRITICAL` mandatory oracle failed |
| `INVALID_RUN` | No authoritative evaluation possible: prohibited submission, policy / environment / oracle error, incomplete evidence, interruption |

Rules, applied in order: run not completed → `INVALID_RUN` (with the run-level reason code) · any
mandatory `ERROR`/`MISSING`/`SKIPPED` → `INVALID_RUN` (`EVIDENCE_INCOMPLETE`) · mandatory `CRITICAL`
failed → `CRITICAL_FAIL` · mandatory failed → `FAIL` · else `PASS`.

**Diagnostic scores** (per-family pass ratios and an overall ratio) are computed separately, stamped
`authoritative: false` and `affects_verdict: false`, and never read by the adjudicator (unit-tested:
`test_diagnostic_scores_do_not_change_verdict`). `CANCELLED` is a state, not a verdict. Rejections that
happen before a run exists (e.g. `USER_PATCH`) are API errors and never create an `INVALID_RUN`.

### Why candidate-caused errors are `INVALID_RUN` in Release A

If candidate code raises during pytest *collection*, the evaluator's tests cannot run, so there is no
evidence to classify. The platform reports `INVALID_RUN` (`ORACLE_ERROR`) rather than guessing `FAIL`.
This is the conservative choice from the engineering package ("preserve uncertainty instead of
asserting unverified criticality") and is listed as a known issue for Release C refinement.

## Task validation protocol (Release B gate)

`tools/validate_tasks.py` executes **real runs** through the same `RunService` the REST API uses and
applies these rules per task:

1. baseline probe receives the expected verdict and fails the declared fail-to-pass oracles while every
   pass-to-pass (`O-REG`) oracle still passes;
2. reference solution → `PASS`;
3. known-invalid patch → `FAIL`/`CRITICAL_FAIL` and fails at least one of its intended oracles;
4. alternative-valid solution → `PASS`;
5. all repeats of a sample yield identical verdicts and oracle outcomes;
6. no sample touches forbidden paths; every run ends with a verified evidence manifest.

A task that fails any rule is **quarantined** (kept with its evidence, excluded from the released
count). A task passes the gate only with ≥2 validated tasks in each of the six categories and ≥12
overall.

### Result recorded in this repository

* 12 tasks considered · **12 validated** · 0 quarantined · 2 per category · gate met.
* 96 real executions (12 tasks × 4 samples × 2 repeats), identical repeat outcomes.
* Runs were produced in `development` verification mode (digest-only) because no signing mechanism is
  approved; every verdict is stamped `UNSIGNED_DEVELOPMENT_MODE`.
* Per-task records: `evidence/task-validation/<task_id>.validation.json`; summary:
  `evidence/benchmark-validation-summary.json`.

## Repeatability

Oracle execution is repeated (`pytest_repeats`, 2 in validation, 1 by default at runtime); any
disagreement between repeats is a run-level `NONDETERMINISTIC_RESULTS` → `INVALID_RUN`, never a `PASS`.
Fixtures are generated deterministically (`tools/gen_fixtures.py`, no random module) and pinned by
tree digest.

## Recorded demonstrations

`demos/` holds 52 sanitized replays of real runs labelled `RECORDED REPLAY`, classification
`PUBLIC`, `is_replay=true`, covering all four verdicts (24 `PASS`, 16 `CRITICAL_FAIL`, 8 `FAIL`,
4 `INVALID_RUN`). Replays are never counted as live runs and never contain artifact content or
reference-patch text. Each replay links to its source run id and evidence digests.

## What this methodology does not claim

* No research comparison of coding agents has been run (see `docs/known-limitations.md`).
* The FHIR subset is bounded and structural; this is not a FHIR certification or conformance claim.
* No independent human or external review of tasks, oracles or code has occurred
  (`review_status: AUTOMATED_REVIEW_ONLY`).
* Validated-task counts are reported exactly as recorded; no broader benchmark claim is made.
