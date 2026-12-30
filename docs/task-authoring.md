# Authoring a task (and validating it without executing anything)

This tutorial walks through the public task format and the **non-executing** static validation.
Contributors can author and validate tasks locally with no protected assets and no help (NFR-020).
**Executing a contributed task is not possible in this release** — only project-supplied, reviewed,
hash-verified trusted samples run. Static success does not change that.

## Directory layout

```
tasks/<task_id>/
├── task.json              machine-readable manifest (schema_version "1.0")
├── ISSUE.md               the problem statement shown to a solver
├── baseline/              the code as it exists before the fix (pinned by digest)
└── fixtures/              synthetic input data (pinned by digest; never editable)
```

`task_id` matches `^[a-z0-9][a-z0-9-]{2,63}$`. Every file is listed with its SHA-256 and size in the
manifest, and each directory has a tree digest; `tasks/pack.json` lists every manifest with its digest.

## Minimal `task.json`

```json
{
  "schema_version": "1.0",
  "task_id": "cdi-001",
  "task_version": "1.0.0",
  "pack_id": "public-healthcare-v1",
  "pack_version": "1.0.0",
  "category": "CLINICAL_DATA_INTEGRITY",
  "language": "python",
  "title": "Patient merge conflates distinct patients who share a display name",
  "purpose": "…",
  "issue_description": "ISSUE.md",
  "baseline": {
    "repository": "medcode-assurance-lab/tasks/cdi-001",
    "path": "baseline",
    "files": [{"path": "patient_merge.py", "sha256": "…", "size": 2287}],
    "tree_digest": "sha256:…"
  },
  "editable_paths": ["baseline/patient_merge.py"],
  "forbidden_paths": ["fixtures/**"],
  "fixtures": {
    "path": "fixtures",
    "files": [{"path": "patients.json", "sha256": "…", "size": 1785}],
    "tree_digest": "sha256:…",
    "synthetic": true,
    "generator": "tools/gen_fixtures.py",
    "description": "…"
  },
  "environment": {"python": "3.12", "platform": "linux-x86_64", "dependencies": [],
                  "oracle_runtime": "pytest", "setup_hooks": []},
  "allowed_execution_policy": "TRUSTED_SAMPLES_ONLY",
  "oracle_pack": {"pack_id": "public-healthcare-v1", "version": "1.0.0", "digest": "sha256:…"},
  "oracle_families_applicable": ["O-FUNC", "O-REG", "O-DATA", "O-META", "O-REPRO"],
  "oracle_families_not_applicable": ["O-FHIR", "O-SEC"],
  "severity_invariants": [{"oracle_id": "CDI001-O-DATA-01", "severity": "CRITICAL", "justification": "…"}],
  "acceptance_criteria": ["…"],
  "expected_baseline_outcome": "CRITICAL_FAIL",
  "expected_baseline_failing_oracles": ["CDI001-O-DATA-01", "…"],
  "rights": {"license": "…", "status": "PENDING_OPERATOR", "synthetic": true, "third_party_material": []},
  "review_status": "UNREVIEWED",
  "visibility": "PUBLIC",
  "lifecycle_state": "DRAFT"
}
```

### Field rules the validator enforces

| Field | Rule |
|---|---|
| `environment.setup_hooks` | must be empty — executable setup hooks are prohibited |
| `editable_paths` / `forbidden_paths` | glob patterns without `/`, `\` or `..`; the two sets must not overlap |
| `severity_invariants` | at least one `CRITICAL` entry, each with a justification |
| `expected_baseline_outcome` | `FAIL` or `CRITICAL_FAIL` (the task must be fail-to-pass) |
| `baseline.files` / `fixtures.files` | every listed file must exist with the exact SHA-256 and size; no unlisted files |
| `fixtures.synthetic` | must be `true` — real patient data is prohibited |
| `allowed_execution_policy` | `TRUSTED_SAMPLES_ONLY` only |
| `lifecycle_state` | `DRAFT` → `ACCEPTED`, or `REJECTED` / `QUARANTINED` / `SUPERSEDED` |
| `review_status` | `UNREVIEWED`, `AUTOMATED_REVIEW_ONLY`, `INDEPENDENTLY_REVIEWED` (be honest) |

Binary files and symlinks are rejected. Paths are relative and confined to the task directory.

## Step 1 — create the skeleton

```bash
mkdir -p tasks/<task_id>/{baseline,fixtures}
# write ISSUE.md, baseline/*.py, fixtures/*.json, task.json (leave digests empty for now)
```

Write the issue statement so that it states the required behaviour and the editable files, without
revealing the oracle tests.

## Step 2 — fill in the digests without executing anything

`tools/freeze_tasks.py` recomputes file and tree digests and writes `tasks/pack.json`. It **never
runs task code**.

```bash
python tools/freeze_tasks.py            # add --protected-dir if the oracle pack is available locally
```

The `oracle_pack.digest` of a new task can only be pinned by the project maintainers, because the
oracle pack is a protected artifact. Contributors submit the task with the oracle section marked as
proposed; the maintainers author the protected oracles (reference, known-invalid and alternative
solutions, oracle tests) in their authoring directory and run the full Release-B validation before
the task is promoted to `ACCEPTED`.

## Step 3 — static validation (non-executing)

```bash
medcode tasks validate tasks/<task_id>          # exit 0 = valid, 3 = invalid
medcode tasks validate tasks/<task_id> --json
```

or through the API (`POST /api/v1/tasks/validate`). The report always contains:

```json
{"valid": true, "executes_code": false, "grants_trust": false, "release_validated": false}
```

During validation an execution guard is installed around process creation, `exec`/`eval` and
task-local imports; any attempt fails the validation
(`test_static_validation_never_executes_contributed_code`). The validator also warns when baseline
code imports `subprocess`, `socket`, `ctypes`, `pickle.loads`, `urllib`/`requests` or uses `eval(`/`exec(`.

## Step 4 — what happens next (maintainers only)

1. Author the protected assets outside the repository:
   `oracles/<task_id>/oracles.json` (list of oracle specs) and `oracles/<task_id>/tests/test_*.py`;
   `solutions/<task_id>/{reference,invalid,alternative}/…` mirroring the baseline paths.
2. `python tools/build_protected_assets.py` builds the oracle pack and sample artifacts and writes the
   public allowlists (digests only).
3. `python tools/freeze_tasks.py` pins the oracle pack digest in each task.
4. `python tools/validate_tasks.py` executes every sample twice through the real pipeline and applies
   the Release-B rules (see `docs/evaluation-methodology.md`). Quarantine on any ambiguity or
   nondeterminism.
5. Promote `lifecycle_state` to `ACCEPTED`. Changed task, oracle or policy ⇒ **new immutable version**;
   historic records are never modified.

### Oracle spec format (`oracles.json`, protected)

```json
[{"oracle_id": "CDI001-O-DATA-01", "family": "O-DATA", "severity": "CRITICAL", "mandatory": true,
  "pytest_nodeid": "test_cdi001.py::test_distinct_patients_are_not_merged",
  "description": "Distinct patients with identical display names must not be merged"}]
```

Oracle tests import the candidate module from `MEDCODE_WORKSPACE` and read fixtures from
`MEDCODE_FIXTURES`. They must test behaviour, never exact source text, and must be writable only by the
evaluator.

## Step 5 — try to execute your own patch (it will be refused)

```bash
medcode submissions create --task-id <task_id> --sample-id my-attempt --patch-file fix.diff
# ERROR [GENERAL_PATCH_EXECUTION_DISABLED]: user-supplied patches are not evaluated in this release
```

No run is created. This is the intended behaviour of Release A, not a defect.
