"""Fixtures for FHIR-002: a searchset Bundle of Observations with long decimals, varied UCUM units and one without a result."""

from _shared import bundle, diagnostic_report, observation, patient


def generate(write, task_dir):
    entries = [
        patient("pat-7001", "Jon", "Smith", "MRN-7001", gender="male", birth="1980-04-01"),
        observation("obs-7001-gluc", "pat-7001", "SYN-GLU", "Glucose in serum", 5.1234567891, "mmol/L",
                    effective="2026-03-02T07:00:00Z"),
        observation("obs-7002-hgb", "pat-7001", "SYN-HGB", "Hemoglobin in blood", 13.456789, "g/dL",
                    effective="2026-03-02T07:00:00Z"),
        observation("obs-7003-crea", "pat-7001", "SYN-CREA", "Creatinine in serum", 0.9123, "mg/dL",
                    effective="2026-03-02T07:00:00Z"),
        observation("obs-7004-a1c", "pat-7001", "SYN-A1C", "Hemoglobin A1c in blood", 6.5, "%",
                    effective="2026-03-02T07:00:00Z"),
        # A non-Observation entry in the middle: it must be skipped, and the order of the rest preserved.
        diagnostic_report("rep-7001", "pat-7001", ["obs-7001-gluc", "obs-7002-hgb", "obs-7003-crea", "obs-7004-a1c"]),
        observation("obs-7005-alt", "pat-7001", "SYN-ALT", "Alanine aminotransferase in serum", 34.567, "U/L",
                    effective="2026-03-02T07:30:00Z"),
        observation("obs-7006-wbc", "pat-7001", "SYN-WBC", "Leukocytes in blood", 5.25, "10*3/uL",
                    effective="2026-03-02T08:00:00Z"),
        # Cancelled test: no valueQuantity at all.
        observation("obs-7007-k", "pat-7001", "SYN-K", "Potassium in serum", None, None,
                    effective="2026-03-02T08:00:00Z", status="cancelled"),
    ]
    write("bundle.json", bundle(entries, bundle_type="searchset"))
