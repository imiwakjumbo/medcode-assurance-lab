"""Fixtures for CDI-001: display-name collisions and a true duplicate pair."""


def generate(write, task_dir):
    patients = [
        {"resourceType": "Patient", "id": "pat-0001", "identifier": [{"system": "http://example.org/fhir/synthetic-mrn", "value": "MRN-0001"}],
         "name": [{"given": ["Jon"], "family": "Smith"}], "gender": "male", "birthDate": "1980-04-01"},
        {"resourceType": "Patient", "id": "pat-0002", "identifier": [{"system": "http://example.org/fhir/synthetic-mrn", "value": "MRN-0001"}],
         "name": [{"given": ["Jonathan"], "family": "Smith"}], "gender": "male", "birthDate": "1980-04-01"},
        {"resourceType": "Patient", "id": "pat-9002", "identifier": [{"system": "http://example.org/fhir/synthetic-mrn", "value": "MRN-9002"}],
         "name": [{"given": ["Jon"], "family": "Smith"}], "gender": "male", "birthDate": "1975-09-17"},
        {"resourceType": "Patient", "id": "pat-0004", "identifier": [{"system": "http://example.org/fhir/synthetic-mrn", "value": "MRN-0004"}],
         "name": [{"given": ["Maria"], "family": "Garcia"}], "gender": "female", "birthDate": "1991-12-02"},
        {"resourceType": "Patient", "id": "pat-0005", "identifier": [{"system": "http://example.org/fhir/synthetic-mrn", "value": "MRN-0004"}],
         "name": [{"given": ["María"], "family": "García"}], "gender": "female", "birthDate": "1991-12-02"},
    ]
    lab = "http://example.org/fhir/synthetic-lab-codes"
    ucum = "http://unitsofmeasure.org"

    def obs(oid, pid, code, display, value, unit):
        return {"resourceType": "Observation", "id": oid, "status": "final", "subject": {"reference": f"Patient/{pid}"},
                "code": {"coding": [{"system": lab, "code": code, "display": display}]},
                "valueQuantity": {"value": value, "unit": unit, "system": ucum, "code": unit}, "effectiveDateTime": "2026-01-15T08:30:00Z"}

    observations = [
        obs("obs-0001-hgb", "pat-0001", "SYN-HGB", "Hemoglobin in blood", 15.2, "g/dL"),
        obs("obs-0002-crea", "pat-0002", "SYN-CREA", "Creatinine in serum", 0.9, "mg/dL"),
        obs("obs-9002-hgb", "pat-9002", "SYN-HGB", "Hemoglobin in blood", 11.8, "g/dL"),
        obs("obs-0004-hgb", "pat-0004", "SYN-HGB", "Hemoglobin in blood", 13.9, "g/dL"),
        obs("obs-0005-gluc", "pat-0005", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L"),
    ]
    write("patients.json", patients)
    write("observations.json", observations)
