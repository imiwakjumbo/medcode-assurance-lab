"""Shared synthetic FHIR R4 (4.0.1 subset) record builders used by fixture generators.

All identifiers, names, values and dates are invented. Codes use a fictional system.
"""

MRN = "http://example.org/fhir/synthetic-mrn"
LAB = "http://example.org/fhir/synthetic-lab-codes"
UCUM = "http://unitsofmeasure.org"
FACILITY = "http://example.org/fhir/synthetic-facility"


def patient(pid, given, family, mrn, gender="female", birth="1985-06-15", facility="fac-alpha"):
    """FHIR R4 Patient. ``HumanName.given`` is an array of strings; a single string is wrapped."""
    given_list = list(given) if isinstance(given, (list, tuple)) else [given]
    return {"resourceType": "Patient", "id": pid, "identifier": [{"system": MRN, "value": mrn}],
            "name": [{"given": given_list, "family": family}], "gender": gender, "birthDate": birth,
            "extension": [{"url": f"{FACILITY}", "valueString": facility}]}


def observation(oid, pid, code, display, value, unit, effective="2026-01-15T08:30:00Z", identifier=None, status="final"):
    rec = {"resourceType": "Observation", "id": oid, "status": status, "subject": {"reference": f"Patient/{pid}"},
           "code": {"coding": [{"system": LAB, "code": code, "display": display}]}, "effectiveDateTime": effective}
    if value is not None:
        rec["valueQuantity"] = {"value": value, "unit": unit, "system": UCUM, "code": unit}
    if identifier is not None:
        rec["identifier"] = [{"system": "http://example.org/fhir/synthetic-obs-id", "value": identifier}]
    return rec


def diagnostic_report(rid, pid, result_ids, code="SYN-PANEL", display="Synthetic metabolic panel", issued="2026-01-15T09:00:00Z"):
    return {"resourceType": "DiagnosticReport", "id": rid, "status": "final", "subject": {"reference": f"Patient/{pid}"},
            "code": {"coding": [{"system": LAB, "code": code, "display": display}]}, "issued": issued,
            "result": [{"reference": f"Observation/{rid}"} for rid in result_ids]}


def bundle(entries, bundle_type="collection"):
    return {"resourceType": "Bundle", "id": "syn-bundle-001", "type": bundle_type,
            "entry": [{"fullUrl": f"http://example.org/fhir/{e['resourceType']}/{e['id']}", "resource": e} for e in entries]}
