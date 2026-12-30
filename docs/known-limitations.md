# Known limitations and unmet gates

This page lists, without softening, everything that is **not** done, not verified, or not claimed.
It is the companion to `docs/security-model.md` (threats) and `docs/requirements-traceability.md`
(requirements).

## Unmet acceptance gates

| Gate | Status | Why |
|---|---|---|
| **A01** Docker clean-machine install on the exact documented versions | **NOT MET** | Docker was not available in the build environment, nor in the publication-session environment that re-verified the repository on 2026-12-30. Images, Compose file and install guide exist but have never been built or run. The direct-Linux route is how all evidence was produced. |
| **A12** Explicit public release authorisation | **GRANTED for the source repository** (operator decision, 2026-12-30) | The operator directed that the existing source repository be made public and resolved the earlier private/public instruction conflict in favour of public. The authorisation covers the reviewed, rights-cleared source repository only. No signed release artifact, Docker image or general patch execution is authorised or published by it. |
| Release signing | **BLOCKED by design** | No signing mechanism approved; `medcode release verify` returns `BLOCKED`; all recorded runs are `UNSIGNED_DEVELOPMENT_MODE`. |
| Release C (arbitrary patches) | **NOT STARTED** | Isolation technology not approved; network isolation absent; no operator authorisation. `USER_PATCH` is refused before a run exists. |

## Not verified

* **Docker / Compose / GitHub Actions** — never executed. The CI workflow is committed but Actions are disabled on the repository pending operator approval; publication did not enable them.
* **One host profile only** — Debian 13, kernel 5.10, x86_64, Python 3.12.16, PostgreSQL 17.12, Node 24.24.0. Unsupported profiles fail closed, but that path is unit-tested by simulation, not on real other hosts.
* **Backup / restore** — the procedure is documented; a restore has not been rehearsed.
* **No independent reproduction** — every result was produced by the implementer on one machine; no second party has repeated it.

## Not performed

* **Independent external security review** — none. The security model is a self-assessment.
* **Independent human review of tasks and oracles** — every task carries `review_status: AUTOMATED_REVIEW_ONLY`.
* **Research track** — no coding-agent comparison has been run; `/api/v1/research` and the Research page state this explicitly. There are no held-out tasks yet.
* **Public hosting / hosted demonstration** — not authorised, not deployed. The dashboard is self-hosted and read-only.

## Deliberate design limits

* **General patch execution is disabled.** This release is not a general patch evaluator; it executes only the 48 project-supplied trusted samples.
* **No network isolation** for the oracle process (SV-006 open). Acceptable only while trusted samples alone execute.
* **Candidate-caused collection or import errors are `INVALID_RUN`**, not `FAIL`, because no oracle evidence exists in that case (Release C may refine this).
* **Process limit is per user.** `RLIMIT_NPROC` counts all processes of the service user, so the limit is blunt on a shared account; it is not enforced for root (the test is skipped there).
* **Static shared API tokens** — no SSO, no per-user sessions, no token rotation workflow. The dashboard uses a single viewer-privilege service token and performs only `GET` requests.
* **Public oracle pack is not secret** against an internet-enabled agent that obtains the pack; held-out material needs a separate distribution and contamination policy (not yet built).
* **Diagnostic scores are non-authoritative** and intentionally simple (pass ratios).

## Repository and release hygiene

* **Licenses are decided for project-owned material** (operator decision, 2026-12-30): Apache-2.0 for code, CC BY 4.0 for synthetic fixtures and documentation; brand assets and protected material excluded. See `rights/inventory.json` (1.1.0). These decisions are not legal clearance of third-party rights, and the trademark status of the name and banner remains unverified.
* **Visibility conflict (resolved by the operator on 2026-12-30):** the original assignment asked for a **public** repository while the controlling v1.1 engineering package required **private**; the repository was therefore created **private** and the conflict was flagged. The operator has since explicitly required public visibility for this repository, superseding the earlier private-repository requirement. The public-content audit and rights inventory were completed before the visibility change; protected assets remain outside the repository.
* **GitHub social preview** cannot be uploaded through the REST API; the banner must be set as the social preview manually in repository settings.
* **Credential hygiene:** the GitHub tokens used to create, push and publish this repository were supplied in plaintext in the assignment text. They were never written to the repository, logs, remote URLs or command lines, but each token supplied that way should be **revoked or rotated** once the operator no longer needs it.
* **Local paths in recorded evidence:** replay records and test fixtures default to the build host's directory layout (for example the recorded `python_executable` path and the default protected-directory path in `tests/conftest.py`, which is overridden with `MEDCODE_PROTECTED_DIR`). They contain no credentials or protected content.
* **Upstream deprecation warning** from Starlette's test client (`anyio.abc.BlockingPortal`) appears in the test output; it originates in pinned third-party code.

## Evidence caveats

* The wall-clock-timeout `INVALID_RUN` scenario could not be recorded as a replay (the oracle finished within the limit); automated tests cover the path.
* The evidence index predates the first commit (it cannot contain its own commit hash).
* A task is `ACCEPTED` on **validation** grounds only. The per-task `rights.status` fields are frozen with the hash-pinned manifests; the rights disposition for published material is recorded in `rights/inventory.json` (NFR-016).
* **Not re-verified without protected assets:** the 41 backend tests that need the protected oracle pack and trusted samples (API integration, execution pipeline and the SV security checks) and the Release-B validation of the 12 tasks could not be executed in the publication-session environment, where those assets were unavailable. The last full run is the recorded one from 2026-12-30 in `evidence/`.
