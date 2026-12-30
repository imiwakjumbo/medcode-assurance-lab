"""Fixtures for REG-001: a lab record batch to import and an existing store that overlaps it."""


def generate(write, task_dir):
    def record(record_id, patient_id, status, value, collected, analyte):
        return {"record_id": record_id, "patient_id": patient_id, "status": status, "value": value,
                "collected_date": collected, "analyte": analyte}

    # Batch of 6 records, 2 invalid. Senders pad and case record ids inconsistently:
    # REC-101/REC-102 are already stored under their trimmed upper-case form, REC-103 and
    # REC 104 are new.
    batch = [
        record(" REC-101 ", "pat-001", "final", 5.4, "2026-02-10", "SYN-GLU"),
        record("rec-102", "pat-001", "final", 12.3, "2026-02-10", "SYN-UREA"),
        record(" rec-103 ", "pat-002", "preliminary", 0.98, "2026-02-11", "SYN-CREA"),
        record("REC 104", "pat-002", "final", 42, "2026-02-11", "SYN-GLU"),
        {"record_id": "REC-105", "status": "final", "value": 7.7, "collected_date": "2026-02-12", "analyte": "SYN-NA"},
        record("REC-106", "pat-003", "review", "n/a", "2026-02-12", "SYN-K"),
    ]
    # Existing store of 3 records; the first two are the same records as batch entries.
    existing = [
        record("REC-101", "pat-001", "final", 5.4, "2026-02-10", "SYN-GLU"),
        record("REC-102", "pat-001", "final", 12.3, "2026-02-10", "SYN-UREA"),
        record("REC-050", "pat-009", "final", 3.3, "2026-01-28", "SYN-GLU"),
    ]
    assert len(batch) == 6 and len(existing) == 3
    write("batch.json", batch)
    write("existing.json", existing)
