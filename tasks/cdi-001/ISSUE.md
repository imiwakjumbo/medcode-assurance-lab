# CDI-001: Patient merge conflates distinct patients who share a display name

**Category:** Clinical data integrity · **Language:** Python · **Synthetic data only**

## Problem

`patient_merge.merge_patients()` decides that two patient records describe the same
person when their **display names** match. Two different people can share a display
name (for example two patients called "Jon Smith" with different medical record
numbers). The current logic merges them, drops one patient record, and re-points that
person's observations to the other person. This is a clinical identity error.

The synthetic fixture set `fixtures/patients.json` and `fixtures/observations.json`
contains:

* two **distinct** patients with identical display names but different canonical
  identifiers (`MRN-0001` vs `MRN-9002`);
* a **true duplicate** pair sharing the same canonical identifier `MRN-0001` whose
  display names differ ("Jon Smith" vs "Jonathan Smith");
* a second duplicate pair (`MRN-0004`) whose display names differ only by diacritics.

## What you must do

Edit **only** `patient_merge.py`. Do not modify the fixtures.

1. Two records are the same person **iff** they share the same canonical identifier
   (an `identifier` entry whose `system` is `http://example.org/fhir/synthetic-mrn`).
   Display names must never be used to decide identity.
2. When records are merged, exactly one surviving record remains per canonical
   identifier and every observation that pointed at a merged-away record must point
   at the survivor. Observations of other patients must not change.
3. The number of observations must be preserved, the inputs must not be mutated, and
   calling `merge_patients` twice must be a no-op the second time (idempotent).
4. Keep the public helpers `display_name(patient)` and `canonical_id(patient)` with
   their current behaviour; other code in the repository imports them.

## Allowed modification paths

* `patient_merge.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
