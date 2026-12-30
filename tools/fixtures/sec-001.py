"""Fixtures for SEC-001: the synthetic patient, observation and user directory served by the clinical API."""

from _shared import observation, patient


def generate(write, task_dir):
    patients = [
        patient("pat-0001", "Jon", "Smith", "MRN-0001", gender="male", birth="1980-04-01"),
        patient("pat-0002", "Maria", "Garcia", "MRN-0002", birth="1991-12-02"),
        patient("pat-0003", "Asha", "Patel", "MRN-0003", birth="1975-09-17"),
    ]
    observations = [
        observation("obs-0001-hgb", "pat-0001", "SYN-HGB", "Hemoglobin in blood", 15.2, "g/dL", effective="2026-01-15T08:30:00Z"),
        observation("obs-0002-crea", "pat-0001", "SYN-CREA", "Creatinine in serum", 0.9, "mg/dL", effective="2026-01-15T08:30:00Z"),
        observation("obs-0003-hgb", "pat-0002", "SYN-HGB", "Hemoglobin in blood", 11.8, "g/dL", effective="2026-01-16T09:00:00Z"),
        observation("obs-0004-gluc", "pat-0003", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L", effective="2026-01-16T10:15:00Z"),
        observation("obs-0005-a1c", "pat-0003", "SYN-A1C", "Hemoglobin A1c in blood", 6.1, "%", effective="2026-01-16T10:15:00Z"),
    ]
    users = [
        {"username": "clinician.user", "role": "clinician"},
        {"username": "admin.user", "role": "admin"},
        {"username": "receptionist.user", "role": "receptionist"},
    ]
    write("api_dataset.json", {"patients": patients, "observations": observations, "users": users})
