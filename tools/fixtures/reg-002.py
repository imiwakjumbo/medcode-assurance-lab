"""Fixtures for REG-002: laboratory records with coded values and timezone-aware timestamps."""


def generate(write, task_dir):
    def value(code, amount, unit):
        return {"code": code, "value": amount, "unit": unit}

    # 5 records with 1-3 values each. Codes belong to the fictional lab code system;
    # timestamps are timezone-aware ISO strings ending in Z.
    records = [
        {"id": "rec-1001", "patient_id": "pat-001", "status": "final", "effective_date": "2026-03-14",
         "recorded_at": "2026-03-14T09:30:00Z", "updated_at": "2026-03-14T10:05:00Z",
         "values": [value("SYN-HGB", 13.9, "g/dL"), value("SYN-HCT", 41.2, "%"), value("SYN-PLT", 256, "10*3/uL")]},
        {"id": "rec-1002", "patient_id": "pat-001", "status": "corrected", "effective_date": "2026-03-15",
         "recorded_at": "2026-03-15T08:00:00.123Z", "updated_at": "2026-03-15T11:45:30.5Z",
         "values": [value("SYN-GLU", 5.4, "mmol/L")]},
        {"id": "rec-1003", "patient_id": "pat-002", "status": "preliminary", "effective_date": "2026-03-15",
         "recorded_at": "2026-03-15T09:12:00Z", "updated_at": "2026-03-15T09:12:00Z",
         "values": [value("SYN-CREA", 0.98, "mg/dL"), value("SYN-UREA", 12.3, "mg/dL")]},
        {"id": "rec-1004", "patient_id": "pat-002", "status": "final", "effective_date": "2026-03-16",
         "recorded_at": "2026-03-16T14:20:00Z", "updated_at": "2026-03-16T16:00:00Z",
         "values": [value("SYN-NA", 139, "mmol/L"), value("SYN-K", 4.1, "mmol/L"),
                    value("SYN-CA", 0.30000000000000004, "mmol/L")]},
        {"id": "rec-1005", "patient_id": "pat-003", "status": "final", "effective_date": "2026-03-16",
         "recorded_at": "2026-03-16T07:05:00.250Z", "updated_at": "2026-03-16T07:05:00.250Z",
         "values": [value("SYN-BILI", 1.005, "mg/dL")]},
    ]
    assert len(records) == 5 and all(1 <= len(r["values"]) <= 3 for r in records)
    write("records.json", records)
