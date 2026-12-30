"""Filtered result reporting and CSV export for the synthetic laboratory dashboard (benchmark baseline).

All records are synthetic; standard library only. Data arrives as arguments and the
module performs no file or network I/O.
"""

from __future__ import annotations

CSV_HEADER = ("record_id", "collected_date", "status", "value")
VALID_STATUSES = ("accepted", "rejected")


def format_date(value) -> str:
    """Return ``value`` as an ISO ``YYYY-MM-DD`` string.

    Strings (the storage format) are returned unchanged; ``date`` and ``datetime``
    objects are formatted.
    """
    if isinstance(value, str):
        return value
    return f"{value.year:04d}-{value.month:02d}-{value.day:02d}"


def filter_rows(rows: list[dict], filters: dict | None = None) -> list[dict]:
    """Return the rows that satisfy every given filter, in source order.

    ``filters`` may contain ``date_from``, ``date_to`` (inclusive, ISO dates) and
    ``status``; a missing or ``None`` filter imposes no restriction.
    """
    filters = filters or {}
    date_from, date_to, status = filters.get("date_from"), filters.get("date_to"), filters.get("status")
    selected = []
    for row in rows:
        collected = format_date(row.get("collected_date"))
        if date_from is not None and collected < date_from:
            continue
        if date_to is not None and collected > date_to:
            continue
        if status is not None and row.get("status") != status:
            continue
        selected.append(row)
    return selected


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def build_report(rows: list[dict], filters: dict | None = None) -> dict:
    """Build the dashboard report for ``rows`` under ``filters``.

    Returns the filter echo, the filtered rows and their totals: ``count`` and
    ``sum_value`` (the sum of the numeric ``value`` fields; text results are not added).
    """
    selected = filter_rows(rows, filters)
    report = {
        "filters": dict(filters or {}),
        "rows": [dict(row) for row in selected],
        "totals": {
            "count": len(selected),
            "sum_value": sum(row["value"] for row in selected if _is_number(row.get("value"))),
        },
        # The full source batch is kept on the report so that an export can be
        # produced later without re-reading the feed.
        "all_rows": [dict(row) for row in rows],
    }
    return report


def _csv_field(value) -> str:
    """Render one CSV field exactly as received (no rounding or reformatting)."""
    if value is None:
        return ""
    text = value if isinstance(value, str) else repr(value)
    if any(ch in text for ch in ',"\r\n'):
        text = '"' + text.replace('"', '""') + '"'
    return text


def to_csv(report: dict) -> str:
    """Export a report to CSV with the header ``record_id,collected_date,status,value``.

    One line per exported record; RFC 4180 quoting for fields containing commas or
    quotes.
    """
    lines = [",".join(CSV_HEADER)]
    for row in report.get("all_rows", []):
        lines.append(",".join(_csv_field(row.get(column)) for column in CSV_HEADER))
    return "\n".join(lines) + "\n"
