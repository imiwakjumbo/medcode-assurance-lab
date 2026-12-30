"""Domain package: pure models and policy with no I/O."""

from .enums import (  # noqa: F401
    ALL_CATEGORIES,
    Category,
    ExecutionPolicyMode,
    OracleFamily,
    OracleOutcome,
    ReviewStatus,
    Role,
    RunState,
    SampleKind,
    Severity,
    SubmissionType,
    TERMINAL_STATES,
    TaskLifecycleState,
    TaskVisibility,
    Verdict,
    role_at_least,
)
from .verdict import VERDICT_POLICY_V1, Adjudication, OracleResult, adjudicate, diagnostic_scores, verdict_policy_digest  # noqa: F401
from .lifecycle import assert_transition, can_transition  # noqa: F401
