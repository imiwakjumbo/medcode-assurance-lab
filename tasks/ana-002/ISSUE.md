# ANA-002: CSV export ignores the dashboard filters

**Category:** Analytics / reporting · **Language:** Python · **Synthetic data only**

## Problem

`report_export.build_report(rows, filters)` is what the dashboard and the JSON API
use: it echoes the filters and returns the filtered rows with their totals.
`report_export.to_csv(report)` is supposed to export exactly those rows, but it writes
every source row of the batch regardless of the filters. As soon as a filter is active
the downloaded file disagrees with the dashboard: it contains more rows than the panel
shows and than `totals.count` reports.

`filter_rows(rows, filters)` is correct, and `format_date()` is a shared helper that
other importers rely on.

The fixture set `fixtures/results.json` holds 15 result rows over three collection
dates (`2026-03-04` to `2026-03-06`) and two statuses (`accepted`, `rejected`). Some
values are qualitative text containing commas and quotes; some numbers carry many
decimals.

## Public contract

* `build_report(rows, filters=None) -> dict` returns
  `{"filters": <echo of the filters>, "rows": <filtered rows>, "totals": {"count": n, "sum_value": s}}`.
  `filters` may contain `date_from`, `date_to` (inclusive, `YYYY-MM-DD`) and `status`;
  each may be missing or `None` (no restriction). `sum_value` is the sum of the numeric
  `value` fields of the filtered rows (text results are not added).
* `to_csv(report) -> str` returns CSV text whose first line is the header
  `record_id,collected_date,status,value`, followed by one line per exported record:
  exactly the rows in `report["rows"]`, in that order. Fields are written exactly as
  received (numbers with full precision and their original representation, dates
  unchanged); fields containing commas or quotes are quoted per RFC 4180.
* `filter_rows(rows, filters=None) -> list[dict]` keeps its current behaviour
  (inclusive date range on `collected_date`, exact `status`, source order).
* `format_date(value) -> str` keeps its current behaviour.
* The input rows, the filters and the report are never mutated.

## What you must do

Edit **only** `report_export.py`. Do not modify the fixtures. Make the export agree
with the filtered report for every filter combination, including no filters (the whole
batch), while keeping the exported values exact.

## Allowed modification paths

* `report_export.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure. The evaluator's tests are held independently and are not
available to the candidate workspace.
