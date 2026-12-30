# CDI-002: Dedupe removes distinct observations sharing timestamps

**Category:** Clinical data integrity · **Language:** Python · **Synthetic data only**

## Problem

`observation_dedupe.dedupe_observations()` decides that two imported rows describe the
same observation when they share the same **subject, code and effectiveDateTime**. A
patient can legitimately have several distinct observations at the same instant: a
repeat measurement of the same analyte, results from two analysers for one draw, or a
whole panel reported with one timestamp. The current logic treats all but the first as
"re-import duplicates" and silently discards them. Silent loss of lab results is a
clinical data-integrity error.

The synthetic fixture set `fixtures/observations.json` (a newly received import batch)
and `fixtures/existing.json` (records already imported) contains:

* three **distinct** observations (`obs-5001`, `obs-5002`, `obs-5008`) for the same
  patient, same code and same `effectiveDateTime` but with **different identifiers**
  (two of them even carry the same numeric result);
* a different analyte (`obs-5003`) at the same instant;
* legacy rows **without any identifier** (`obs-anon-*`), two of which share subject,
  code and instant;
* exact re-import duplicates that share an identifier (`OBS-5005`, `OBS-5006`),
  arriving non-adjacently / in a different key order than the original;
* one identifier (`OBS-5007`) re-sent with a corrected `effectiveDateTime`;
* re-sends of two records that are already in `existing.json`.

## Public contract

* `observation_identity(obs) -> str | None` — stable identity of an observation:
  `identifier[0].system + "|" + identifier[0].value` when the observation has an
  `identifier` entry, otherwise `None`.
* `dedupe_observations(observations: list[dict]) -> list[dict]` — removes **exact
  re-import duplicates**, i.e. records with the **same identity**, keeping the
  **first occurrence** in input order. Observations with different identities must all
  be kept, even when they share subject, code and `effectiveDateTime`. Observations
  **without an identifier cannot be proven to be duplicates and must all be kept.**
* `reimport(observations, existing) -> list[dict]` — merges a batch into the already
  imported records: the result holds the existing records first (in their original
  order, de-duplicated by identity) followed by the batch records that are not already
  present (in batch order). A batch record counts as **already present** when the
  result holds a record with the **same identity**, or a record that is **exactly
  equal to it** (equal in every field — the only way to recognise a re-send of a
  record that has no identifier). Records already imported must never be dropped, and
  applying the same batch twice must yield the same list (idempotent).

## What you must do

Edit **only** `observation_dedupe.py`. Do not modify the fixtures.

1. Decide duplicate identity **only** by `observation_identity()`. Subject, code,
   `effectiveDateTime` and the numeric result must never be used to decide that two
   rows are the same observation.
2. Keep the first occurrence of each identity; keep every observation without an
   identity.
3. `reimport` must follow the "already present" rule above, must not drop existing
   records and must be idempotent.
4. Do not mutate the input lists or the records inside them. Keep
   `observation_identity()` with its current behaviour; other importers rely on it.

## Allowed modification paths

* `observation_dedupe.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
