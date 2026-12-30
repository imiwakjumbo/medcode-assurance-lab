# ETL-001: Lab ETL relabels unsupported units and applies the wrong g/dL to g/L factor

**Category:** Laboratory ETL · **Language:** Python · **Synthetic data only**

## Problem

`lab_etl.normalize_result()` normalises laboratory result rows to the canonical
unit of their analyte. It has two defects:

1. **Silent relabelling.** When the reported unit cannot be converted to the
   target unit (for example a result reported in `%`, in `U/L`, or a glucose in
   `umol/L`), the row still comes out with `status="ok"`, the value unchanged and
   `normalized_unit` set to the target unit. The number is thereby presented as if
   it had been measured in a unit it was never measured in.
2. **Wrong factor.** The conversion `g/dL -> g/L` multiplies by `0.1` instead of
   `10`, so every haemoglobin reported in `g/dL` is scaled down 100-fold relative
   to the truth.

The synthetic fixture `fixtures/results.json` contains, per analyte:

* rows in a **supported** unit (`hemoglobin` in `g/dL`, `creatinine` in `mg/dL`);
* an **identity** case (`glucose` already in `mmol/L`);
* **unsupported** cases: `hemoglobin` in `%`, `creatinine` in `U/L` and
  `glucose` in `umol/L`.

## What you must do

Edit **only** `lab_etl.py`. Do not modify the fixtures.

1. Keep the public contract of `normalize_result(row) -> dict`. The input row has
   `record_id`, `analyte`, `value` (a number) and `unit`. The function returns a
   **new** dictionary with
   `record_id`, `analyte`, `original_value`, `original_unit`, `normalized_value`,
   `normalized_unit`, `status` and `provenance`, where `provenance` is
   `{"original_unit": str, "conversion_applied": bool, "factor": float | None}`.
2. The target unit is `TARGET_UNITS[analyte]`
   (`hemoglobin -> g/L`, `creatinine -> mg/L`, `glucose -> mmol/L`). The only
   allowed conversions are `g/dL -> g/L` (x 10), `mg/dL -> mg/L` (x 10),
   `g/L -> g/dL` (x 0.1), `mg/L -> mg/dL` (x 0.1) and the identity case (the value
   is already in the target unit).
3. A convertible row gets `status="ok"`, `normalized_unit` = target unit,
   `normalized_value = original_value * factor`, and the provenance records
   `conversion_applied=True` with the factor that was applied. For the identity
   case: `conversion_applied=False` and `factor=1.0`.
4. A row whose unit is **not** convertible to the target unit gets
   `status="unsupported_unit"`, `normalized_value=None`, `normalized_unit=None`,
   and provenance `conversion_applied=False`, `factor=None`. `original_value` and
   `original_unit` always preserve what was reported. Never relabel a value into
   a unit it was not measured in.
5. The input row must not be mutated, and `is_convertible(unit, target)` must
   keep its current behaviour (True for the allowed pairs and for
   `unit == target`, otherwise False); other code imports it.

## Allowed modification paths

* `lab_etl.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure (branching logic, a conversion table or a step
pipeline are all acceptable). The evaluator's tests are held independently and
are not available to the candidate workspace.
