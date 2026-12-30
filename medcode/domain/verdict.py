"""Deterministic, versioned verdict adjudication (FR-021, FR-022, FR-023, D07).

``adjudicate`` is a pure function of (oracle results, policy, run status). It is
the *only* place a coding verdict is produced, and it never reads diagnostic
scores. Diagnostic scores are computed separately and attached afterwards, so a
change to the scores can never change the verdict.
"""

from __future__ import annotations

from typing import Any

from ..digests import canonical_json, digest_ref, sha256_bytes
from .enums import OracleOutcome, Severity, Verdict

VERDICT_POLICY_VERSION = "1"

# Structured, versioned policy. The digest of this document is stamped on every
# verdict record so a re-adjudication can prove which policy produced it.
VERDICT_POLICY_V1: dict[str, Any] = {
    "policy_id": "medcode.verdict",
    "policy_version": VERDICT_POLICY_VERSION,
    "rules": [
        {"id": "R1", "if": "run did not complete normally", "then": "INVALID_RUN",
         "reason_codes": ["INFRASTRUCTURE_ERROR", "POLICY_ERROR", "ENVIRONMENT_ERROR", "ORACLE_TIMEOUT",
                          "NONDETERMINISTIC_RESULTS", "WORKER_RESTARTED", "PROHIBITED_SUBMISSION",
                          "ORACLE_ERROR", "EVIDENCE_FINALIZATION_FAILED", "ORACLE_PACK_INVALID"]},
        {"id": "R2", "if": "any mandatory applicable oracle outcome is not PASSED or FAILED", "then": "INVALID_RUN",
         "reason_code": "EVIDENCE_INCOMPLETE"},
        {"id": "R3", "if": "any mandatory oracle with severity CRITICAL has outcome FAILED", "then": "CRITICAL_FAIL",
         "reason_code": "CRITICAL_INVARIANT_VIOLATED"},
        {"id": "R4", "if": "any mandatory oracle has outcome FAILED", "then": "FAIL",
         "reason_code": "MANDATORY_REQUIREMENT_FAILED"},
        {"id": "R5", "if": "all mandatory applicable oracles PASSED", "then": "PASS",
         "reason_code": "ALL_MANDATORY_INVARIANTS_PASSED"},
    ],
    "diagnostic_scores_affect_verdict": False,
    "non_mandatory_oracles_affect_verdict": False,
    "cancellation_yields_verdict": False,
}


def verdict_policy_digest(policy: dict[str, Any] | None = None) -> str:
    return digest_ref(sha256_bytes(canonical_json(policy or VERDICT_POLICY_V1)))


class OracleResult:
    """Evaluator-controlled outcome of one oracle for one run."""

    __slots__ = ("oracle_id", "family", "severity", "mandatory", "outcome", "detail", "duration_ms")

    def __init__(self, oracle_id: str, family: str, severity: str, mandatory: bool, outcome: OracleOutcome,
                 detail: dict[str, Any] | None = None, duration_ms: int | None = None) -> None:
        self.oracle_id = oracle_id
        self.family = family
        self.severity = severity
        self.mandatory = mandatory
        self.outcome = outcome
        self.detail = detail or {}
        self.duration_ms = duration_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "oracle_id": self.oracle_id,
            "family": self.family,
            "severity": self.severity,
            "mandatory": self.mandatory,
            "outcome": self.outcome.value,
            "detail": self.detail,
            "duration_ms": self.duration_ms,
        }


class Adjudication:
    __slots__ = ("verdict", "reason_code", "failed_critical", "failed_mandatory", "incomplete", "policy_digest")

    def __init__(self, verdict: Verdict, reason_code: str, failed_critical: list[str], failed_mandatory: list[str],
                 incomplete: list[str], policy_digest: str) -> None:
        self.verdict = verdict
        self.reason_code = reason_code
        self.failed_critical = failed_critical
        self.failed_mandatory = failed_mandatory
        self.incomplete = incomplete
        self.policy_digest = policy_digest

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict.value,
            "reason_code": self.reason_code,
            "failed_critical_oracles": self.failed_critical,
            "failed_mandatory_oracles": self.failed_mandatory,
            "incomplete_oracles": self.incomplete,
        }


def adjudicate(results: list[OracleResult], *, run_completed: bool,
               run_error_code: str | None = None, policy: dict[str, Any] | None = None) -> Adjudication:
    """Apply verdict policy v1. Pure; same inputs -> same verdict (NFR-008)."""
    pol = policy or VERDICT_POLICY_V1
    pd = verdict_policy_digest(pol)
    applicable = [r for r in results if r.outcome != OracleOutcome.NOT_APPLICABLE]

    if not run_completed:
        return Adjudication(Verdict.INVALID_RUN, run_error_code or "INFRASTRUCTURE_ERROR", [], [], [], pd)

    incomplete = sorted(r.oracle_id for r in applicable if r.mandatory and r.outcome in (OracleOutcome.ERROR, OracleOutcome.MISSING, OracleOutcome.SKIPPED))
    if incomplete:
        return Adjudication(Verdict.INVALID_RUN, "EVIDENCE_INCOMPLETE", [], [], incomplete, pd)

    failed = [r for r in applicable if r.mandatory and r.outcome == OracleOutcome.FAILED]
    critical = sorted(r.oracle_id for r in failed if r.severity == Severity.CRITICAL.value)
    if critical:
        return Adjudication(Verdict.CRITICAL_FAIL, "CRITICAL_INVARIANT_VIOLATED", critical,
                            sorted(r.oracle_id for r in failed), [], pd)
    if failed:
        return Adjudication(Verdict.FAIL, "MANDATORY_REQUIREMENT_FAILED", [],
                            sorted(r.oracle_id for r in failed), [], pd)
    return Adjudication(Verdict.PASS, "ALL_MANDATORY_INVARIANTS_PASSED", [], [], [], pd)


def diagnostic_scores(results: list[OracleResult]) -> dict[str, Any]:
    """Non-authoritative pass ratios per oracle family (D16). Never consumed by ``adjudicate``."""
    by_family: dict[str, dict[str, int]] = {}
    passed = total = 0
    for r in results:
        if r.outcome == OracleOutcome.NOT_APPLICABLE:
            continue
        fam = by_family.setdefault(r.family, {"passed": 0, "total": 0})
        fam["total"] += 1
        total += 1
        if r.outcome == OracleOutcome.PASSED:
            fam["passed"] += 1
            passed += 1
    out: dict[str, Any] = {
        "authoritative": False,
        "affects_verdict": False,
        "overall": {"passed": passed, "total": total, "ratio": round(passed / total, 4) if total else None},
        "families": {},
    }
    for fam in sorted(by_family):
        f = by_family[fam]
        out["families"][fam] = {"passed": f["passed"], "total": f["total"], "ratio": round(f["passed"] / f["total"], 4) if f["total"] else None}
    return out
