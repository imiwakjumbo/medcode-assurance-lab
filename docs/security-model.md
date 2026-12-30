# Security model

This document describes what MedCode Assurance Lab defends against in its current (Release A/B)
form, what evidence exists for each claim, and — explicitly — what it does **not** protect against.
It is a self-assessment by the implementer. **No independent external security review has been
performed.**

## Binding operating mode

Only project-supplied, reviewed, allowlisted and SHA-256-verified **trusted samples** execute.
General user-supplied patch execution is disabled in code (`general_patch_execution=False` is a
literal in the capabilities model and the execution policy; there is no configuration that enables it).
Docker packaging is a deployment convenience, **not** an isolation proof.

## Trust boundaries

```
 A  public / operator clients (CLI, browser, API callers)
      │  bearer token, role (viewer ⊂ evaluator ⊂ admin), request-id, body-size limit
 B  control plane (FastAPI + RunService)          ── authorises, validates, never executes candidate code
      │  only verified trusted samples reach the coordinator
 C  guarded execution coordinator + oracle runner ── fresh workspace, prlimit, wall clock
      │  only the evaluator's pytest record and JUnit cross-check are verdict inputs
 D  adjudication (pure function, frozen policy)   ── never reads candidate output or diagnostic scores
      │  evidence stored and verified before any verdict is written
 E  PostgreSQL metadata + content-addressed evidence (append-only triggers, digests)
```

Protected assets (oracle tests, reference / known-invalid / alternative solutions) live in
`MEDCODE_PROTECTED_DIR`: outside the repository, outside every candidate workspace, read-only in the
Compose deployment. Separate services are **logically** separated; on one host they share a kernel and
an administrator and are therefore **not** independently secured hosts.

## Residual risks of a single-machine deployment (accepted, not eliminated)

Kernel exploit or container escape · Docker daemon privileges · host administrator compromise ·
side channels · resource starvation · malicious packages · outbound network exfiltration · public
oracle discovery by an internet-enabled agent · shared-filesystem leaks. **A single host cannot
protect private research material from a hostile host administrator.** The notice is shown by
`medcode doctor`, returned by `GET /api/v1/system/capabilities`, displayed in the dashboard and in
`docs/installation.md`, and must be acknowledged before every execution.

## Threat model (T01–T18)

