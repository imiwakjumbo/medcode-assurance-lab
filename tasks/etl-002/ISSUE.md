# ETL-002: Lab ETL applies UTC offsets with the wrong sign and turns missing measurements into zero

**Category:** Laboratory ETL · **Language:** Python · **Synthetic data only**

## Problem

`result_timeline.build_timeline()` turns laboratory result rows into a timeline
ordered by the true UTC instant. Two defects corrupt it:

1. **Wrong offset sign.** `to_utc_instant()` *adds* the collection site's UTC
   offset instead of subtracting it, so a sample collected at
   `2026-01-15T14:30:00` at `+02:00` is placed at `16:30Z` instead of `12:30Z`.
   Results from different sites are misaligned by hours and the order of the
   timeline is wrong.
2. **Missing values become zero.** A measurement that is missing (`value` is `""`
   or `None`) is coerced with `float(value or 0.0)` and appears in the timeline as
   `0.0`, an invented measurement.

The synthetic fixture `fixtures/timeline_rows.json` holds rows collected at
`+00:00`, `+02:00`, `-05:30` and `+05:45` (a non-half-hour offset), some with
missing values, in no particular order.

## What you must do

Edit **only** `result_timeline.py`. Do not modify the fixtures.

1. Keep the public contract:
   * `to_utc_instant(local_datetime, utc_offset) -> str` takes an ISO-8601 local
     wall-clock time (`YYYY-MM-DDTHH:MM:SS`) and an offset (`±HH:MM`, for example
     `+02:00` or `-05:30`) and returns the UTC instant as `YYYY-MM-DDTHH:MM:SSZ`.
     The offset is subtracted from the local time: `2026-01-15T14:30:00` with
     `+02:00` is `2026-01-15T12:30:00Z`; `2026-01-15T00:15:00` with `+05:45` is
     `2026-01-14T18:30:00Z`.
   * `build_timeline(rows) -> list[dict]` takes rows with `record_id`,
     `collected_at`, `utc_offset` and `value`, and returns one item per row with
     exactly the keys `record_id`, `instant_utc` and `value`, sorted ascending by
     the true UTC instant (rows with the same instant keep their input order).
   * A missing measurement (`value` is `""` or `None`) stays `None` in the
     timeline; it is never converted to `0.0`. A reported number is returned as a
     float.
2. The input rows must not be mutated.
3. Keep `parse_offset(utc_offset) -> int` (minutes east of UTC, e.g. `'+02:00'`
   is `120` and `'-05:30'` is `-330`) with its current behaviour; other code
   imports it.

## Allowed modification paths

* `result_timeline.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure (manual arithmetic or the `datetime` timezone
facilities are both acceptable). The evaluator's tests are held independently and
are not available to the candidate workspace.
