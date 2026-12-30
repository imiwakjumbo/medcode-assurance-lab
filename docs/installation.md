# Installation guide

This guide covers self-hosting MedCode Assurance Lab on a single 64-bit Linux host with Docker
Engine + Compose v2, and running it directly on Linux without Docker.

## Read this before installing: residual risk

> **Docker packages the application but does not prove containment of malicious code.** General
> patch execution is **disabled**; this release executes only approved, project-supplied,
> hash-verified trusted samples. A single-machine deployment **cannot** guarantee protection against
> host, kernel, runtime, daemon or administrator compromise, side channels, resource starvation,
> malicious packages or network exfiltration. No independent external security review has been
> performed.

The same notice is shown by `medcode doctor`, returned by `GET /api/v1/system/capabilities`, displayed
in the dashboard, and must be acknowledged before every execution (`acknowledge_residual_risk`).

## Supported platform matrix

| Component | Verified for local (non-Docker) test runs | Docker clean-machine verification |
|---|---|---|
| OS | Debian GNU/Linux 13 (trixie), kernel 5.10.134, x86_64 | **NOT VERIFIED** |
| Python | 3.12.16 | 3.12-slim-bookworm image provided, untested |
| PostgreSQL | 17.12 (Debian package) | `postgres:17-bookworm` pinned, untested |
| Node.js / Next.js | Node 24.24.0 / Next.js 16.5.3 | `node:24-bookworm-slim` image provided, untested |
| Docker Engine / Compose | **not available in the build sandbox** | **GATE UNMET (A01)** |

No macOS or Windows support is claimed. The host profile check (`Linux`, `x86_64`, `Python 3.12`)
fails closed: runs are refused with `UNSUPPORTED_ENVIRONMENT` on other profiles.

Minimum resources used in verification: 2 vCPU, 8 GiB RAM, ~8 GB free disk. The Compose file sets
`mem_limit` 2 g for the API, 1 g for the database, 1 g for the dashboard, and `cpus: 2.0`/`1.0`.

## What you need

1. Docker Engine 24+ with the Compose v2 plugin (for the Docker route), or Python 3.12, PostgreSQL 17
   and Node.js 24 (for the direct route).
2. **Protected assets**, distributed separately by the operator through an authenticated channel:
   * the oracle pack `public-healthcare-v1@1.0.0` (directory `oracle_packs/public-healthcare-v1/1.0.0/`),
   * the 48 trusted-sample artifacts (`samples/<sample_id>.json`).
   Verify their SHA-256 values against `allowlist/oracle_packs.v1.json` and
   `allowlist/trusted_samples.v1.json` **before** placing them under `./protected/`. Any byte
   difference invalidates approval and is rejected (`TRUSTED_SAMPLE_DIGEST_MISMATCH`,
   `ORACLE_PACK_DIGEST_MISMATCH`).
3. API tokens. Generate three different tokens:
   `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.

## Docker route (unverified in this build)

```bash
git clone https://github.com/imiwakjumbo/medcode-assurance-lab.git
cd medcode-assurance-lab
cp .env.example .env            # set POSTGRES_PASSWORD, MEDCODE_API_KEYS, MEDCODE_API_TOKEN
mkdir -p protected              # place the verified oracle pack and samples here (read-only mount)
docker compose up --build -d
docker compose exec api medcode doctor
```

What the Compose file enforces: no Docker socket mounted; non-root users in both images; all
capabilities dropped with `no-new-privileges`; read-only root filesystems with explicit `tmpfs`;
`./protected` mounted read-only; CPU, memory and PID limits; API and dashboard published on
`127.0.0.1` only (ports 8080 and 3000); health checks and `depends_on` ordering.

```bash
# verify everything the installer can verify
docker compose exec api medcode release verify     # BLOCKED until an approved signed pack exists
docker compose exec api medcode doctor --json
curl -s http://127.0.0.1:8080/api/v1/health/ready
```

Open `http://127.0.0.1:3000` for the dashboard. Behind a reverse proxy, add TLS and keep the
upstream bound to loopback.

### Execution and signatures in production

`MEDCODE_RELEASE_VERIFICATION_MODE=strict` (the default) requires oracle packs signed by an
**approved** signing mechanism. No mechanism has been approved yet, so in production mode the
platform runs, serves the dashboard, validates tasks statically and replays recorded
demonstrations, but **refuses to execute samples** (`ORACLE_PACK_SIGNATURE_MISSING`). This is the
intended fail-closed behaviour, not a defect. `MEDCODE_RELEASE_VERIFICATION_MODE=development` permits
digest-only verification and stamps every run `UNSIGNED_DEVELOPMENT_MODE`; it is refused when
`MEDCODE_ENV=production`.

## Direct Linux route (how the evidence in this repository was produced)

```bash
python3.12 -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
createdb medcode                                   # PostgreSQL 17
export MEDCODE_DATABASE_URL=postgresql://user:pass@127.0.0.1:5432/medcode
export MEDCODE_PROTECTED_DIR=/srv/medcode/protected
export MEDCODE_RELEASE_VERIFICATION_MODE=development   # digest-only; never in production
export MEDCODE_API_KEYS='{"<viewer>":"viewer","<evaluator>":"evaluator","<admin>":"admin"}'
medcode doctor
medcode serve --host 127.0.0.1 --port 8080
cd dashboard && npm ci && npm run build && MEDCODE_API_URL=http://127.0.0.1:8080 MEDCODE_API_TOKEN=<viewer> npm run start
```

## Operator journey

1. `medcode release verify` → read the BLOCKED reasons (signing mechanism not approved).
2. `medcode doctor` → configuration, policies, packs, storage, database.
3. `curl .../system/capabilities` → `general_patch_execution: false`, residual-risk notice.
4. `medcode demos import` (admin) → load the recorded demonstrations; they appear as RECORDED REPLAY.
5. Execute a trusted sample (evaluator role) and confirm CLI, API and dashboard show the same run id,
   state and verdict.
6. Author a task and run `medcode tasks validate` → static, non-executing.
7. Try to submit your own patch → `GENERAL_PATCH_EXECUTION_DISABLED` (no run is created).

## Storage, backup, restart, upgrade

* State lives in the `medcode-data` volume (content-addressed evidence, workspaces) and the
  `pgdata` volume (PostgreSQL). **Back up both**; evidence is only useful together with its
  database records: `docker compose exec db pg_dump -U medcode medcode > medcode.sql` plus a copy of
  the `medcode-data` volume.
* Restart: `docker compose restart`. Runs left mid-flight are terminated on startup with
  `INVALID_RUN` (`WORKER_RESTARTED`) — they can never become `PASS`.
* Upgrade: pull, then `docker compose up --build`. Migrations run automatically on API start; an
  applied migration whose file content changed refuses to start (tamper detection). Task revisions
  are immutable; a changed task must be published under a new version.
* Logs: standard output only; request ids correlate API errors with server logs; no secrets are
  logged.

## Uninstall

`docker compose down -v` removes containers and volumes (this deletes all evidence and metadata).
