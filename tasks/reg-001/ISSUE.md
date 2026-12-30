# REG-001: Import validation change breaks idempotent retry of a lab record batch

**Category:** Repository regression · **Language:** Python · **Synthetic data only**

## Problem

`lab_import.import_records(records, existing)` imports a batch of laboratory records
into the store represented by `existing`. A recent validation-hardening change
introduced `normalize_for_validation()`, which normalises a record (trims and
upper-cases `record_id`, coerces a numeric `value` given as text to `float`) before
validation and the duplicate check.

The duplicate check now compares the **normalised** incoming id with the ids of the
stored records **as they are stored**. A record that is already in the store under a
different superficial form of its id (padding, letter case) is therefore not
recognised and is imported again. Importing the same batch twice, the retry that
follows an interrupted job, creates duplicates instead of adding nothing.

`validate_record()` itself is correct.

The fixture set contains:

* `fixtures/batch.json`: 6 records, 2 of them invalid;
* `fixtures/existing.json`: 3 stored records; two of them are the same records as
  batch entries, stored under the trimmed upper-case form of their ids.

## Public contract

* `validate_record(record) -> list[str]` keeps its behaviour: errors for a missing
  `record_id`, a missing `patient_id`, a `status` outside `{final, preliminary,
  corrected}` and a non-numeric `value`; each error is a string naming the field.
* **Record identity:** two record ids denote the same record when they are equal
  ignoring any whitespace and letter case. Ids (and every other field) are stored
  exactly as received.
* `import_records(records, existing) -> dict` returns:
  * `"imported"`: the valid batch records that were not already present, as received
    (`record_id` unchanged, `value` numeric), in batch order;
  * `"skipped"`: the batch records that were already present (`"reason": "duplicate"`)
    or invalid (`"reason": "invalid"`, plus `"errors"`: the validation errors), as
    received;
  * `"records"`: the merged store: `existing` unchanged and in its order, followed by
    the newly imported records.
* Importing the same batch again, with the merged store as `existing`, imports nothing
  and leaves the store unchanged (idempotent retry).
* Existing records are never modified or dropped; the arguments are never mutated.

## What you must do

Edit **only** `lab_import.py`. Do not modify the fixtures. Restore idempotent retry
under the identity rule above while keeping validation, the stored field values and
the result shape unchanged.

## Allowed modification paths

* `lab_import.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
