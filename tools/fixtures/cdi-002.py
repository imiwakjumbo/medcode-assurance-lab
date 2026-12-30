"""Fixtures for CDI-002: a re-import batch with same-instant collisions, exact duplicates and anonymous rows."""

from _shared import observation


def _reordered(rec):
    """Same record serialised with a different key order, as another feeder system would emit it."""
    return {key: rec[key] for key in reversed(list(rec))}


def generate(write, task_dir):
    same_instant = "2026-02-10T07:00:00Z"
    batch = [
        # Re-imported copy of OBS-5005 arrives before the original (row 6).
        observation("obs-5005-reimport", "pat-3003", "SYN-K", "Potassium in serum", 4.1, "mmol/L",
                    effective="2026-02-12T08:00:00Z", identifier="OBS-5005"),
        # Two DISTINCT repeat measurements of the same analyte for the same patient at the same instant.
        observation("obs-5001", "pat-1001", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L",
                    effective=same_instant, identifier="OBS-5001"),
        observation("obs-5002", "pat-1001", "SYN-GLU", "Glucose in serum", 5.4, "mmol/L",
                    effective=same_instant, identifier="OBS-5002"),
        # A different analyte at the same instant.
        observation("obs-5003", "pat-1001", "SYN-CREA", "Creatinine in serum", 78.0, "umol/L",
                    effective=same_instant, identifier="OBS-5003"),
        # Legacy rows without identifiers; they cannot be proven to be duplicates.
        observation("obs-anon-1", "pat-2002", "SYN-GLU", "Glucose in serum", 4.9, "mmol/L",
                    effective="2026-02-11T09:15:00Z"),
        observation("obs-anon-2", "pat-2002", "SYN-GLU", "Glucose in serum", 5.0, "mmol/L",
                    effective="2026-02-11T09:15:00Z"),
        # Original of row 0.
        observation("obs-5005", "pat-3003", "SYN-K", "Potassium in serum", 4.1, "mmol/L",
                    effective="2026-02-12T08:00:00Z", identifier="OBS-5005"),
        # Adjacent exact duplicate; the re-import copy has a different key order.
        observation("obs-5006", "pat-3003", "SYN-CA", "Calcium in serum", 2.3, "mmol/L",
                    effective="2026-02-12T08:00:00Z", identifier="OBS-5006"),
        _reordered(observation("obs-5006-reimport", "pat-3003", "SYN-CA", "Calcium in serum", 2.3, "mmol/L",
                               effective="2026-02-12T08:00:00Z", identifier="OBS-5006")),
        observation("obs-5004", "pat-1001", "SYN-HGB", "Hemoglobin in blood", 13.9, "g/dL",
                    effective="2026-02-10T07:05:00Z", identifier="OBS-5004"),
        observation("obs-anon-3", "pat-2002", "SYN-HGB", "Hemoglobin in blood", 12.1, "g/dL",
                    effective="2026-02-11T10:00:00Z"),
        # Same identifier re-sent with a corrected effectiveDateTime.
        observation("obs-5007", "pat-3003", "SYN-NA", "Sodium in serum", 139.0, "mmol/L",
                    effective="2026-02-12T08:00:00Z", identifier="OBS-5007"),
        observation("obs-5007-corrected", "pat-3003", "SYN-NA", "Sodium in serum", 139.0, "mmol/L",
                    effective="2026-02-12T08:30:00Z", identifier="OBS-5007"),
        # A third distinct repeat measurement whose result happens to equal OBS-5001.
        observation("obs-5008", "pat-1001", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L",
                    effective=same_instant, identifier="OBS-5008"),
        # Re-sends of records that are already imported (see existing.json).
        observation("obs-9001-reimport", "pat-1001", "SYN-HGB", "Hemoglobin in blood", 13.5, "g/dL",
                    effective="2026-02-03T07:05:00Z", identifier="OBS-9001"),
        observation("obs-9004-reimport", "pat-3003", "SYN-K", "Potassium in serum", 4.0, "mmol/L",
                    effective="2026-02-05T08:00:00Z", identifier="OBS-9004"),
    ]
    existing = [
        observation("obs-9001", "pat-1001", "SYN-HGB", "Hemoglobin in blood", 13.5, "g/dL",
                    effective="2026-02-03T07:05:00Z", identifier="OBS-9001"),
        observation("obs-9002", "pat-1001", "SYN-GLU", "Glucose in serum", 5.1, "mmol/L",
                    effective="2026-02-03T07:00:00Z", identifier="OBS-9002"),
        observation("obs-9003", "pat-1001", "SYN-GLU", "Glucose in serum", 5.2, "mmol/L",
                    effective="2026-02-03T07:00:00Z", identifier="OBS-9003"),
        observation("obs-9004", "pat-3003", "SYN-K", "Potassium in serum", 4.0, "mmol/L",
                    effective="2026-02-05T08:00:00Z", identifier="OBS-9004"),
    ]
    write("observations.json", batch)
    write("existing.json", existing)
