# FHIR-002: Export alters numeric value or unit semantics

**Category:** FHIR R4 interoperability · **Language:** Python · **Synthetic data only**

## Problem

`fhir_export.export_observation()` flattens FHIR R4 Observations into export rows.
While doing so it **changes the clinical content**:

* `value` is rounded to two decimals. An instrument result such as `5.1234567891`
  becomes `5.12`, so downstream comparisons against the source no longer match.
* Units are passed through a small "normalisation" table. Any unit the table does not
  know (`%`, `U/L`, `10*3/uL`, ...) is silently replaced by the default `mg/dL` while
  the number is left untouched. An HbA1c of `6.5 %` or an ALT of `34.567 U/L` is
  exported as `mg/dL`: the unit semantics are altered and the row is clinically
  meaningless.

The synthetic fixture `fixtures/bundle.json` is a searchset Bundle containing
Observations with long decimal values in `mmol/L`, `g/dL`, `mg/dL`, `%`, `U/L` and
`10*3/uL`, one Observation without a `valueQuantity`, and non-Observation entries
(a Patient and a DiagnosticReport) in between.

## Public contract

* `export_observation(obs: dict) -> dict` with exactly the keys
  `id, subject, code, effective, value, unit, system, ucum_code`, where
  * `id` is `obs.id`, `subject` is `obs.subject.reference`, `code` is
    `obs.code.coding[0].code`, `effective` is `obs.effectiveDateTime`;
  * `value` is the **exact** `valueQuantity.value` (no rounding, no unit conversion);
  * `unit`, `system` and `ucum_code` are the **exact** source strings
    `valueQuantity.unit`, `valueQuantity.system` and `valueQuantity.code`;
  * an Observation without `valueQuantity` exports `value=None` and
    `unit=system=ucum_code=None` (never `0`, never a default unit).
* `export_bundle(bundle: dict) -> list[dict]` exports every entry whose resource is an
  Observation, in entry order, skipping other resource types.
* `quantity_signature(q: dict) -> str` keeps its current behaviour: it returns
  `str(value)|str(unit)|str(system)|str(code)` of the given Quantity.

## What you must do

Edit **only** `fhir_export.py`. Do not modify the fixtures.

1. Pass the numeric value and the unit, UCUM code and unit system through unchanged.
   Do not round, convert, normalise or default units.
2. Observations without a `valueQuantity` export `None` for value and unit fields.
3. Do not mutate the input records. Keep `quantity_signature()` as it is; change
   detection relies on it.

## Allowed modification paths

* `fhir_export.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
