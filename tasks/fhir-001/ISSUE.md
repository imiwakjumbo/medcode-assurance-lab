# FHIR-001: DiagnosticReport references a missing Observation in a self-contained collection Bundle

**Category:** FHIR R4 interoperability · **Language:** Python · **Synthetic data only**

## Problem

`bundle_validator.validate_bundle()` only checks that a Bundle and its entries carry
the required structural elements. It never checks whether the references inside the
Bundle can be resolved. A collection Bundle that declares itself **self-contained**
(that is the meaning of `Bundle.type = "collection"` for this interface) can therefore
carry a `DiagnosticReport` whose `result[]` points at an `Observation` that is **not
in the Bundle**. A consumer that trusts the declaration renders a report with missing
results, or silently drops them.

**Important:** FHIR permits several reference mechanisms, and external references are
not generically invalid. This task's contract mandates local resolution **only for
collection Bundles**, which are declared self-contained. Other Bundle types (for
example `document` or `transaction`) may legitimately reference resources held on
another server, and must not be flagged merely for that.

The synthetic fixture set in `fixtures/` contains:

* `collection_valid.json` — a self-contained collection in which every reference
  resolves (relative `Type/id` references);
* `collection_unresolved.json` — a collection whose report references
  `Observation/obs-missing`, whose second report and one Observation reference an
  absent patient;
* `document_external.json` — a `document` Bundle referencing
  `https://example.org/fhir/Observation/xyz` and an external patient;
* `collection_fullurl.json` — a collection whose references are the entries'
  `fullUrl` values.

## Public contract

* `validate_bundle(bundle: dict) -> list[dict]` — returns a list of issue dicts with
  exactly the keys `severity` (`"error"`), `code` (non-empty string), `diagnostics`
  (non-empty, human-readable text) and `expression` (list with one path string). An
  empty list means the Bundle is valid.
* Structural checks (already working, keep them): a Bundle without `resourceType`
  yields an error with expression `Bundle`; without `type`, `Bundle.type`; an entry
  whose resource lacks `resourceType` yields `Bundle.entry[i].resource`; an entry
  whose resource lacks `id` yields `Bundle.entry[i].resource.id`.
* For a Bundle whose `type` is `"collection"`: every reference in
  `DiagnosticReport.result[*].reference`, `DiagnosticReport.subject.reference` and
  `Observation.subject.reference` **must resolve to an entry of the Bundle**, either
  by matching an entry `fullUrl` **exactly**, or by being a relative reference
  `Type/id` that matches an entry resource with that `resourceType` and `id`. Every
  reference that does not resolve yields **one error issue** whose `expression` is the
  path of the offending reference: `Bundle.entry[i].resource.result[j].reference`,
  `Bundle.entry[i].resource.subject.reference`.
* For **any other Bundle type**, an unresolved reference is **not** an error.
* `reference_target(reference) -> tuple[str, str] | None` — returns
  `(resourceType, id)` for a plain relative reference `Type/id`; returns `None` for
  absolute URLs, empty values and anything that is not a plain relative reference
  (for example `Observation/obs-1/_history/2`). Keep this behaviour; linkers rely on
  it.

## What you must do

Edit **only** `bundle_validator.py`. Do not modify the fixtures.

1. Implement local reference resolution for collection Bundles as specified above.
2. Emit one error per unresolved reference, pointing at the offending reference path.
3. Do not flag non-collection Bundles for external references.
4. Keep the structural checks and `reference_target()` exactly as they are.

## Allowed modification paths

* `bundle_validator.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
