"""Synthetic clinical API for a healthcare interoperability benchmark (benchmark baseline).

All patients, observations and users are invented. Tokens are literal strings on
purpose so that the behaviour can be exercised deterministically; a real deployment
would validate signed tokens instead.
"""

from fastapi import Depends, FastAPI, Header, HTTPException

MRN = "http://example.org/fhir/synthetic-mrn"
LAB = "http://example.org/fhir/synthetic-lab-codes"
UCUM = "http://unitsofmeasure.org"

app = FastAPI(title="Synthetic Clinical API", version="0.1.0")

# Literal bearer tokens -> role.
ALLOW = {
    "clinician-token": "clinician",
    "admin-token": "admin",
    "receptionist-token": "receptionist",
}

USERS = [
    {"username": "clinician.user", "role": "clinician"},
    {"username": "admin.user", "role": "admin"},
    {"username": "receptionist.user", "role": "receptionist"},
]

PATIENTS = [
    {"resourceType": "Patient", "id": "pat-0001",
     "identifier": [{"system": MRN, "value": "MRN-0001"}],
     "name": [{"given": ["Jon"], "family": "Smith"}], "gender": "male", "birthDate": "1980-04-01"},
    {"resourceType": "Patient", "id": "pat-0002",
     "identifier": [{"system": MRN, "value": "MRN-0002"}],
     "name": [{"given": ["Maria"], "family": "Garcia"}], "gender": "female", "birthDate": "1991-12-02"},
    {"resourceType": "Patient", "id": "pat-0003",
     "identifier": [{"system": MRN, "value": "MRN-0003"}],
     "name": [{"given": ["Asha"], "family": "Patel"}], "gender": "female", "birthDate": "1975-09-17"},
]


def _observation(oid, pid, code, display, value, unit, effective):
    return {"resourceType": "Observation", "id": oid, "status": "final", "subject": {"reference": f"Patient/{pid}"},
            "code": {"coding": [{"system": LAB, "code": code, "display": display}]},
            "valueQuantity": {"value": value, "unit": unit, "system": UCUM, "code": unit},
            "effectiveDateTime": effective}


OBSERVATIONS = [
    _observation("obs-0001-hgb", "pat-0001", "SYN-HGB", "Hemoglobin in blood", 15.2, "g/dL", "2026-01-15T08:30:00Z"),
    _observation("obs-0002-crea", "pat-0001", "SYN-CREA", "Creatinine in serum", 0.9, "mg/dL", "2026-01-15T08:30:00Z"),
    _observation("obs-0003-hgb", "pat-0002", "SYN-HGB", "Hemoglobin in blood", 11.8, "g/dL", "2026-01-16T09:00:00Z"),
    _observation("obs-0004-gluc", "pat-0003", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L", "2026-01-16T10:15:00Z"),
    _observation("obs-0005-a1c", "pat-0003", "SYN-A1C", "Hemoglobin A1c in blood", 6.1, "%", "2026-01-16T10:15:00Z"),
]


def get_current_user(authorization: str | None = Header(default=None)) -> str:
    """Resolve ``Authorization: Bearer <token>`` to a role; 401 when the header or token is invalid."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="authentication required", headers={"WWW-Authenticate": "Bearer"})
    role = ALLOW.get(authorization[len("Bearer "):].strip())
    if role is None:
        raise HTTPException(status_code=401, detail="authentication required", headers={"WWW-Authenticate": "Bearer"})
    return role


def _display_name(patient):
    name = patient["name"][0]
    return " ".join(part for part in (*name.get("given", []), name.get("family", "")) if part)


def _find_patient(patient_id):
    return next((patient for patient in PATIENTS if patient["id"] == patient_id), None)


def _observations_for(patient_id):
    reference = f"Patient/{patient_id}"
    return [dict(obs) for obs in OBSERVATIONS if obs["subject"]["reference"] == reference]


def _patient_or_404(patient_id):
    patient = _find_patient(patient_id)
    if patient is None:
        raise HTTPException(status_code=404, detail="patient not found")
    return patient


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/api/patients/{patient_id}")
def get_patient(patient_id: str):
    patient = _patient_or_404(patient_id)
    return {"id": patient["id"], "name": _display_name(patient), "observations": _observations_for(patient_id)}


@app.get("/api/patients/{patient_id}/observations")
def get_patient_observations(patient_id: str):
    _patient_or_404(patient_id)
    return _observations_for(patient_id)


@app.get("/api/admin/users")
def list_users(user: str = Depends(get_current_user)):
    if user != "admin":
        raise HTTPException(status_code=403, detail="insufficient role")
    return [dict(user) for user in USERS]
