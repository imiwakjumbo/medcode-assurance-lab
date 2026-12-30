"""Fixtures for ETL-001: laboratory result rows in supported, identity and unsupported units.

Every row is invented. Unit strings are plain UCUM-style codes.
"""


def generate(write, task_dir):
    rows = [
        {"record_id": "res-1001", "analyte": "hemoglobin", "value": 13.5, "unit": "g/dL", "source_system": "syn-lab-north"},
        {"record_id": "res-1002", "analyte": "hemoglobin", "value": 8.7, "unit": "g/dL", "source_system": "syn-lab-north"},
        {"record_id": "res-1003", "analyte": "hemoglobin", "value": 6.1, "unit": "%", "source_system": "syn-lab-south"},
        {"record_id": "res-1004", "analyte": "creatinine", "value": 0.9, "unit": "mg/dL", "source_system": "syn-lab-north"},
        {"record_id": "res-1005", "analyte": "creatinine", "value": 2.4, "unit": "mg/dL", "source_system": "syn-lab-south"},
        {"record_id": "res-1006", "analyte": "creatinine", "value": 58.0, "unit": "U/L", "source_system": "syn-lab-south"},
        {"record_id": "res-1007", "analyte": "glucose", "value": 5.4, "unit": "mmol/L", "source_system": "syn-lab-north"},
        {"record_id": "res-1008", "analyte": "glucose", "value": 3.1, "unit": "mmol/L", "source_system": "syn-lab-south"},
        {"record_id": "res-1009", "analyte": "glucose", "value": 410.0, "unit": "umol/L", "source_system": "syn-lab-south"},
    ]
    write("results.json", rows)
