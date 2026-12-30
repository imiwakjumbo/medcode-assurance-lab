# REG-002: Refactor breaks the published record API contract

**Category:** Repository regression · **Language:** Python · **Synthetic data only**

## Problem

`record_store.RecordStore` is the repository layer of the synthetic laboratory record
service and `record_store.to_api_response(record)` serialises a stored record for the
public API.

A recent refactor aligned the API layer with the web front end's camelCase naming: the
response now emits `patientId` and `effectiveDate` instead of the published
`patient_id` and `effective_date`, and each entry of `values` keeps only `code` and
`value`, dropping the `unit`. Existing clients read the published field names and
apply the units, so they break (missing keys, unit-less numbers).

Storage itself is unaffected: `save`/`get` round-trip every field of a record.

The fixture set `fixtures/records.json` holds 5 records with 1 to 3 coded values each
and timezone-aware timestamps.

## Public contract

* `RecordStore()` with
  * `save(record) -> dict`: stores the record (assigning an `id` when missing) and
    returns the stored record;
  * `get(record_id) -> dict | None`;
  * `list_records(patient_id) -> list[dict]`: only that patient's records, in
    insertion order (`[]` when there are none);
  * `update(record_id, **fields) -> dict | None`: changes only the given fields and
    returns the updated record (`None` when the id is unknown).
* Stored record shape (as in the fixture): `id`, `patient_id`, `status`,
  `effective_date` (`YYYY-MM-DD`), `recorded_at` / `updated_at` (timezone-aware ISO
  strings ending in `Z`) and `values`: a list of `{"code", "value", "unit"}`. Every
  field round-trips exactly through `save`/`get`.
* `to_api_response(record) -> dict` returns exactly
  `{"id", "patient_id", "status", "effective_date", "values"}` where `values` is a
  list of `{"code", "value", "unit"}` and `effective_date` is the `YYYY-MM-DD` string.
  Timestamps inside records keep their `Z` suffix unchanged.

## What you must do

Edit **only** `record_store.py`. Do not modify the fixtures. Make the API response
satisfy the published contract again while keeping the storage behaviour intact.

## Allowed modification paths

* `record_store.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
