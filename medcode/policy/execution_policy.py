"""Versioned execution policy (FR-016, FR-024, FR-025, NFR-003)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..digests import canonical_json, digest_ref, sha256_bytes
from ..domain.enums import ExecutionPolicyMode, SubmissionType
from ..errors import GeneralPatchExecutionDisabled, InvalidRequest, PolicyTamperDetected

EXECUTION_POLICY_VERSION = "1"

# The safe default. ``general_patch_execution`` can only become true when an
# approved isolation technology passes documented tests AND the operator
# authorizes it; neither has happened, so this document is the whole policy.
EXECUTION_POLICY_V1: dict[str, Any] = {
    "policy_id": "medcode.execution",
    "policy_version": EXECUTION_POLICY_VERSION,
    "mode": ExecutionPolicyMode.TRUSTED_SAMPLES_ONLY.value,
    "allowed_submission_types": [SubmissionType.TRUSTED_SAMPLE.value],
    "denied_submission_types": [SubmissionType.USER_PATCH.value],
    "general_patch_execution": False,
    "general_execution_gate": {
        "requires_isolation_technology_approved": True,
        "requires_security_tests_passed_sv001_sv020": True,
        "requires_operator_authorization": True,
        "status": "NOT_MET",
    },
    "trusted_sample_requirements": [
        "exact approved project-supplied artifact",
        "full artifact digest pinned in allowlist",
        "reviewer record present",
        "no install or build hooks",
        "approved resource profile",
        "startup preflight",
        "evidence collection",
        "any byte change invalidates approval",
    ],
}


def execution_policy_digest(policy: dict[str, Any] | None = None) -> str:
    return digest_ref(sha256_bytes(canonical_json(policy or EXECUTION_POLICY_V1)))


class ExecutionPolicy:
    def __init__(self, document: dict[str, Any]) -> None:
        self.document = document
        self.version = str(document["policy_version"])
        self.digest = execution_policy_digest(document)
        mode = document.get("mode")
        if mode != ExecutionPolicyMode.TRUSTED_SAMPLES_ONLY.value:
            raise InvalidRequest(
                "execution policy requests a mode this release cannot enforce safely",
                detail={"mode": mode, "release": "A"},
            )
        self.mode = ExecutionPolicyMode.TRUSTED_SAMPLES_ONLY
        self.allowed_types = frozenset(document.get("allowed_submission_types", []))
        if SubmissionType.USER_PATCH.value in self.allowed_types:
            raise InvalidRequest("execution policy must not allow USER_PATCH submissions", detail={})

    @property
    def general_patch_execution(self) -> bool:
        # Hard-coded False: no configuration path can enable general execution in this release.
        return False

    def check_submission_type(self, submission_type: str) -> None:
        if submission_type == SubmissionType.USER_PATCH.value or submission_type not in self.allowed_types:
            raise GeneralPatchExecutionDisabled(
                "general user-supplied patch execution is disabled: only project-supplied, hash-verified "
                "trusted samples may execute in this release",
                detail={"submission_type": submission_type, "policy_version": self.version,
                        "gate": self.document.get("general_execution_gate")},
            )

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode.value, "policy_version": self.version, "policy_digest": self.digest,
                "general_patch_execution": self.general_patch_execution}


def load_execution_policy(path: Path | str | None = None) -> ExecutionPolicy:
    """Load the versioned policy file. The file must be byte-equivalent to the built-in policy (tamper detection)."""
    if path is None:
        return ExecutionPolicy(dict(EXECUTION_POLICY_V1))
    p = Path(path)
    if not p.is_file():
        return ExecutionPolicy(dict(EXECUTION_POLICY_V1))
    doc = json.loads(p.read_text(encoding="utf-8"))
    if canonical_json(doc) != canonical_json(EXECUTION_POLICY_V1) or execution_policy_digest(doc) != execution_policy_digest(EXECUTION_POLICY_V1):
        raise PolicyTamperDetected(
            "policy/execution_policy.v1.json differs from the executable execution policy; refusing to run",
            detail={"file_digest": execution_policy_digest(doc), "builtin_digest": execution_policy_digest(EXECUTION_POLICY_V1)},
        )
    return ExecutionPolicy(doc)
