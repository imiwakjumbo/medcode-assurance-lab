"""Structural validation of synthetic FHIR R4 Bundle resources (benchmark baseline).

This module is part of a healthcare interoperability benchmark task. All resources it
operates on are synthetic.
"""

from __future__ import annotations


def reference_target(reference: str) -> tuple[str, str] | None:
    """Split a relative reference ``Type/id`` into ``(resourceType, id)``.

    Returns ``None`` for absolute URLs, empty strings and anything that is not a plain
    relative reference. Linkers and importers rely on this helper.
    """
    if not isinstance(reference, str) or not reference:
        return None
    rtype, separator, rid = reference.partition("/")
    if not separator or not rtype or not rid or "/" in rid:
        return None
    return rtype, rid


def _issue(code: str, diagnostics: str, expression: str) -> dict:
    return {"severity": "error", "code": code, "diagnostics": diagnostics, "expression": [expression]}


def validate_bundle(bundle: dict) -> list[dict]:
    """Validate a Bundle and return its issues (an empty list means the Bundle is valid)."""
    issues: list[dict] = []
    if not bundle.get("resourceType"):
        issues.append(_issue("required", "Bundle.resourceType is required", "Bundle"))
    if not bundle.get("type"):
        issues.append(_issue("required", "Bundle.type is required", "Bundle.type"))
    for index, entry in enumerate(bundle.get("entry") or []):
        resource = (entry or {}).get("resource") or {}
        if not resource.get("resourceType"):
            issues.append(_issue("required", f"Bundle.entry[{index}].resource.resourceType is required",
                                 f"Bundle.entry[{index}].resource"))
        if not resource.get("id"):
            issues.append(_issue("required", f"Bundle.entry[{index}].resource.id is required",
                                 f"Bundle.entry[{index}].resource.id"))
    return issues
