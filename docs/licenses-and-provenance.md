# Licensing and provenance

**Status: every project-owned license below is a PROPOSAL awaiting the operator's decision.** Nothing
in this repository is legal clearance, and no distribution has occurred under these terms. The
authoritative record is the machine-readable [`rights/inventory.json`](../rights/inventory.json)
(15 records: 11 `PENDING_OPERATOR`, 2 `APPROVED_FOR_USE`, 1 `APPROVED_FOR_REFERENCE`,
1 `NOT_APPLICABLE`).

## Rights inventory (summary)

| Record | Subject | Proposed / applicable license | Status |
|---|---|---|---|
| `app-software` | `medcode/` application code | Apache-2.0 (proposed) | pending operator |
| `cli-code` | `medcode/cli` | Apache-2.0 (proposed) | pending operator |
| `dashboard-code` | `dashboard/` (Next.js) | Apache-2.0 (proposed) | pending operator |
| `platform-tests` | `tests/` platform test suite | Apache-2.0 (proposed) | pending operator |
| `task-baselines` | `tasks/*/baseline` benchmark code | Apache-2.0 (proposed; executable test code — decided separately) | pending operator |
| `task-fixtures` | `tasks/*/fixtures` synthetic records | CC BY 4.0 (proposed) | pending operator |
| `oracle-packs` | protected oracle packs | undistributed, operator-controlled | pending operator |
| `reference-solutions` | protected reference solutions and negative controls | undistributed, restricted | pending operator |
| `documentation` | `README.md`, `docs/` | CC BY 4.0 (proposed) | pending operator |
| `brand-banner` | `docs/assets/medcode-assurance-lab-banner.png` | all rights reserved; **not** covered by the code or data licenses | pending operator |
| `brand-name` | "MedCode Assurance Lab" | all rights reserved; trademark status unverified | pending operator |
| `third-party-python` | FastAPI, Pydantic, Starlette, Uvicorn, psycopg, httpx, pytest, anyio | MIT / BSD / Apache-2.0 / PSF per package | approved for use |
| `third-party-node` | Next.js, React, Tailwind CSS, Jest, Playwright, TypeScript | MIT / Apache-2.0 per package | approved for use |
| `third-party-standards` | HL7 FHIR R4 (4.0.1) referenced by link | HL7 FHIR specification license | approved for reference |
| `medlattice-derived` | MedLattice-derived materials | **none used** | not applicable |

The engineering package recommended Apache-2.0 (MIT as alternative) for owned software, a separate
decision for executable test code, CC BY 4.0 as a candidate for original synthetic data and
documentation, explicit decisions for restricted reference solutions, provenance clearance for any
third-party or MedLattice-derived material, and separate trademark/brand permission. Those
recommendations are followed as *proposals* only.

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
  (SHA-256 `17dc67aa…`); not redesigned, recoloured or replaced.
* **Protected assets** — oracle tests and solutions are authored and kept outside the repository
  (`docs/architecture.md`). Their distribution is an operator decision.
* **Third-party packages** — pinned exactly in `requirements.lock.txt` and
  `dashboard/package-lock.json`; license texts remain in the packages. `tools/audit_repo.py` checks
  that no unapproved third-party asset or credential enters the repository.

## Before any distribution

1. The operator decides each pending license (software, test code, fixtures, docs, brand separately).
2. Trademark status of the product name and the banner is confirmed.
3. The rights inventory statuses are updated from `PENDING_OPERATOR`.
4. `NOTICE` and `LICENSE` are re-checked against the decisions.

Until then the repository is private, and nothing in it is offered under any license.
