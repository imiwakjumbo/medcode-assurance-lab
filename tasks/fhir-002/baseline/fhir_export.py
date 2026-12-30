"""Flat export of synthetic FHIR R4 Observations (benchmark baseline).

This module is part of a healthcare interoperability benchmark task. All records it
operates on are synthetic.
"""

from __future__ import annotations

# Units the export layer knows about; anything else is reported with DEFAULT_UNIT.
KNOWN_UNITS = ("g/dL", "mg/dL", "mmol/L")
DEFAULT_UNIT = "mg/dL"


def quantity_signature(q: dict) -> str:
    """Return a stable ``value|unit|system|code`` signature of a Quantity (used for change detection)."""
    return "|".join(str(q.get(part)) for part in ("value", "unit", "system", "code"))


def _normalise_unit(unit):
    return unit if unit in KNOWN_UNITS else DEFAULT_UNIT


def export_observation(obs: dict) -> dict:
    """Flatten one Observation into an export row."""
    quantity = obs.get("valueQuantity") or {}
    coding = ((obs.get("code") or {}).get("coding") or [{}])[0]
    if quantity:
        value = round(float(quantity.get("value")), 2)
        unit = _normalise_unit(quantity.get("unit"))
        ucum_code = _normalise_unit(quantity.get("code"))
        system = quantity.get("system")
    else:
        value = unit = ucum_code = system = None
    return {
        "id": obs.get("id"),
        "subject": (obs.get("subject") or {}).get("reference"),
        "code": coding.get("code"),
        "effective": obs.get("effectiveDateTime"),
        "value": value,
        "unit": unit,
        "ucum_code": ucum_code,
        "system": system,
    }


def export_bundle(bundle: dict) -> list[dict]:
    """Export every Observation of a Bundle, in entry order."""
    rows: list[dict] = []
    for entry in bundle.get("entry") or []:
        resource = (entry or {}).get("resource") or {}
        if resource.get("resourceType") == "Observation":
            rows.append(export_observation(resource))
    return rows
