# Licensing and provenance

**Status: the licensing policy for project-owned material was decided by the project owner (operator)
on 2026-12-30, for the publication of this source repository.** The authoritative record is the
machine-readable [`rights/inventory.json`](../rights/inventory.json) (inventory 1.1.0). The decisions
below cover project-owned material only; they are not legal clearance of third-party rights and not
legal advice. Publication of the repository is not a signed software release (see
[Release verification](release-verification.md)).

## License summary

| Material | License |
|---|---|
| Application and CLI code (`medcode/`), dashboard code (`dashboard/`), platform tests (`tests/`), tooling (`tools/`) | Apache License 2.0 — the [`LICENSE`](../LICENSE) file |
| Benchmark baseline code (`tasks/*/baseline`, executable test code) | Apache License 2.0 |
| Synthetic fixtures (`tasks/*/fixtures`), documentation (`README.md`, `docs/`, community documents) | CC BY 4.0 |
| Protected assets (oracle packs, reference solutions, negative and alternative solutions) | Not published; restricted, operator-controlled distribution |
| Project name and banner (`docs/assets/medcode-assurance-lab-banner.png`) | Brand assets, all rights reserved; **not** covered by the code or data licenses; no trademark licence granted or implied |

## Rights inventory (summary)

| Record | Subject | License | Status |
|---|---|---|---|
| `app-software` | `medcode/` application code | Apache-2.0 | approved |
| `cli-code` | `medcode/cli` | Apache-2.0 | approved |
| `dashboard-code` | `dashboard/` (Next.js) | Apache-2.0 | approved |
| `platform-tests` | `tests/` platform test suite | Apache-2.0 | approved |
| `tooling-code` | `tools/` scripts | Apache-2.0 | approved |
| `task-baselines` | `tasks/*/baseline` benchmark code | Apache-2.0 (executable test code) | approved |
| `task-fixtures` | `tasks/*/fixtures` synthetic records | CC BY 4.0 | approved |
| `oracle-packs` | protected oracle packs | not published, operator-controlled | restricted |
| `reference-solutions` | protected reference solutions and negative controls | not published, restricted | restricted |
| `documentation` | `README.md`, `docs/`, community documents | CC BY 4.0 | approved |
| `brand-banner` | `docs/assets/medcode-assurance-lab-banner.png` | all rights reserved; **not** covered by the code or data licenses | approved for public display |
| `brand-name` | "MedCode Assurance Lab" | all rights reserved; trademark status unverified; no trademark licence | approved for use as the project name |
| `community-conduct` | `CODE_OF_CONDUCT.md` | CC BY 4.0 (adapted from the Contributor Covenant 2.1) | approved for use |
| `third-party-python` | FastAPI, Pydantic, Starlette, Uvicorn, psycopg, httpx, pytest, anyio (+ transitive) | MIT / BSD / Apache-2.0 per package; **LGPL-3.0-only** for the psycopg packages | approved for use |
| `third-party-node` | Next.js, React, Tailwind CSS, Jest, Playwright, TypeScript (+ transitive) | MIT / ISC / Apache-2.0 / BSD / BlueOak / MIT-0; build tree also MPL-2.0 (lightningcss), LGPL-3.0-or-later (sharp-libvips), CC BY 4.0 (caniuse-lite) | approved for use |
| `third-party-standards` | HL7 FHIR R4 (4.0.1), UCUM (referenced by identifier) | referenced specification licenses | approved for reference |
| `task-manifest-rights-fields` | `rights.status` inside the twelve hash-pinned task manifests | metadata | frozen at validation (see below) |
| `medlattice-derived` | MedLattice-derived materials | **none used** | not applicable |

Each `approved` decision cites the operator publication directive of 2026-12-30 in its `decision`
field. Inventory 1.0.0 had marked every project-owned record `PENDING_OPERATOR`; it also summarised
the Python dependencies without the LGPL-3.0 status of the psycopg packages and had no record for
`tools/` or for the adapted code of conduct. Both are corrected in 1.1.0 from the installed package
metadata and the files themselves.

## Provenance

* **Application and test code** — written for this project. No code was copied from MedLattice or
  any other project.
* **Synthetic fixtures** — generated deterministically by `tools/gen_fixtures.py` and
  `tools/fixtures/<task>.py`. Every record is invented: fictional identifiers
  (`http://example.org/fhir/synthetic-mrn`, `…/synthetic-lab-codes`), no LOINC or SNOMED content,
  UCUM-style unit strings, no real patient data (NFR-006).
* **FHIR R4 4.0.1** — referenced as a specification by link only; no copied standard text. The
  implemented subset is bounded and listed in `docs/architecture.md`.
* **Banner** — the operator-supplied brand asset, included byte-identical
  (SHA-256 `17dc67aa…`); not redesigned, recoloured or replaced. No third-party logos, credits or
  watermarks are visible in the artwork; its chain of title rests on the operator's supply and
  approval and was not independently verified.
* **Protected assets** — oracle tests and solutions are authored and kept outside the repository
  (`docs/architecture.md`). Their distribution is an operator decision.
* **Third-party packages** — pinned exactly in `requirements.lock.txt` and
  `dashboard/package-lock.json`; license texts remain in the packages. `tools/audit_repo.py` checks
  that no unapproved third-party asset or credential enters the repository.
* **Per-task rights fields** — the `rights.status` values inside the twelve `tasks/<id>/task.json`
  manifests read `PENDING_OPERATOR` because the manifests were frozen in that state when the pack
  `public-healthcare-v1@1.0.0` was validated. `tasks/pack.json` pins the SHA-256 of every manifest and
  the registry refuses altered manifests, so those fields change only with a new pack version. The
  authoritative disposition for all published material is `rights/inventory.json`.

## What publication does and does not grant

* The source repository is published under the licenses above. Dependencies are referenced, not
  redistributed; a binary distribution such as the Docker images must carry the third-party notices
  listed in `NOTICE` (including the LGPL, MPL-2.0 and CC BY 4.0 obligations of the packages named
  above).
* No rights are granted in the project name or the banner beyond their display as the project
  identity.
* Protected assets are not published by this repository, and publication does not approve a signing
  mechanism, general patch execution or an official release.
