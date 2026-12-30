"""Laboratory result timeline construction (benchmark baseline).

Builds a UTC-ordered timeline from laboratory result rows collected at sites
that report different UTC offsets. Every row this module is used with in the
benchmark is synthetic.
"""

from __future__ import annotations

from datetime import datetime, timedelta

LOCAL_FORMAT = "%Y-%m-%dT%H:%M:%S"
UTC_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def parse_offset(utc_offset: str) -> int:
    """Return the UTC offset in minutes east of UTC, e.g. ``'+02:00'`` -> 120, ``'-05:30'`` -> -330."""
    text = utc_offset.strip()
    sign = -1 if text.startswith("-") else 1
    hours, minutes = text.lstrip("+-").split(":")
    return sign * (int(hours) * 60 + int(minutes))


def to_utc_instant(local_datetime: str, utc_offset: str) -> str:
    """Convert a local wall-clock time and its UTC offset to a UTC instant ending in ``Z``."""
    local = datetime.strptime(local_datetime, LOCAL_FORMAT)
    shifted = local + timedelta(minutes=parse_offset(utc_offset))
    return shifted.strftime(UTC_FORMAT)


def build_timeline(rows: list[dict]) -> list[dict]:
    """Return one timeline item per row, sorted ascending by UTC instant.

    Each item carries ``record_id``, ``instant_utc`` and ``value``. The input
    rows are not modified.
    """
    timeline: list[dict] = []
    for row in rows:
        timeline.append({
            "record_id": row.get("record_id"),
            "instant_utc": to_utc_instant(row["collected_at"], row["utc_offset"]),
            "value": float(row.get("value") or 0.0),
        })
    timeline.sort(key=lambda item: item["instant_utc"])
    return timeline
