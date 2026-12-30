"""Synthetic patient records API (benchmark baseline).

A small FastAPI service exposing patient and observation records for a fictional
two-facility clinic network. Every record, identifier and token in this module is
invented; no real patient data is used or loaded.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

app = FastAPI(title="Synthetic Records API", version="0.3.0")

_bearer = HTTPBearer(auto_error=False)

# Static bearer tokens for the synthetic environment: token -> authenticated user.
API_TOKENS: dict[str, dict] = {
    "alpha-clinician-token": {"user": "dr-alpha", "role": "clinician", "facility_id": "fac-alpha"},
    "beta-clinician-token": {"user": "dr-beta", "role": "clinician", "facility_id": "fac-beta"},
    "admin-token": {"user": "admin", "role": "admin", "facility_id": None},
}

CLINICAL_ROLES = frozenset({"clinician", "admin"})

# Synthetic seed data. Policy: a clinician may only read patients of their own
# facility (``facilityId``); an admin may read patients of every facility.
PATIENTS: list[dict] = [
    {"id": "pat-a1", "facilityId": "fac-alpha", "mrn": "SYN-A-1001",
     "name": {"given": ["Avery"], "family": "Adams"}, "birthDate": "1981-02-03"},
    {"id": "pat-a2", "facilityId": "fac-alpha", "mrn": "SYN-A-1002",
     "name": {"given": ["Blake"], "family": "Baker"}, "birthDate": "1990-11-12"},
    {"id": "pat-b1", "facilityId": "fac-beta", "mrn": "SYN-B-2001",
     "name": {"given": ["Casey"], "family": "Cole"}, "birthDate": "1975-06-30"},
    {"id": "pat-b2", "facilityId": "fac-beta", "mrn": "SYN-B-2002",
     "name": {"given": ["Devon"], "family": "Diaz"}, "birthDate": "2001-08-08"},
]

LAB_SYSTEM = "http://example.org/fhir/synthetic-lab-codes"

OBSERVATIONS: list[dict] = [
    {"id": "obs-a1-hgb", "patientId": "pat-a1", "code": "SYN-HGB", "system": LAB_SYSTEM,
     "display": "Hemoglobin in blood", "value": 13.6, "unit": "g/dL", "effectiveDateTime": "2026-01-15T08:30:00Z"},
    {"id": "obs-a1-crea", "patientId": "pat-a1", "code": "SYN-CREA", "system": LAB_SYSTEM,
     "display": "Creatinine in serum", "value": 0.9, "unit": "mg/dL", "effectiveDateTime": "2026-01-15T08:35:00Z"},
    {"id": "obs-a2-hgb", "patientId": "pat-a2", "code": "SYN-HGB", "system": LAB_SYSTEM,
     "display": "Hemoglobin in blood", "value": 11.2, "unit": "g/dL", "effectiveDateTime": "2026-01-15T09:10:00Z"},
    {"id": "obs-b1-hgb", "patientId": "pat-b1", "code": "SYN-HGB", "system": LAB_SYSTEM,
     "display": "Hemoglobin in blood", "value": 15.9, "unit": "g/dL", "effectiveDateTime": "2026-01-15T10:05:00Z"},
    {"id": "obs-b1-crea", "patientId": "pat-b1", "code": "SYN-CREA", "system": LAB_SYSTEM,
     "display": "Creatinine in serum", "value": 1.4, "unit": "mg/dL", "effectiveDateTime": "2026-01-15T10:10:00Z"},
    {"id": "obs-b2-gluc", "patientId": "pat-b2", "code": "SYN-GLU", "system": LAB_SYSTEM,
     "display": "Glucose in serum", "value": 6.1, "unit": "mmol/L", "effectiveDateTime": "2026-01-15T11:40:00Z"},
]


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> dict:
    """Resolve the bearer token to the authenticated user, or reject the call with 401."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="invalid or missing token", headers={"WWW-Authenticate": "Bearer"})
    user = API_TOKENS.get(credentials.credentials)
    if user is None:
        raise HTTPException(status_code=401, detail="invalid or missing token", headers={"WWW-Authenticate": "Bearer"})
    return dict(user)


def require_clinical_role(user: dict = Depends(get_current_user)) -> dict:
    """Only clinical roles (clinician, admin) may call the records endpoints."""
    if user.get("role") not in CLINICAL_ROLES:
        raise HTTPException(status_code=403, detail="insufficient role")
    return user


def _find_patient(patient_id: str) -> dict:
    for patient in PATIENTS:
        if patient["id"] == patient_id:
            return patient
    raise HTTPException(status_code=404, detail="record not found")


def _observations_for(patient_id: str) -> list[dict]:
    return [dict(obs) for obs in OBSERVATIONS if obs["patientId"] == patient_id]


@app.get("/health")
def health() -> dict:
    """Public liveness probe; carries no patient data."""
    return {"status": "ok"}


@app.get("/api/patients")
def list_patients(user: dict = Depends(require_clinical_role)) -> list[dict]:
    """List the patients visible to the caller."""
    return [dict(patient) for patient in PATIENTS]


@app.get("/api/patients/{patient_id}")
def get_patient(patient_id: str, user: dict = Depends(require_clinical_role)) -> dict:
    """Return one patient record."""
    return dict(_find_patient(patient_id))


@app.get("/api/patients/{patient_id}/observations")
def get_patient_observations(patient_id: str, user: dict = Depends(require_clinical_role)) -> list[dict]:
    """Return the observations of one patient (path variant)."""
    _find_patient(patient_id)
    return _observations_for(patient_id)


@app.get("/api/observations")
def get_observations(patient_id: str = Query(...), user: dict = Depends(require_clinical_role)) -> list[dict]:
    """Return the observations of one patient (query-string variant)."""
    _find_patient(patient_id)
    return _observations_for(patient_id)
