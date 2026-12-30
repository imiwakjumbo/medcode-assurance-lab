"""Fixtures for FHIR-001: self-contained collection Bundles, one with dangling references, and a document Bundle."""

from _shared import LAB, bundle, diagnostic_report, observation, patient

BASE = "http://example.org/fhir"


def _composition(cid, pid, report_id):
    """Minimal synthetic Composition for a document Bundle."""
    return {"resourceType": "Composition", "id": cid, "status": "final",
            "type": {"coding": [{"system": LAB, "code": "SYN-NOTE", "display": "Synthetic discharge summary"}]},
            "subject": {"reference": f"Patient/{pid}"}, "encounter": {"reference": f"Encounter/enc-{pid}"},
            "date": "2026-03-01T10:00:00Z", "author": [{"reference": "Practitioner/pract-5003"}],
            "title": "Synthetic discharge summary",
            "section": [{"title": "Results", "entry": [{"reference": f"DiagnosticReport/{report_id}"}]}]}


def generate(write, task_dir):
    # (a) A self-contained collection in which every required reference resolves.
    valid = bundle([
        patient("pat-5001", "Jon", "Smith", "MRN-5001", gender="male", birth="1980-04-01"),
        observation("obs-gluc", "pat-5001", "SYN-GLU", "Glucose in serum", 5.3, "mmol/L"),
        observation("obs-crea", "pat-5001", "SYN-CREA", "Creatinine in serum", 78.0, "umol/L"),
        diagnostic_report("rep-5001", "pat-5001", ["obs-gluc", "obs-crea"]),
    ])

    # (b) A collection that is declared self-contained but references resources it does not carry:
    #     an Observation whose subject is absent, a report pointing at a missing Observation,
    #     and a report whose subject is absent.
    unresolved = bundle([
        patient("pat-5002", "Maria", "Garcia", "MRN-5002", birth="1991-12-02"),
        observation("obs-orphan", "pat-missing", "SYN-HGB", "Hemoglobin in blood", 11.8, "g/dL"),
        observation("obs-a", "pat-5002", "SYN-K", "Potassium in serum", 4.1, "mmol/L"),
        diagnostic_report("rep-5002", "pat-5002", ["obs-a", "obs-missing"]),
        diagnostic_report("rep-5002b", "pat-missing", ["obs-a"]),
    ])

    # (c) A document Bundle that legitimately points at resources held in another server.
    document = bundle([
        _composition("comp-5003", "pat-5003", "rep-5003"),
        patient("pat-5003", "Asha", "Patel", "MRN-5003", birth="1975-09-17"),
        observation("obs-5003", "pat-5003", "SYN-GLU", "Glucose in serum", 6.1, "mmol/L"),
        diagnostic_report("rep-5003", "pat-5003", ["obs-5003"]),
    ], bundle_type="document")
    document["entry"][2]["resource"]["subject"]["reference"] = "https://example.org/fhir/Patient/pat-ext"
    document["entry"][3]["resource"]["result"].append({"reference": "https://example.org/fhir/Observation/xyz"})

    # (d) A collection whose references are absolute URLs that match the entries' fullUrl values.
    fullurl = bundle([
        patient("pat-5004", "Li", "Chen", "MRN-5004", gender="male", birth="1988-07-23"),
        observation("obs-x", "pat-5004", "SYN-GLU", "Glucose in serum", 4.8, "mmol/L"),
        observation("obs-y", "pat-5004", "SYN-HGB", "Hemoglobin in blood", 15.6, "g/dL"),
        diagnostic_report("rep-5004", "pat-5004", ["obs-x", "obs-y"]),
    ])
    for entry in fullurl["entry"]:
        resource = entry["resource"]
        if resource["resourceType"] == "Observation":
            resource["subject"]["reference"] = f"{BASE}/Patient/pat-5004"
        if resource["resourceType"] == "DiagnosticReport":
            resource["subject"]["reference"] = f"{BASE}/Patient/pat-5004"
            resource["result"] = [{"reference": f"{BASE}/Observation/{oid}"} for oid in ("obs-x", "obs-y")]

    write("collection_valid.json", valid)
    write("collection_unresolved.json", unresolved)
    write("document_external.json", document)
    write("collection_fullurl.json", fullurl)