| ID | Threat | Mitigation in this release | Evidence | Residual / open |
|---|---|---|---|---|
| T01 | Docker daemon / host control | No Docker socket mounted; the platform never invokes a container runtime; containers run as non-root with all capabilities dropped, `no-new-privileges`, read-only rootfs | Compose file (inspection only — Docker was not available in the build environment) | Unverified at runtime (A01 open) |
| T02 | Oracle tampering | Pack manifest digest allowlisted and pinned per task; every file digest verified on every run; private per-run copy; signature required in strict mode | SV019 tests, `test_policy_file_tampering_is_detected`, `test_registry_detects_baseline_tampering` | No signing mechanism approved yet: authenticity rests on digests in `development` mode |
| T03 | Private solution leakage | Protected assets outside repo and workspace; API never returns oracle source or reference patches; sanitized replays carry digests only; audit tool fingerprints protected content against the repo | SV005 tests, `tools/audit_repo.py` | Host administrator can read the store; a public oracle pack is not secret against an internet-enabled agent |
| T04 | Network exfiltration | **None.** No network namespace or firewall; only trusted samples run | — | **Open.** Mandatory before Release C (SV006) |
| T05 | Archive / path / symlink escape | No archives accepted; strict unified diff only; absolute paths, `..`, symlinks and binary content rejected; workspaces are fresh directories under the data root | `test_apply_rejects_traversal_and_binary_and_unknown_file`, `test_workspace_rejects_patch_that_touches_protected_or_unknown_paths`, `test_static_validation_rejects_binary_and_symlinks_and_bad_schema` | Not a kernel-level confinement of a running process (Release C) |
| T06 | Forged logs / output | Only the evaluator's pytest record and JUnit cross-check are inputs; candidate stdout and exit codes are ignored; files written into the workspace during execution fail closed (O-META-09); record/JUnit count mismatch → `ORACLE_ERROR` | SV013 tests | — |
| T07 | Hostile dependency | `setup_hooks` must be empty (model validator); declared dependencies are metadata only — nothing is ever installed; the oracle interpreter is the pinned platform interpreter | `TaskManifest._consistent`, 12/12 tasks declare no dependencies | Supply chain of the platform's own pinned packages (see `requirements.lock.txt`) |
| T08 | Resource exhaustion | `prlimit`: CPU, address space, process count, file size; wall-clock timeout with process-group kill; fail closed if `prlimit` is missing | `test_runner_enforces_resource_limits`, `test_runner_memory_limit_kills_runaway_allocation`, `test_runner_enforces_process_count_limit`, `test_runner_enforces_file_size_limit`, `test_runner_fails_closed_when_prlimit_is_unavailable` | Disk consumption by many small files; parent-process memory |
| T09 | API authorization | Role hierarchy on every route, constant-time token comparison, 503 when no key is configured, RFC 9457 errors, 2 MiB body limit, request ids | SV018 tests, `test_authentication_and_authorisation_matrix`, `test_api_fails_closed_without_configured_keys` | Tokens are static shared secrets; rotate on exposure |
| T10 | Artifact provenance attack | Trust bound to exact artifact SHA-256 in `allowlist/`; any byte change invalidates approval; pack digest pinned in each task; strict mode refuses unsigned packs | SV015, SV019 tests | See T02 |
| T11 | Public vs held-out contamination | Every task carries `visibility`; held-out tasks are not loaded unless `MEDCODE_HELDOUT_ENABLED=true` and are never exported | `TaskRegistry` gating | No held-out pack exists yet; research track not run |
| T12 | False PASS on storage/DB failure | Evidence written **and verified** before any verdict; missing manifest → `EVIDENCE_FINALIZATION_FAILED`; mandatory `ERROR/MISSING/SKIPPED` → `INVALID_RUN`; append-only DB triggers; startup recovery → `INVALID_RUN` | SV016 tests, `test_database_append_only_triggers`, `test_recovery_marks_interrupted_runs_invalid_never_pass` | — |
| T13 | Self-designated trusted sample | Trust exists only in the allowlist; metadata, `claimed_outcome` and sample-embedded flags are ignored | `test_sv013_claimed_outcomes_and_metadata_are_ignored`, `test_sv015_metadata_cannot_grant_trust` | Allowlist changes require operator review (process control) |
| T14 | API leaking private evidence | Export content requires `evaluator`; reference-patch text requires `admin`; replays are digests-only | SV005, `test_run_lifecycle_via_api_and_export_roles` | Evaluators can read raw oracle logs of runs they can see |
| T15 | Secrets in logs | Tokens never logged; per-run environment manifest contains only host profile, policy, limits, pack summary; audit tool scans for credential patterns; `.env*` and `*.key` ignored by git | `tools/audit_repo.py` | Operator must keep tokens out of shell history, URLs and command lines |
| T16 | Worker crash / retry | Startup recovery terminates non-terminal runs as `INVALID_RUN` (`WORKER_RESTARTED`); `client_request_id` makes start idempotent; no automatic re-execution that could change a verdict | `test_recovery_marks_interrupted_runs_invalid_never_pass` | — |
| T17 | Cross-run residual state | Fresh workspace per run, removed afterwards; nothing is shared between runs except the read-only store | `test_sv012_runs_use_fresh_workspaces_and_leave_no_residue`, O-META-09 | Shared kernel caches / side channels (single host) |
| T18 | Hostile oracle / test code | Oracles are project-authored, digest-bound and reviewed; candidate code never defines tests; test files are never writable from the workspace | SV005, SV019 | Oracle code runs with the service user's privileges; review status is `AUTOMATED_REVIEW_ONLY` |

## Mandatory verification SV-001 … SV-020 — status

Status meanings: **Tested** = an automated test in this repository exercises the property and passes;
**Applied, unverified** = configured in code or packaging but not executed in this build; **Open** = not
provided in Release A.

