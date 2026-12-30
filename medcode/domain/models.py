"""Pydantic data contracts (task format, submissions, runs, evidence).

These models are the serialization boundary between the CLI, REST API and
dashboard; all three consume exactly the same records.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..digests import is_digest_ref, safe_relpath
from .enums import Category, OracleOutcome, ReviewStatus, RunState, SampleKind, Severity, TaskLifecycleState, TaskVisibility, Verdict

TASK_SCHEMA_VERSION = "1.0"
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_GLOB_RE = re.compile(r"^[A-Za-z0-9_./**-]+$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# --------------------------------------------------------------------------
# Public task format (versioned, machine-validated; FR-009)
# --------------------------------------------------------------------------


class FileDigest(_Model):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size: int = Field(ge=0)

    @field_validator("path")
    @classmethod
    def _safe(cls, v: str) -> str:
        if not safe_relpath(v):
            raise ValueError(f"unsafe relative path: {v!r}")
        return v


class BaselineSpec(_Model):
    """Pinned source snapshot. ``tree_digest`` is the sha256 over the canonical file listing."""

    repository: str
    path: str = "baseline"
    files: list[FileDigest]
    tree_digest: str

    @field_validator("tree_digest")
    @classmethod
    def _digest(cls, v: str) -> str:
        if not is_digest_ref(v):
            raise ValueError("tree_digest must be sha256:<64 hex>")
        return v


class FixtureSpec(_Model):
    path: str = "fixtures"
    files: list[FileDigest]
    tree_digest: str
    synthetic: Literal[True]
    generator: str | None = Field(default=None, description="Optional path of the deterministic generator script (never executed by validation).")
    description: str

    @field_validator("tree_digest")
    @classmethod
    def _digest(cls, v: str) -> str:
        if not is_digest_ref(v):
            raise ValueError("tree_digest must be sha256:<64 hex>")
        return v


class EnvironmentManifest(_Model):
    python: str
    platform: str = "linux-x86_64"
    dependencies: list[str] = Field(default_factory=list)
    oracle_runtime: str = "pytest"
    setup_hooks: list[str] = Field(default_factory=list, description="Must be empty: executable setup hooks are prohibited.")


class OraclePackRef(_Model):
    pack_id: str
    version: str
    digest: str

    @field_validator("digest")
    @classmethod
    def _digest(cls, v: str) -> str:
        if not is_digest_ref(v):
            raise ValueError("oracle pack digest must be sha256:<64 hex>")
        return v


class SeverityInvariant(_Model):
    oracle_id: str
    severity: Severity
    justification: str = Field(min_length=20)


class RightsRecord(_Model):
    license: str
    status: Literal["PENDING_OPERATOR", "APPROVED", "REJECTED"]
    synthetic: bool
    third_party_material: list[str] = Field(default_factory=list)
    notes: str = ""


class TaskManifest(_Model):
    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    task_id: str
    task_version: str
    pack_id: str
    pack_version: str
    category: Category
    language: Literal["python"] = "python"
    title: str = Field(min_length=5, max_length=200)
    purpose: str = Field(min_length=10)
    issue_description: str = Field(description="Path to the public issue statement (relative to the task directory).")
    baseline: BaselineSpec
    editable_paths: list[str] = Field(min_length=1)
    forbidden_paths: list[str]
    fixtures: FixtureSpec
    environment: EnvironmentManifest
    allowed_execution_policy: Literal["TRUSTED_SAMPLES_ONLY"] = "TRUSTED_SAMPLES_ONLY"
    oracle_pack: OraclePackRef
    oracle_families_applicable: list[str] = Field(min_length=1)
    oracle_families_not_applicable: list[str]
    severity_invariants: list[SeverityInvariant]
    acceptance_criteria: list[str] = Field(min_length=1)
    expected_baseline_outcome: Verdict = Field(description="Verdict the unrepaired baseline must receive (exposes the defect).")
    expected_baseline_failing_oracles: list[str] = Field(min_length=1, description="Fail-to-pass oracles the baseline must fail.")
    rights: RightsRecord
    review_status: ReviewStatus
    visibility: TaskVisibility
    lifecycle_state: TaskLifecycleState

    @field_validator("task_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not _ID_RE.match(v):
            raise ValueError("task_id must be lowercase kebab-case (3-32 chars)")
        return v

    @field_validator("task_version", "pack_version")
    @classmethod
    def _semver(cls, v: str) -> str:
        if not _SEMVER_RE.match(v):
            raise ValueError("versions must be semver (x.y.z)")
        return v

    @field_validator("editable_paths", "forbidden_paths")
    @classmethod
    def _paths(cls, v: list[str]) -> list[str]:
        for p in v:
            if p.startswith("/") or "\\" in p or ".." in p.split("/") or not _GLOB_RE.match(p):
                raise ValueError(f"unsafe path pattern: {p!r}")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> "TaskManifest":
        if self.environment.setup_hooks:
            raise ValueError("executable setup hooks are prohibited in the public task format")
        overlap = set(self.editable_paths) & set(self.forbidden_paths)
        if overlap:
            raise ValueError(f"editable and forbidden paths overlap: {sorted(overlap)}")
        inv_ids = {s.oracle_id for s in self.severity_invariants}
        if not any(s.severity == Severity.CRITICAL for s in self.severity_invariants):
            raise ValueError("each task must designate at least one justified critical invariant")
        if len(inv_ids) != len(self.severity_invariants):
            raise ValueError("duplicate severity invariant oracle ids")
        if self.expected_baseline_outcome not in (Verdict.FAIL, Verdict.CRITICAL_FAIL):
            raise ValueError("expected_baseline_outcome must be FAIL or CRITICAL_FAIL: a task must be fail-to-pass")
        if self.issue_description in ("", "/", "..") or not safe_relpath(self.issue_description):
            raise ValueError("issue_description must be a safe relative path")
        return self


class PublicTaskPack(_Model):
    """``tasks/pack.json``: the public, hash-listed collection of task manifests."""

    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    pack_id: str
    pack_version: str
    classification: Literal["PUBLIC"] = "PUBLIC"
    policy_version: str
    tasks: list[FileDigest] = Field(description="Each entry is a task.json path with its sha256.")


# --------------------------------------------------------------------------
# Trusted samples (protected artifacts; only digests are public)
# --------------------------------------------------------------------------


class PatchSpec(_Model):
    format: Literal["unified-diff"] = "unified-diff"
    target_paths: list[str] = Field(default_factory=list, description="Files the diff is expected to touch.")
    diff: str = Field(max_length=200_000)


class TrustedSample(_Model):
    """Protected, project-supplied sample artifact. Its canonical JSON bytes are what the allowlist pins."""

    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    sample_id: str
    sample_version: str
    task_id: str
    task_version: str
    kind: SampleKind
    intended_outcome: Verdict
    intended_failing_oracles: list[str] = Field(default_factory=list)
    description: str = Field(min_length=10)
    patch: PatchSpec
    review: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict, description="Free-form notes; NEVER consulted for trust or verdicts.")

    @field_validator("sample_id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not _ID_RE.match(v):
            raise ValueError("sample_id must be lowercase kebab-case")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> "TrustedSample":
        if self.kind == SampleKind.BASELINE_PROBE and self.patch.diff.strip():
            raise ValueError("BASELINE_PROBE samples must carry an empty patch")
        if self.kind != SampleKind.BASELINE_PROBE and not self.patch.diff.strip():
            raise ValueError("non-probe samples must carry a patch")
        return self


class TrustedSampleApproval(_Model):
    """Public allowlist entry: trust is bound to the exact artifact digest, never to metadata."""

    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    sample_id: str
    task_id: str
    task_version: str
    kind: SampleKind
    artifact_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_at: str
    approved_by: str
    review_record: str


class TrustedSampleAllowlist(_Model):
    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    allowlist_id: str
    allowlist_version: str
    samples: list[TrustedSampleApproval]


class OraclePackApproval(_Model):
    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    pack_id: str
    version: str
    classification: Literal["PUBLIC", "HELD_OUT"] = "PUBLIC"
    manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_at: str
    approved_by: str


class OraclePackAllowlist(_Model):
    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    allowlist_id: str
    allowlist_version: str
    packs: list[OraclePackApproval]


# --------------------------------------------------------------------------
# Oracle pack (protected; manifest structure documented in docs/evaluation-methodology.md)
# --------------------------------------------------------------------------


class OracleSpec(_Model):
    oracle_id: str
    family: str
    severity: Severity
    mandatory: bool = True
    pytest_nodeid: str
    description: str = Field(min_length=10, description="Evaluator-authored, non-sensitive explanation safe for replay.")


class OracleTaskSection(_Model):
    oracle_spec: str
    test_dir: str
    test_files: list[str] = Field(min_length=1)


class OraclePackManifest(_Model):
    schema_version: Literal["1.0"] = TASK_SCHEMA_VERSION
    pack_id: str
    version: str
    classification: Literal["PUBLIC", "HELD_OUT"]
    policy_version: str
    signature: dict[str, Any] | None = Field(default=None, description="Approved signing mechanism output. Absent until a mechanism is approved.")
    files: list[FileDigest]
    tasks: dict[str, OracleTaskSection]


# --------------------------------------------------------------------------
# Submissions and runs
# --------------------------------------------------------------------------


class Submission(_Model):
    submission_id: str
    task_id: str
    task_version: str
    submission_type: str
    sample_id: str | None
    sample_kind: SampleKind | None
    artifact_digest: str | None
    claimed_outcome: str | None = Field(default=None, description="Ignored by the evaluator; recorded for audit only.")
    status: str
    actor: str
    created_at: datetime


class RunEvent(_Model):
    seq: int
    from_state: str | None
    to_state: str
    at: datetime
    detail: dict[str, Any] = Field(default_factory=dict)


class RunObservation(_Model):
    oracle_id: str
    family: str
    severity: str
    mandatory: bool
    outcome: OracleOutcome
    description: str = ""
    message: str = ""
    duration_ms: int | None = None
    repeats: list[str] = Field(default_factory=list)


class DiagnosticScores(_Model):
    authoritative: Literal[False] = False
    affects_verdict: Literal[False] = False
    overall: dict[str, Any]
    families: dict[str, Any]


class VerdictRecord(_Model):
    verdict_id: str
    run_id: str
    seq: int
    verdict: Verdict
    reason_code: str
    failed_critical_oracles: list[str]
    failed_mandatory_oracles: list[str]
    incomplete_oracles: list[str]
    policy_version: str
    policy_digest: str
    diagnostic_scores: DiagnosticScores
    evidence_manifest_digest: str | None
    adjudicated_at: datetime
    supersedes_verdict_id: str | None = None


class EvaluationRun(_Model):
    run_id: str
    submission_id: str
    task_id: str
    task_version: str
    state: RunState
    attempt: int = 1
    submission_type: str
    sample_id: str | None
    sample_kind: SampleKind | None
    policy_mode: str
    policy_version: str
    policy_digest: str
    oracle_pack_id: str
    oracle_pack_version: str
    oracle_digest: str
    signature_status: str
    environment_manifest: dict[str, Any]
    error_code: str | None
    error_detail: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    is_replay: bool = False
    source_run_id: str | None = None
    acknowledged_residual_risk: bool = False


class EvidenceArtifact(_Model):
    digest: str
    kind: str
    size: int
    sha256: str


class EvidenceManifest(_Model):
    run_id: str
    task_id: str
    task_version: str
    created_at: datetime
    artifacts: list[EvidenceArtifact]


class AuditEvent(_Model):
    audit_id: int
    at: datetime
    actor: str
    role: str
    action: str
    resource_type: str
    resource_id: str
    detail: dict[str, Any]
    request_id: str | None = None


class Capabilities(_Model):
    """What this instance is allowed to do (FR-024, NFR-003). Read-only, derived from configuration."""

    service: str = "medcode-assurance-lab"
    version: str
    environment: str
    execution_policy_mode: str
    general_patch_execution: Literal[False] = False
    trusted_sample_execution: bool
    requires_risk_acknowledgement: bool
    residual_risk_notice: str
    release_verification_mode: str
    signing_mechanism_approved: Literal[False] = False
    external_security_review: Literal["NONE"] = "NONE"
    supported_host_profile: dict[str, Any]
    oracle_repeats: int
    database_ready: bool
