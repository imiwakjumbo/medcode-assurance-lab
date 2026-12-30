"""Fixtures for ETL-002: laboratory result rows collected across several UTC offsets.

The rows are deliberately unsorted and include missing measurements ("" and None).
Every row is invented.
"""


def generate(write, task_dir):
    rows = [
        {"record_id": "res-06", "collected_at": "2026-01-15T16:00:00", "utc_offset": "+02:00", "value": 5.1},
        {"record_id": "res-02", "collected_at": "2026-01-15T09:15:00", "utc_offset": "+00:00", "value": 6.2},
        {"record_id": "res-08", "collected_at": "2026-01-15T19:30:00", "utc_offset": "+05:45", "value": 5.8},
        {"record_id": "res-01", "collected_at": "2026-01-15T14:30:00", "utc_offset": "+02:00", "value": 5.4},
        {"record_id": "res-05", "collected_at": "2026-01-15T07:45:00", "utc_offset": "-05:30", "value": None},
        {"record_id": "res-04", "collected_at": "2026-01-15T18:05:00", "utc_offset": "+05:45", "value": 4.9},
        {"record_id": "res-03", "collected_at": "2026-01-15T08:00:00", "utc_offset": "-05:30", "value": ""},
        {"record_id": "res-07", "collected_at": "2026-01-15T11:30:00", "utc_offset": "+00:00", "value": ""},
    ]
    write("timeline_rows.json", rows)