| ID | Requirement | Status | Evidence / notes |
|---|---|---|---|
| SV-001 | No daemon access | Applied, unverified | Compose file mounts no Docker socket; Docker not executed in this build |
| SV-002 | Host path protection | Tested (partial) | Traversal, symlink, binary and out-of-scope patches rejected; no kernel confinement |
| SV-003 | Secrets isolation | Tested (partial) | Fail-closed auth, no secrets in manifests/logs, audit scan; host admin out of scope |
| SV-004 | Canonical oracle immutability | Tested | Per-run digest verification; tampered pack fails closed; append-only schema |
| SV-005 | Protected assets not disclosed | Tested | `test_sv005_*` (API and workspace) |
| SV-006 | Network policy | **Open** | `test_sv006_network_isolation_is_not_provided_in_release_a` asserts the gap |
| SV-007 | Safe path and archive handling | Tested (partial) | Diff-only input; no archive extraction exists |
| SV-008 | Memory budget | Tested | 600 MiB allocation under a 256 MiB limit never passes |
| SV-009 | CPU / wall-clock | Tested | Infinite loop under 1 s CPU / 3 s wall clock killed; `ORACLE_TIMEOUT` → `INVALID_RUN` |
| SV-010 | Process limits | Tested | `fork()` refused under `--nproc=48` (skipped when running as root, where the kernel does not enforce it) |
| SV-011 | Disk / log limits | Tested | Write capped at exactly the 32 MiB `--fsize` limit; outcome `FAILED` |
| SV-012 | Cross-run state separation | Tested | Fresh workspaces, no residue, post-execution integrity |
| SV-013 | Fake-oracle-output rejection | Tested | `test_sv013_*` |
| SV-014 | Arbitrary user patch rejected | Tested | `test_sv014_*`, `test_user_patch_submission_is_rejected_before_any_run_exists` |
| SV-015 | Changed trusted sample rejected | Tested | `test_sv015_*` |
| SV-016 | Interruption cannot falsely PASS | Tested | `test_sv016_*`, recovery and cancellation tests |
| SV-017 | Evidence tamper detected | Tested | `test_sv017_*`, bundle verification tests |
| SV-018 | API authorization | Tested | `test_sv018_role_matrix_on_every_mutating_route` |
| SV-019 | Authenticated oracle pack integrity | Digest path tested; signatures absent | Strict mode fails closed because no signing mechanism is approved |
| SV-020 | Unsupported hosts fail closed | Tested (simulated) | Host profile check unit-tested; only Linux/x86_64/Python 3.12 actually executed |

Default limits: CPU 30 s, address space 1024 MiB, wall clock 90 s, 128 processes, 32 MiB per file,
2 repeats in the recorded validation (configurable through `MEDCODE_EXECUTION_LIMITS`).

## Isolation technology comparison (documented, none approved for hostile code)

The engineering package requires this comparison to be carried out **before** any general execution
and forbids installing specialised technology without approval. Nothing below was installed or tested
by this project; descriptions are general and intended for the operator's decision, not as assurance.

| Technology | Boundary | Adequate for trusted samples | Adequate for arbitrary hostile patches | Status here |
|---|---|---|---|---|
| OS resource limits (`prlimit`) | Same kernel, same user | Yes — bounds accidents and defects of reviewed code | **No** — filesystem, network and other processes remain reachable | In use, tested |
| Docker / OCI containers | Namespaces, cgroups, capabilities on a shared kernel | Packaging convenience | **No** — shared kernel; escapes are a class of known attacks; Docker is not proof | Compose provided; unverified in this build |
| seccomp + user namespaces | System-call filtering | Reduces kernel attack surface | Not sufficient alone; not evaluated here | Not implemented |
| gVisor-type user-space kernels | Application-kernel interface re-implemented in user space | Overkill | Candidate for Release C; compatibility and performance must be measured | Not approved, not installed |
| MicroVMs (e.g. Firecracker-type) | Hardware virtualisation | Overkill | Strongest commonly available boundary; needs KVM and operational support | Not approved, not installed |

## Gate for any future general (Release C) execution

All of the following, together: explicitly approved isolation technology · security tests passed with
evidence on the documented host profile · documented residual risks · explicit operator authorisation.
Approval alone or tests alone are insufficient. Absence of independent external review must be
disclosed. Until then `USER_PATCH` submissions are refused before any run exists.

## Release provenance

Missing or mismatched manifest, hash or required signature fails closed. Signer authenticity and the
trust root must be verified, not merely a raw SHA-256. Signing keys never live in the repository. No
signing tool has been selected or approved; `medcode release verify` therefore reports `BLOCKED` by
design. See `docs/release-verification.md`.

## Reporting a vulnerability

See `SECURITY.md`. Please do not open public issues for security problems.
