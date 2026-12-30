"""Synthetic patient identity and merge utilities (benchmark baseline).

This module is part of a healthcare data-integrity benchmark task. All records it
operates on are synthetic.
"""

from __future__ import annotations

MRN_SYSTEM = "http://example.org/fhir/synthetic-mrn"


def display_name(patient: dict) -> str:
    """Normalised display name, e.g. ``'jon smith'``."""
    name = (patient.get("name") or [{}])[0]
    given = " ".join(name.get("given", []))
    family = name.get("family", "")
    return " ".join(part for part in (given, family) if part).strip().lower()


def canonical_id(patient: dict) -> str | None:
    """Return the canonical medical record number for a patient, or ``None``."""
    for identifier in patient.get("identifier", []):
        if identifier.get("system") == MRN_SYSTEM:
            return identifier.get("value")
    return None


def find_merge_pairs(patients: list[dict]) -> list[tuple[dict, dict]]:
    """Return pairs of patient records that describe the same person."""
    pairs: list[tuple[dict, dict]] = []
    for i, a in enumerate(patients):
        for b in patients[i + 1:]:
            if display_name(a) == display_name(b):
                pairs.append((a, b))
    return pairs


def merge_patients(patients: list[dict], observations: list[dict]) -> tuple[list[dict], list[dict]]:
    """Merge duplicate patient records and re-point their observations to the surviving record."""
    pairs = find_merge_pairs(patients)
    survivor_of: dict[str, str] = {}
    merged_ids: set[str] = set()
    for a, b in pairs:
        keep, drop = (a, b) if a["id"] <= b["id"] else (b, a)
        survivor_of[drop["id"]] = keep["id"]
        merged_ids.add(drop["id"])
    survivors = [dict(p) for p in patients if p["id"] not in merged_ids]
    out_observations: list[dict] = []
    for obs in observations:
        copied = dict(obs)
        subject = copied.get("subject", {})
        reference = subject.get("reference", "")
        if reference.startswith("Patient/"):
            patient_id = reference[len("Patient/"):]
            if patient_id in survivor_of:
                copied["subject"] = {**subject, "reference": f"Patient/{survivor_of[patient_id]}"}
        out_observations.append(copied)
    return survivors, out_observations
