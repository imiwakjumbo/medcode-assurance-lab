"""Laboratory record import with validation and idempotent retry (benchmark baseline).

All records are synthetic; standard library only. Data arrives as arguments and the
module performs no file or network I/O.
"""

from __future__ import annotations

VALID_STATUSES = ("final", "preliminary", "corrected")
DUPLICATE = "duplicate"
INVALID = "invalid"


def normalize_for_validation(record: dict) -> dict:
    """Normalise ``record`` in place for validation and return it.

    Added by the validation-hardening change: the record id is trimmed and upper-cased
    and a numeric ``value`` given as text is coerced to ``float``, so that validation
    sees a canonical form.
    """
    record_id = record.get("record_id")
    if isinstance(record_id, str):
        record["record_id"] = record_id.strip().upper()
    value = record.get("value")
    if isinstance(value, str):
        try:
            record["value"] = float(value)
        except ValueError:
            pass
    return record


def validate_record(record: dict) -> list[str]:
    """Return the validation errors of ``record``; an empty list means it is importable.

    Each error is a string naming the offending field: a missing ``record_id`` or
    ``patient_id``, a ``status`` outside ``VALID_STATUSES`` or a non-numeric ``value``.
    """
    errors = []
    if not record.get("record_id"):
        errors.append("record_id is required")
    if not record.get("patient_id"):
        errors.append("patient_id is required")
    if record.get("status") not in VALID_STATUSES:
        errors.append("status must be one of: " + ", ".join(VALID_STATUSES))
    value = record.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append("value must be numeric")
    return errors


def import_records(records: list[dict], existing: list[dict]) -> dict:
    """Import a batch of records into the store represented by ``existing``.

    Returns ``{"imported": [...], "skipped": [...], "records": [...]}``: the records
    added to the store, the batch records that were skipped (each with a ``reason`` of
    ``duplicate`` or ``invalid``; invalid ones also carry their validation ``errors``)
    and the merged store (``existing`` unchanged, then the newly imported records).

    A record is skipped as a duplicate when a record with the same ``record_id`` is
    already present, so importing the same batch again adds nothing.
    """
    known_ids = {row.get("record_id") for row in existing}
    imported: list[dict] = []
    skipped: list[dict] = []
    for record in records:
        candidate = normalize_for_validation(dict(record))
        errors = validate_record(candidate)
        if errors:
            skipped.append({**record, "reason": INVALID, "errors": errors})
            continue
        if candidate["record_id"] in known_ids:
            skipped.append({**record, "reason": DUPLICATE})
            continue
        known_ids.add(candidate["record_id"])
        imported.append(dict(record))
    store = [dict(row) for row in existing] + imported
    return {"imported": imported, "skipped": skipped, "records": store}
