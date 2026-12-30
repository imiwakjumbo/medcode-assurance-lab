# Contributing to MedCode Assurance Lab

Thank you for considering a contribution. This project evaluates healthcare software, so the
contribution rules are stricter than usual and several things that are normal elsewhere are
**prohibited here**.

## What you can contribute

* **New benchmark tasks** (public baseline, synthetic fixtures, issue statement) and improvements to
  existing task *baselines* through a new, versioned task revision.
* **Platform code** (FastAPI control plane, CLI, Next.js dashboard) with tests.
* **Documentation** corrections and clarity improvements.
* **Platform tests**, including security checks mapped to the SV-001..SV-020 list in
  `docs/security-model.md`.

## What you must never put in a pull request

* Oracle test code, reference solutions, negative-control patches or alternative solutions. These are
  *protected assets*; they are reviewed and distributed by the operator outside this repository.
  A task contribution includes the **issue statement and the defective baseline only**.
* Any real patient data, real identifiers, or content copied from LOINC, SNOMED CT, HL7 FHIR
  specification artifacts or any other licensed terminology. Use the fictional code system
  `http://example.org/fhir/synthetic-lab-codes` and plain UCUM-style unit strings.
* Credentials, tokens, signing keys, private configuration (`.env`), or build output.
* Anything that enables execution of arbitrary user-supplied patches. General patch execution is
  gated on an approved isolation technology, passing security tests and explicit operator approval.

The pre-commit audit (`python tools/audit_repo.py`) blocks credentials, protected content and replay
leakage; maintainers run it on every staged set before committing.

## Authoring a task (non-executing)

1. Read `docs/task-authoring.md` and copy the structure of `tasks/cdi-001/`.
2. Write `task.json` (schema in `medcode/domain/models.py::TaskManifest`), `ISSUE.md`, the defective
   `baseline/`, and a deterministic fixture generator in `tools/fixtures/<task_id>.py`.
3. Run `python tools/gen_fixtures.py <task_id>` then `medcode tasks validate tasks/<task_id>`.
   Static validation **never executes your code** and success does **not** make the task trusted or
   release-validated.
4. Open a pull request. The maintainers' validation pipeline (reference, negative control,
   alternative-valid solution, repeated runs) decides whether the task becomes `ACCEPTED`.

## Development setup

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest tests                      # integration tests skip automatically without a PostgreSQL server
cd dashboard && npm ci && npm run typecheck && npm test && npm run build
```

Integration tests need a PostgreSQL server: set `MEDCODE_TEST_PG_ADMIN_URL` (for example
`postgresql://postgres:postgres@127.0.0.1:5432/postgres`); each session creates and drops its own database.
Tests that need protected assets are skipped when `MEDCODE_PROTECTED_DIR` is not set.

## Pull-request checklist

- [ ] Tests added or updated; `pytest tests`, `npm test`, `npm run typecheck` pass.
- [ ] No protected assets, secrets, real data or licensed terminology (see above).
- [ ] Task revisions are new versions; existing revision digests are never edited in place.
- [ ] Documentation updated where behaviour or policy changed.
- [ ] Claims in documentation match executed evidence; unverified claims are labelled as such.

## Code of conduct and security reporting

See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md). Please do not open public
issues for security vulnerabilities.
