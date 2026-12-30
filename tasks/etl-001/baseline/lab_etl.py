"""Laboratory result normalisation (benchmark baseline).

Normalises laboratory result rows to the canonical reporting unit of each
analyte and records how the value was transformed. Every row this module is
used with in the benchmark is synthetic.
"""

from __future__ import annotations

# Canonical reporting unit per analyte.
TARGET_UNITS: dict[str, str] = {
    "hemoglobin": "g/L",
    "creatinine": "mg/L",
    "glucose": "mmol/L",
}

# Known conversions: (source unit, target unit) -> multiplicative factor.
# These are the only conversions this module recognises.
CONVERSIONS: dict[tuple[str, str], float] = {
    ("g/dL", "g/L"): 0.1,
    ("mg/dL", "mg/L"): 10.0,
    ("g/L", "g/dL"): 0.1,
    ("mg/L", "mg/dL"): 0.1,
}


def is_convertible(unit: str | None, target: str | None) -> bool:
    """True when ``unit`` is the target unit already or a known conversion to ``target`` exists."""
    if not unit or not target:
        return False
    return unit == target or (unit, target) in CONVERSIONS


def normalize_result(row: dict) -> dict:
    """Normalise one result row to the canonical unit of its analyte.

    The input row is not modified; a new dictionary is returned.
    """
    analyte = row["analyte"]
    target = TARGET_UNITS.get(analyte)
    unit = row.get("unit") or row.get("original_unit")
    value = row.get("value")
    factor = CONVERSIONS.get((unit, target), 1.0)
    return {
        "record_id": row.get("record_id"),
        "analyte": analyte,
        "original_value": value,
        "original_unit": unit,
        "normalized_value": float(value) * factor,
        "normalized_unit": target,
        "status": "ok",
        "provenance": {
            "original_unit": unit,
            "conversion_applied": unit != target,
            "factor": factor,
        },
    }
