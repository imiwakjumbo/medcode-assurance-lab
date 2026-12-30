# Security policy

## Supported versions

| Version | Status |
|---|---|
| 0.1.x (this repository, `main`) | restricted release; security fixes only |

## Reporting a vulnerability

**Please do not open a public issue for a vulnerability.** Use GitHub's private vulnerability
reporting ("Security" tab → "Report a vulnerability") on the repository, or contact the maintainer
through the private channel published on the operator's GitHub profile. Include a description, the
affected component, reproduction steps and — if possible — a patch or test. You can expect an
initial response within 14 days. Coordinated disclosure is appreciated; no bounty is offered.

## What this release is and is not

MedCode Assurance Lab is a **restricted trusted-sample evaluation platform**:

* It executes **only project-supplied, reviewed, hash-verified trusted samples**. Arbitrary
  user-supplied patches are rejected before a run exists.
* Docker packaging is **not** treated as proof of hostile-code containment. No isolation technology
  has been approved for general execution.
* A single-machine deployment cannot guarantee protection against host, kernel, runtime, daemon or
  administrator compromise, side channels, resource starvation, malicious packages or network
  exfiltration. No network isolation is applied to the oracle process.
* **No independent external security review has been performed.** Nothing in this repository is a
  security certification.

The full threat model (T01–T18), the verification list (SV-001–SV-020) with the status of each item,
trust boundaries and residual risks are maintained in [docs/security-model.md](docs/security-model.md).

## Security-relevant design decisions

* Fail closed: missing or mismatched manifests, digests or required signatures block execution;
  unsupported host profiles refuse to run; unconfigured API authentication rejects every request.
* Trust in a sample is bound to the exact SHA-256 of the artifact; metadata flags cannot grant trust.
* Verdicts come from a deterministic, versioned policy over evaluator-controlled evidence only;
  candidate-written files, stdout or claims are never verdict inputs.
* Evidence is content-addressed and append-only (database triggers reject UPDATE/DELETE on verdicts,
  events, observations, audit records and artifacts).
* Protected oracle source, reference solutions and held-out material never enter the repository or a
  candidate workspace; replays are sanitized to digests only.
