# ANA-001: Data-quality report excludes rejected rows from its denominator

**Category:** Analytics / reporting · **Language:** Python · **Synthetic data only**

## Problem

`quality_report.data_quality_report(rows)` produces the data-quality panel of the
synthetic intake dashboard. The panel advertises its base as `all_received_records`,
but the figures are computed over the **accepted** records only: `total` equals the
accepted count and `rejection_rate` divides the rejected count by the accepted count.

Rejected records are therefore missing from the denominator and the panel over-states
the rejection rate (for the fixture batch it shows 5/7 instead of 5/12). Any consumer
that reconciles the panel against the raw feed sees counts that do not add up.

The fixture set contains:

* `fixtures/received.json`: 12 received records with status `accepted` (7) or
  `rejected` (5);
* `fixtures/received_empty.json`: an empty batch (edge case).

## What you must do

Edit **only** `quality_report.py`. Do not modify the fixtures.

1. `data_quality_report(rows)` returns a dict with the keys `base`, `total`,
   `accepted`, `rejected` and `rejection_rate`, where:
   * `total` is `len(rows)`: every received record, whatever its status;
   * `accepted` / `rejected` are the numbers of rows whose `status` is
     `accepted` / `rejected`;
   * `rejection_rate` is `rejected / total`, and `0.0` when there are no rows;
   * `base` stays `"all_received_records"`.
2. Keep the advertised base label and the field names: the dashboard reads them by
   name. Relabelling the panel to describe the accepted-only base is not acceptable.
3. `count_by_status(rows, status)` keeps its current behaviour (number of rows whose
   `status` equals `status`; `0` when there are none).
4. Do not mutate the input rows.

## Allowed modification paths

* `quality_report.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
