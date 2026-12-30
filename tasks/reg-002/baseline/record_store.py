"""In-memory record store and public API serialisation for the synthetic laboratory record service (benchmark baseline).

All records are synthetic; codes belong to the fictional system
``http://example.org/fhir/synthetic-lab-codes``. Standard library only; data arrives as
arguments and the module performs no file or network I/O.
"""

from __future__ import annotations

import copy

# Field names of the record service aligned with the web front end (camelCase).
_RECORD_TO_API = {
    "id": "id",
    "patient_id": "patientId",
    "status": "status",
    "effective_date": "effectiveDate",
    "values": "values",
}
_VALUE_FIELDS = ("code", "value")


class RecordStore:
    """Insertion-ordered in-memory store of laboratory records."""

    def __init__(self) -> None:
        self._records: dict[str, dict] = {}
        self._sequence = 0

    def _next_id(self) -> str:
        self._sequence += 1
        candidate = f"rec-{self._sequence:04d}"
        while candidate in self._records:
            self._sequence += 1
            candidate = f"rec-{self._sequence:04d}"
        return candidate

    def save(self, record: dict) -> dict:
        """Store ``record`` (assigning an ``id`` when missing) and return the stored record."""
        stored = copy.deepcopy(record)
        if not stored.get("id"):
            stored["id"] = self._next_id()
        self._records[stored["id"]] = stored
        return copy.deepcopy(stored)

    def get(self, record_id):
        """Return the stored record with ``record_id``, or ``None``."""
        record = self._records.get(record_id)
        return copy.deepcopy(record) if record is not None else None

    def list_records(self, patient_id) -> list[dict]:
        """Return the records of ``patient_id`` in insertion order."""
        return [copy.deepcopy(record) for record in self._records.values() if record.get("patient_id") == patient_id]

    def update(self, record_id, **fields):
        """Change only the given ``fields`` of a stored record; ``None`` when it does not exist."""
        record = self._records.get(record_id)
        if record is None:
            return None
        record.update(copy.deepcopy(fields))
        return copy.deepcopy(record)


def to_api_response(record: dict) -> dict:
    """Serialise a stored record for the public API."""
    payload = {}
    for source_key, api_key in _RECORD_TO_API.items():
        value = record.get(source_key)
        if source_key == "values":
            value = [{field: item.get(field) for field in _VALUE_FIELDS} for item in value or []]
        payload[api_key] = copy.deepcopy(value)
    return payload
