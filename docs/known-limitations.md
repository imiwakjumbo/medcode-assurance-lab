# Known limitations and unmet gates

This page lists, without softening, everything that is **not** done, not verified, or not claimed.
It is the companion to `docs/security-model.md` (threats) and `docs/requirements-traceability.md`
(requirements).

## Unmet acceptance gates

| Gate | Status | Why |
|---|---|---|
| **A01** Docker clean-machine install on the exact documented versions | **NOT MET** | Docker was not available in the build environment. Images, Compose file and install guide exist but were never built or run. The direct-Linux route is how all evidence was produced. |
| **A12** Explicit public release authorisation | **NOT GRANTED** | Nothing has been published or publicly released; the repository is private. |
| Release signing | **BLOCKED by design** | No signing mechanism approved; `medcode release verify` returns `BLOCKED`; all recorded runs are `UNSIGNED_DEVELOPMENT_MODE`. |
| Release C (arbitrary patches) | **NOT STARTED** | Isolation technology not approved; network isolation absent; no operator authorisation. `USER_PATCH` is refused before a run exists. |

## Not verified

* **Docker / Compose / GitHub Actions** — never executed here. The CI workflow is committed but Actions are disabled on the repository pending operator approval.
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

* **Licenses are proposals.** All 11 project-owned rights records are `PENDING_OPERATOR`; brand and trademark status are unverified.
* **Visibility conflict (flagged, not silently resolved):** the pasted assignment asked for a **public** repository; the controlling v1.1 engineering package (`MANIFEST.json`, `00_START_HERE.md`,
  `repository_authorization_update.md`, handoff) requires **private**. Per the package rule "in conflicts, apply the stricter security restriction and flag the conflict", the repository was created **private**. Making it public requires an explicit operator decision (and A12).
* **GitHub social preview** cannot be uploaded through the REST API; the banner must be set as the social preview manually in repository settings.
* **Credential hygiene:** the GitHub token used to create and push this repository was supplied in plaintext in the assignment text. It was never written to the repository, logs, URLs or command lines, but it should be **revoked or rotated** now that the work is pushed.
* **Upstream deprecation warning** from Starlette's test client (`anyio.abc.BlockingPortal`) appears in the test output; it originates in pinned third-party code.

## Evidence caveats

* The wall-clock-timeout `INVALID_RUN` scenario could not be recorded as a replay (the oracle finished within the limit); automated tests cover the path.
* The evidence index predates the first commit (it cannot contain its own commit hash).
* A task is `ACCEPTED` on **validation** grounds only; the rights disposition for every component remains pending, and no distribution takes place until the operator decides (NFR-016).
