# REST API reference (v1)

Base path `/api/v1`. Interactive OpenAPI docs at `/api/docs`, schema at `/api/openapi.json`.
Content type is JSON. Responses carry `X-Request-Id`, `Cache-Control: no-store` and security headers.
Request bodies are limited to 2 MiB.

## Authentication and roles

Every route except `GET /health/live` requires `Authorization: Bearer <token>`. Tokens and roles
come from the operator's `MEDCODE_API_KEYS` (JSON object token → role). Roles form a hierarchy:
`viewer` ⊂ `evaluator` ⊂ `admin`. If no key is configured, every protected route answers
`503 SERVICE_UNAVAILABLE` (fail closed). Tokens are compared in constant time and never logged.

## Error format (RFC 9457 problem details)

```json
{
  "type": ".../docs/api.md#general_patch_execution_disabled",
  "title": "GENERAL_PATCH_EXECUTION_DISABLED",
  "status": 403,
  "detail": "general user-supplied patch execution is disabled: ...",
  "data": { "submission_type": "USER_PATCH", "policy_version": "1" },
  "request_id": "…"
}
```

`title` is the stable machine-readable reason code.

### Reason codes

| Code | HTTP | Meaning |
|---|---|---|
| `AUTH_REQUIRED` | 401 | missing or invalid bearer token |
| `FORBIDDEN` | 403 | role insufficient |
| `NOT_FOUND` | 404 | unknown run, task revision, submission or demonstration |
| `CONFLICT` | 409 | run already terminal, submission not acceptable, immutable revision changed |
| `INVALID_REQUEST` | 422 | schema validation failed |
| `PAYLOAD_TOO_LARGE` | 413 | body exceeds 2 MiB |
| `GENERAL_PATCH_EXECUTION_DISABLED` | 403 | `USER_PATCH` submissions are never accepted in this release |
| `UNKNOWN_TASK_REVISION` | 422 | task id/version not in the verified pack |
| `TRUSTED_SAMPLE_NOT_ALLOWLISTED` | 422 | sample id has no approval record |
| `TRUSTED_SAMPLE_DIGEST_MISMATCH` | 422 | artifact bytes differ from the approved SHA-256 |
| `TRUSTED_SAMPLE_TASK_MISMATCH` | 422 | sample identity differs from its approval |
| `RISK_ACK_REQUIRED` | 422 | residual-risk notice not acknowledged (notice returned in `data.notice`) |
| `UNSUPPORTED_ENVIRONMENT` | 503 | host profile does not match the verified profile |
| `SERVICE_UNAVAILABLE` | 503 | authentication not configured / service not ready |

Run-level reason codes recorded on verdicts (`INVALID_RUN`): `ORACLE_PACK_INVALID` and its
sub-codes, `ORACLE_PACK_DIGEST_MISMATCH`, `ORACLE_PACK_SIGNATURE_MISSING`,
`SIGNING_MECHANISM_NOT_APPROVED`, `POLICY_ERROR`, `PROHIBITED_SUBMISSION`, `PATCH_APPLY_FAILED`,
`TASK_BASELINE_DIGEST_MISMATCH`, `TRUSTED_SAMPLE_DIGEST_MISMATCH`, `UNSUPPORTED_ENVIRONMENT`,
`ENVIRONMENT_ERROR`, `LIMITS_NOT_APPLIED`, `ORACLE_TIMEOUT`, `ORACLE_ERROR`,
`NONDETERMINISTIC_RESULTS`, `EVIDENCE_INCOMPLETE`, `EVIDENCE_FINALIZATION_FAILED`,
`INFRASTRUCTURE_ERROR`, `WORKER_RESTARTED`.

