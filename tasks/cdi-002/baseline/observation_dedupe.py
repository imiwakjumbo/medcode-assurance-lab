"""Synthetic observation de-duplication for repeated lab imports (benchmark baseline).

This module is part of a healthcare data-integrity benchmark task. All records it
operates on are synthetic.
"""

from __future__ import annotations


def observation_identity(obs: dict) -> str | None:
    """Return the stable identity of an observation.

    The identity is ``system|value`` of the first ``identifier`` entry. Observations
    without an identifier have no stable identity (``None``). Other importers rely on
    this helper.
    """
    identifiers = obs.get("identifier") or []
    if not identifiers:
        return None
    first = identifiers[0]
    return f"{first.get('system')}|{first.get('value')}"


def _dedupe_key(obs: dict) -> tuple:
    """Key that decides whether two imported rows describe the same observation."""
    subject = (obs.get("subject") or {}).get("reference")
    coding = ((obs.get("code") or {}).get("coding") or [{}])[0]
    return (subject, coding.get("code"), obs.get("effectiveDateTime"))


def dedupe_observations(observations: list[dict]) -> list[dict]:
    """Drop re-import duplicates, keeping the first occurrence of each key."""
    seen: set[tuple] = set()
    kept: list[dict] = []
    for obs in observations:
        key = _dedupe_key(obs)
        if key in seen:
            continue
        seen.add(key)
        kept.append(dict(obs))
    return kept


def reimport(observations: list[dict], existing: list[dict]) -> list[dict]:
    """Merge a newly received batch into the already imported records."""
    return dedupe_observations([*existing, *observations])
