# Release verification

## What "release verification" means here

Before the platform executes anything it must be able to prove **where the oracle pack and the trusted
samples came from**: an allowlisted identity, an exact manifest, matching hashes for every file, and —
in production — a signature from an **approved** signing mechanism with a verified trust root. If any
element is missing or mismatched, verification **fails closed**.

## Current status: BLOCKED by design

No signing mechanism has been selected or approved for this project, and none was invented. Therefore:

| Mode | Behaviour | Usable when |
|---|---|---|
| `strict` (default) | Requires an approved signature. Every oracle pack is refused with `ORACLE_PACK_SIGNATURE_MISSING` / `SIGNING_MECHANISM_NOT_APPROVED`; runs terminate as `INVALID_RUN`. | production — and today this means **no sample executes** in production mode |
| `development` | Digest-only verification; every run is stamped `UNSIGNED_DEVELOPMENT_MODE`. Refused when `MEDCODE_ENV=production`. | local validation and the recorded evidence in this repository |

```console
$ medcode release verify
{'release_gate': 'BLOCKED', 'checks': [
  {'check': 'public_task_pack_manifest_and_digests', 'ok': True, 'detail': {'tasks': 12}},
  {'check': 'oracle_pack_digests', 'ok': False, 'detail': {'reason_codes': ['ORACLE_PACK_SIGNATURE_MISSING']}},
  {'check': 'approved_signing_mechanism', 'ok': False, 'detail': {'reason_code': 'SIGNING_MECHANISM_NOT_APPROVED', ...}},
  {'check': 'trusted_sample_digests', 'ok': True, 'detail': {'allowlisted': 48}}], 'reason_codes': [...]}
$ echo $?
3
```

This is the intended result. A `PASS` here would be a fabricated assurance.

## What *is* verified today (digest level)

1. **Public task pack** — `tasks/pack.json` lists every `task.json` with its SHA-256; the registry
   refuses a manifest whose bytes differ.
2. **Task files** — baseline and fixture trees are re-hashed on load; "declared but missing",
   "digest mismatch" and "present but not declared" are all failures.
3. **Oracle pack** — `allowlist/oracle_packs.v1.json` pins the pack manifest digest; each task pins
   the same digest in `oracle_pack.digest`; on every run the pack loader re-hashes the manifest and every
   oracle file, and compares them to the allowlist (`ORACLE_PACK_DIGEST_MISMATCH` otherwise).
4. **Trusted samples** — `allowlist/trusted_samples.v1.json` binds `sample_id` → task/version/kind →
   artifact SHA-256 with `approved_by` and `review_record`. Any byte change →
   `TRUSTED_SAMPLE_DIGEST_MISMATCH`; an unknown id → `TRUSTED_SAMPLE_NOT_ALLOWLISTED`.
5. **Policies** — the JSON policy documents in `policy/` must equal the executable constants
   (`POLICY_TAMPER_DETECTED`).
6. **Migrations** — an applied migration whose content changed refuses to start.
7. **Evidence** — artifacts are content-addressed and re-verified; exported bundles can be re-verified
   with `medcode evidence verify`.

Digests prove **integrity**, not **authenticity**: an attacker who can rewrite the allowlist and the
artifacts together passes digest verification. Authenticity is what signatures are for, and that is
why the strict gate stays closed.

## Distributing protected assets

The oracle pack and the 48 sample artifacts are distributed **separately** from the repository,
through an operator-controlled authenticated channel. A recipient must:

1. obtain `allowlist/oracle_packs.v1.json` and `allowlist/trusted_samples.v1.json` from the repository;
2. verify the transferred files **before** placing them under `MEDCODE_PROTECTED_DIR`:

   ```bash
   python - <<'EOF'
   import hashlib, json, pathlib
   allow = json.load(open("allowlist/trusted_samples.v1.json"))
   root = pathlib.Path("received/samples")
   bad = [e["sample_id"] for e in allow["samples"]
          if hashlib.sha256((root / f"{e['sample_id']}.json").read_bytes()).hexdigest() != e["artifact_sha256"]]
   print("trusted samples:", len(allow["samples"]) - len(bad), "ok,", len(bad), "mismatched", bad)
   EOF
   ```

3. run `medcode doctor` and `medcode release verify` and read the results.

Until a signing mechanism exists, the authenticity of that channel is a **procedural** control
(who holds the files, how they are transferred), not a cryptographic one.

## What approving a signing mechanism would require (operator decision)

* Select a tool and key-management process (keys generated and kept **outside** the repository; a
  hardware token or managed signing service is preferable).
* Define the trust root: which key identities are accepted, how they are distributed to installs and
  how they are rotated and revoked.
* Sign the oracle pack **manifest** (which already covers every file digest) and the trusted-sample
  allowlist; record the signature in the pack directory.
* Implement verification in `medcode/oracles/pack.py::_verify_signature` behind the existing
  `strict` mode, add tests for tampered / missing / wrong-key signatures, and update this document.
* Only then flip `signing_mechanism_approved` in the capabilities model. Nothing else in the
  platform needs to change: the fail-closed path is already the default.

## Version compatibility

Recorded separately on every run: platform version, API schema version, task schema version, task
and pack version, oracle pack version, execution and verdict policy versions. A changed task, oracle
or policy is a new immutable version; historic evidence is never rewritten. Re-adjudication
(`POST /runs/{id}/readjudicate`, admin) appends a linked verdict under the current policy instead of
altering the original.
