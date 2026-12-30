"""Canonical enumerations shared by the CLI, API, dashboard and evidence records."""

from __future__ import annotations

from enum import StrEnum


class Category(StrEnum):
    CLINICAL_DATA_INTEGRITY = "CLINICAL_DATA_INTEGRITY"
    FHIR_R4_INTEROPERABILITY = "FHIR_R4_INTEROPERABILITY"
    HEALTHCARE_API_SECURITY = "HEALTHCARE_API_SECURITY"
    LABORATORY_ETL = "LABORATORY_ETL"
    ANALYTICS_REPORTING = "ANALYTICS_REPORTING"
    REPOSITORY_REGRESSION = "REPOSITORY_REGRESSION"


ALL_CATEGORIES: tuple[Category, ...] = tuple(Category)


class OracleFamily(StrEnum):
    O_FUNC = "O-FUNC"       # requested functional behaviour
    O_REG = "O-REG"         # prior working behaviour (pass-to-pass regression)
    O_DATA = "O-DATA"       # identity / data / ETL invariants
    O_FHIR = "O-FHIR"       # declared FHIR R4 4.0.1 subset constraints
    O_SEC = "O-SEC"         # role / record authorisation
    O_META = "O-META"       # patch and task integrity
    O_REPRO = "O-REPRO"     # repeatability


class Severity(StrEnum):
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MINOR = "MINOR"


class OracleOutcome(StrEnum):
    PASSED = "PASSED"
    FAILED = "FAILED"
    ERROR = "ERROR"      # oracle could not execute (environment/oracle error)
    MISSING = "MISSING"  # declared oracle produced no result (evidence incomplete)
    SKIPPED = "SKIPPED"  # pytest skipped/xfailed a mandatory test; evidence incomplete, never a PASS
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    CRITICAL_FAIL = "CRITICAL_FAIL"
    INVALID_RUN = "INVALID_RUN"


class RunState(StrEnum):
    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    QUEUED = "QUEUED"
    PREPARING = "PREPARING"
    RUNNING = "RUNNING"
    COLLECTING = "COLLECTING"
    ADJUDICATING = "ADJUDICATING"
    COMPLETED = "COMPLETED"    # coding verdict available (PASS / FAIL / CRITICAL_FAIL)
    TERMINATED = "TERMINATED"  # INVALID_RUN: infrastructure, policy, oracle or environment failure
    CANCELLED = "CANCELLED"    # operator cancellation; no coding verdict


TERMINAL_STATES: frozenset[RunState] = frozenset({RunState.COMPLETED, RunState.TERMINATED, RunState.CANCELLED})


class SubmissionType(StrEnum):
    TRUSTED_SAMPLE = "TRUSTED_SAMPLE"
    USER_PATCH = "USER_PATCH"  # always rejected in Release A (GENERAL_PATCH_EXECUTION_DISABLED)


class ExecutionPolicyMode(StrEnum):
    TRUSTED_SAMPLES_ONLY = "TRUSTED_SAMPLES_ONLY"
    GENERAL_PATCHES = "GENERAL_PATCHES"  # not reachable in this release; present for policy reasoning


class SampleKind(StrEnum):
    BASELINE_PROBE = "BASELINE_PROBE"          # empty patch; exposes the unrepaired defect
    REFERENCE = "REFERENCE"                     # authoritative reference solution (protected)
    KNOWN_INVALID = "KNOWN_INVALID"             # negative control (protected)
    ALTERNATIVE_VALID = "ALTERNATIVE_VALID"     # independently correct alternative (protected)


class TaskLifecycleState(StrEnum):
    DRAFT = "DRAFT"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    QUARANTINED = "QUARANTINED"
    SUPERSEDED = "SUPERSEDED"


class TaskVisibility(StrEnum):
    PUBLIC = "PUBLIC"
    HELD_OUT = "HELD_OUT"
    UNCERTAIN = "UNCERTAIN"


class ReviewStatus(StrEnum):
    UNREVIEWED = "UNREVIEWED"
    AUTOMATED_REVIEW_ONLY = "AUTOMATED_REVIEW_ONLY"  # machine checks passed; no independent human review
    INDEPENDENTLY_REVIEWED = "INDEPENDENTLY_REVIEWED"


class Role(StrEnum):
    VIEWER = "viewer"
    EVALUATOR = "evaluator"
    ADMIN = "admin"


ROLE_PRECEDENCE: dict[Role, int] = {Role.VIEWER: 1, Role.EVALUATOR: 2, Role.ADMIN: 3}


def role_at_least(actual: Role, required: Role) -> bool:
    return ROLE_PRECEDENCE[actual] >= ROLE_PRECEDENCE[required]