## Routes

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live` | – | liveness |
| GET | `/health/ready` | – | database, schema versions, host profile, registry counts (503 when not ready) |
| GET | `/system/capabilities` | viewer | restricted-mode capabilities, residual-risk notice, absent assurances |
| GET | `/policy` | viewer | execution and verdict policy documents and digests |
| GET | `/tasks?category=` | viewer | public task summaries + allowlisted trusted-sample digests |
| GET | `/tasks/{task_id}/revisions/{version}` | viewer | manifest, issue statement, approved samples (digests only) |
| POST | `/tasks/validate` | viewer | **non-executing** static validation of an inline task document |
| POST | `/submissions` | evaluator | create a `TRUSTED_SAMPLE` submission (201) |
| GET | `/submissions/{id}` | viewer | submission record |
| POST | `/runs` | evaluator | start a run (202); idempotent per `client_request_id` |
| GET | `/runs?task_id=&verdict=&state=&is_replay=&limit=&offset=` | viewer | list runs (`verdict=NONE` = no verdict) |
| GET | `/runs/{run_id}` | viewer | canonical run view: run, events, observations, verdict(s), artifacts |
| POST | `/runs/{run_id}/cancel` | evaluator | cancel; terminal states cannot be cancelled |
| POST | `/runs/{run_id}/readjudicate` | admin | append a linked re-adjudication record (same evidence, current policy) |
| GET | `/runs/{run_id}/observations` | viewer | oracle observations |
| GET | `/runs/{run_id}/evidence` | viewer | artifact digests + live tamper verification (no content) |
| GET | `/runs/{run_id}/export?include_content=&include_patch=` | viewer / evaluator / admin | export bundle; content requires `evaluator`; reference-patch text requires `admin` |
| GET | `/demonstrations` | viewer | recorded demonstrations (RECORDED REPLAY) |
| GET | `/demonstrations/{demo_id}` | viewer | sanitized replay document |
| POST | `/demonstrations/import` | admin | import replays into the store as `is_replay=true` (idempotent) |
| GET | `/overview` | viewer | dashboard overview statistics (actual data) |
| GET | `/research` | viewer | research track status (explicitly empty) |
| GET | `/rights` | viewer | rights inventory records |
| GET | `/audit?limit=` | admin | append-only audit events |

### POST /tasks/validate — never executes contributed code

Request: `{"files": {"task.json": "<text>", "baseline/mod.py": "<text>", "fixtures/x.json": "<text>"}}`.
Response: `valid`, `executes_code: false`, `grants_trust: false`, `release_validated: false`,
`errors[]`, `warnings[]`, `task`, `file_count`, `tree_digest`. The validator installs a guard around
process spawning, `exec`/`eval` and task-local imports while it runs; any attempt fails the
validation. Success is **not** trust and **not** release validation.

### POST /submissions

```json
{"task_id": "cdi-001", "task_version": "1.0.0", "submission_type": "TRUSTED_SAMPLE",
 "sample_id": "cdi-001-reference", "claimed_outcome": null}
```

`claimed_outcome` is recorded for audit and ignored by the evaluator. `submission_type: USER_PATCH`
is rejected with `GENERAL_PATCH_EXECUTION_DISABLED` before any run exists.

### POST /runs

```json
{"submission_id": "sub_…", "acknowledge_residual_risk": true, "client_request_id": "optional"}
```

Returns the run view (202). With the background worker enabled the run completes asynchronously;
poll `GET /runs/{run_id}` until `state` is terminal. Cancellation is a state (`CANCELLED`) without a
verdict; interruption produces `INVALID_RUN` (`WORKER_RESTARTED`).

### Run view

```json
{
  "run": {"run_id": "run_…", "state": "COMPLETED", "task_id": "cdi-001", "task_version": "1.0.0",
          "sample_id": "cdi-001-reference", "sample_kind": "REFERENCE", "policy_mode": "TRUSTED_SAMPLES_ONLY",
          "policy_digest": "sha256:…", "oracle_pack_id": "public-healthcare-v1", "oracle_digest": "sha256:…",
          "signature_status": "UNSIGNED_DEVELOPMENT_MODE", "is_replay": false, "error_code": null, "…": "…"},
  "events": [{"seq": 0, "from_state": null, "to_state": "RECEIVED", "at": "…", "detail": {}}],
  "observations": [{"oracle_id": "CDI001-O-DATA-01", "family": "O-DATA", "severity": "CRITICAL",
                    "mandatory": true, "outcome": "PASSED", "description": "…", "repeats": ["PASSED", "PASSED"]}],
  "verdict": {"verdict": "PASS", "reason_code": "ALL_MANDATORY_INVARIANTS_PASSED", "seq": 1,
              "policy_version": "1", "policy_digest": "sha256:…", "evidence_manifest_digest": "sha256:…",
              "failed_critical_oracles": [], "failed_mandatory_oracles": [],
              "diagnostic_scores": {"authoritative": false, "affects_verdict": false, "overall": {"passed": 17, "total": 17, "ratio": 1.0}}},
  "verdicts": ["…all appended verdict records…"],
  "artifacts": [{"digest": "sha256:…", "kind": "junit_xml", "size": 1234, "sha256": "…"}]
}
```

### Export bundles and verification

`GET /runs/{id}/export` returns a portable bundle: run, observations, verdict(s), events, the
evidence manifest and artifact entries. Without `include_content=true` the bundle is a **sanitized
replay** (digests only). With content (evaluator role) raw oracle logs are included but reference-patch
text is withheld (`omitted: REFERENCE_SOLUTION_CONTENT_WITHHELD`) unless `include_patch=true` (admin).
Verify any bundle with `medcode evidence verify bundle.json` (or `medcode runs export --verify`):
artifact content is re-hashed against the manifest; tampering is reported.

## Consistency guarantee

The CLI and dashboard call these routes; there is no other path to a run record. The same run id
therefore always yields the same state and verdict on every surface (`NFR-002`, `A02`).
