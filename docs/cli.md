# CLI reference (`medcode`)

Install with `pip install .` (entry point `medcode`). Python 3.12 only.

Local commands work offline on the repository's public pack; run-related commands call the REST API
at `MEDCODE_API_URL` (default `http://127.0.0.1:8080`) with bearer token `MEDCODE_API_TOKEN`. The CLI
never loads protected assets or adjudicates on its own.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | command succeeded (`runs result`: verdict `PASS`) |
| 1 | other error (doctor found an ERROR-level check, bundle verification failed) |
| 2 | usage error |
| 3 | request rejected (validation failure, policy rejection, HTTP 4xx, release gate blocked) |
| 4 | verdict `FAIL` |
| 5 | verdict `CRITICAL_FAIL` |
| 6 | verdict `INVALID_RUN` or run terminated without a coding outcome |
| 7 | API unreachable |

## Commands

| Command | Description |
|---|---|
| `medcode version [--json]` | version and host profile |
| `medcode doctor [--json]` | preflight: host profile, `prlimit`, public pack, allowlists, policy documents, oracle packs, trusted samples, storage, database, API keys, residual-risk acknowledgement |
| `medcode release verify [--json]` | release provenance gate; fails closed (exit 3, `release_gate: BLOCKED`) while no signing mechanism is approved |
| `medcode tasks list [--category] [--json]` | public task revisions |
| `medcode tasks show <task_id> [--version V] [--json]` | manifest, issue statement, approved sample digests |
| `medcode tasks validate <task_dir> [--json]` | **non-executing** static validation; success never grants trust |
| `medcode submissions create --task-id ID --sample-id SID [--task-version V] [--json]` | create a trusted-sample submission (evaluator) |
| `medcode runs start --submission-id SID [--acknowledge-residual-risk] [--client-request-id K] [--wait] [--json]` | start a run; the residual-risk notice is printed and must be acknowledged |
| `medcode runs status <run_id> [--wait] [--json]` | state and verdict of the canonical record |
| `medcode runs result <run_id> [--json]` | authoritative verdict, reason, diagnostic scores and observation table; exit code mirrors the verdict |
| `medcode runs cancel <run_id> [--json]` | cancel (no verdict) |
| `medcode runs export <run_id> [--out FILE] [--include-content] [--include-patch] [--verify] [--json]` | export an evidence bundle; `--verify` recomputes digests |
| `medcode runs list [--task-id] [--verdict] [--state] [--replay] [--limit] [--offset] [--json]` | list runs |
| `medcode demos list [--json]` / `medcode demos show <demo_id>` | recorded demonstrations (RECORDED REPLAY) from `demos/` |
| `medcode demos import [--json]` | import replays into the store (admin) |
| `medcode evidence verify <bundle.json> [--json]` | verify an exported bundle |
| `medcode serve [--host] [--port]` | run the REST API (uvicorn) |

## Examples

Output below is the program's real output on the build host (abbreviated with `…` where marked).

```console
$ medcode tasks validate tasks/cdi-001 | cut -c1-120
{'valid': True, 'executes_code': False, 'grants_trust': False, 'release_validated': False, 'errors': [], 'warnings': [], 'task': {'task_id': 'cdi-001', …}}

$ medcode release verify
{'release_gate': 'BLOCKED', 'checks': [{'check': 'public_task_pack_manifest_and_digests', 'ok': True, 'detail': {'tasks': 12}},
 {'check': 'oracle_pack_digests', 'ok': False, 'detail': {'reason_codes': ['ORACLE_PACK_SIGNATURE_MISSING']}},
 {'check': 'approved_signing_mechanism', 'ok': False, 'detail': {'reason_code': 'SIGNING_MECHANISM_NOT_APPROVED', …}},
 {'check': 'trusted_sample_digests', 'ok': True, 'detail': {'allowlisted': 48}}],
 'reason_codes': ['SIGNING_MECHANISM_NOT_APPROVED', 'ORACLE_PACK_SIGNATURE_MISSING']}
$ echo $?
3

$ medcode submissions create --task-id cdi-001 --sample-id cdi-001-reference --patch-file fix.diff
ERROR [GENERAL_PATCH_EXECUTION_DISABLED]: user-supplied patches are not evaluated in this release; only approved trusted samples execute
$ echo $?
3

$ medcode runs start --submission-id sub_…          # without acknowledgement (nothing is sent to the API)
RESIDUAL RISK NOTICE: Docker packaging does not prove containment of hostile code. This release executes ONLY project-supplied, …
Re-run with --acknowledge-residual-risk (or set MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK=true) to confirm you have read this notice.
$ echo $?
3

$ MEDCODE_API_URL=http://127.0.0.1:9 medcode runs list               # no server listening
ERROR [API_UNREACHABLE]: cannot reach API at http://127.0.0.1:9: [Errno 111] Connection refused
$ echo $?
7

$ medcode runs result run_…          # a known-invalid sample on cdi-001
VERDICT: CRITICAL_FAIL  reason=CRITICAL_INVARIANT_VIOLATED  policy=1  evidence=sha256:…
Diagnostic scores (NOT authoritative; never change the verdict):
{
  "authoritative": false,
  "affects_verdict": false,
  …
}
  [PASSED ] CDI001-O-META-01              O-META   CRITICAL mandatory=True  …
  [FAILED ] CDI001-O-DATA-01              O-DATA   CRITICAL mandatory=True  Distinct patients with identical display names are not merged
  …
$ echo $?
5
```

## Environment variables

`MEDCODE_API_URL`, `MEDCODE_API_TOKEN` (CLI); `MEDCODE_DATABASE_URL`, `MEDCODE_PROTECTED_DIR`,
`MEDCODE_DATA_DIR`, `MEDCODE_EVIDENCE_DIR`, `MEDCODE_PUBLIC_PACK_DIR`, `MEDCODE_ALLOWLIST_DIR`,
`MEDCODE_POLICY_PATH`, `MEDCODE_DEMOS_DIR`, `MEDCODE_API_KEYS`, `MEDCODE_RELEASE_VERIFICATION_MODE`,
`MEDCODE_EXECUTION_LIMITS`, `MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK`, `MEDCODE_WORKER_ENABLED`,
`MEDCODE_HELDOUT_ENABLED`, `MEDCODE_ENV`, `MEDCODE_API_HOST`, `MEDCODE_API_PORT` (server and tools).
See `.env.example`.
