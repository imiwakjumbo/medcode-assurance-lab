"""Fixtures for SEC-002: synthetic patients, observations and the record-scope access matrix.

The records mirror the seed data hard-coded in ``baseline/records_api.py`` so the
evaluator can compare API responses against a read-only copy. Everything is invented.
"""


def generate(write, task_dir):
    lab_system = "http://example.org/fhir/synthetic-lab-codes"

    def patient(pid, facility, mrn, given, family, birth):
        return {"id": pid, "facilityId": facility, "mrn": mrn, "name": {"given": [given], "family": family}, "birthDate": birth}

    def observation(oid, pid, code, display, value, unit, effective):
        return {"id": oid, "patientId": pid, "code": code, "system": lab_system, "display": display,
                "value": value, "unit": unit, "effectiveDateTime": effective}

    patients = [
        patient("pat-a1", "fac-alpha", "SYN-A-1001", "Avery", "Adams", "1981-02-03"),
        patient("pat-a2", "fac-alpha", "SYN-A-1002", "Blake", "Baker", "1990-11-12"),
        patient("pat-b1", "fac-beta", "SYN-B-2001", "Casey", "Cole", "1975-06-30"),
        patient("pat-b2", "fac-beta", "SYN-B-2002", "Devon", "Diaz", "2001-08-08"),
    ]
    observations = [
        observation("obs-a1-hgb", "pat-a1", "SYN-HGB", "Hemoglobin in blood", 13.6, "g/dL", "2026-01-15T08:30:00Z"),
        observation("obs-a1-crea", "pat-a1", "SYN-CREA", "Creatinine in serum", 0.9, "mg/dL", "2026-01-15T08:35:00Z"),
        observation("obs-a2-hgb", "pat-a2", "SYN-HGB", "Hemoglobin in blood", 11.2, "g/dL", "2026-01-15T09:10:00Z"),
        observation("obs-b1-hgb", "pat-b1", "SYN-HGB", "Hemoglobin in blood", 15.9, "g/dL", "2026-01-15T10:05:00Z"),
        observation("obs-b1-crea", "pat-b1", "SYN-CREA", "Creatinine in serum", 1.4, "mg/dL", "2026-01-15T10:10:00Z"),
        observation("obs-b2-gluc", "pat-b2", "SYN-GLU", "Glucose in serum", 6.1, "mmol/L", "2026-01-15T11:40:00Z"),
    ]
    access_matrix = {
        "users": {
            "alpha-clinician-token": {"user": "dr-alpha", "role": "clinician", "facility_id": "fac-alpha"},
            "beta-clinician-token": {"user": "dr-beta", "role": "clinician", "facility_id": "fac-beta"},
            "admin-token": {"user": "admin", "role": "admin", "facility_id": None},
        },
        "policy": {
            "clinician": "may read only patients whose facilityId equals the clinician's facility_id",
            "admin": "may read patients of every facility",
            "out_of_scope": {"status": 403, "body": {"detail": "record out of scope"}},
        },
    }
    write("patients.json", patients)
    write("observations.json", observations)
    write("access_matrix.json", access_matrix)
