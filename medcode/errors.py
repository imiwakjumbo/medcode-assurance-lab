"""Machine-readable error taxonomy.

Every rejection or failure carries a stable ``reason_code`` so the CLI, API and
dashboard can present the same canonical explanation. ``http_status`` maps the
code onto predictable HTTP responses (RFC 9457 problem details are used by the
API layer).
"""

from __future__ import annotations

from typing import Any


class MedCodeError(Exception):
    reason_code = "INTERNAL_ERROR"
    http_status = 500

    def __init__(self, message: str = "", *, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message or self.reason_code)
        self.message = message or self.reason_code
        self.detail = detail or {}

    def to_dict(self) -> dict[str, Any]:
        return {"reason_code": self.reason_code, "message": self.message, "detail": self.detail}


class InvalidRequest(MedCodeError):
    reason_code = "INVALID_REQUEST"
    http_status = 422


class AuthRequired(MedCodeError):
    reason_code = "AUTH_REQUIRED"
    http_status = 401


class Forbidden(MedCodeError):
    reason_code = "FORBIDDEN"
    http_status = 403


class NotFound(MedCodeError):
    reason_code = "NOT_FOUND"
    http_status = 404


class Conflict(MedCodeError):
    reason_code = "CONFLICT"
    http_status = 409


class ServiceUnavailable(MedCodeError):
    reason_code = "SERVICE_UNAVAILABLE"
    http_status = 503


# --- submission / policy rejections (no run is created) ---------------------


class GeneralPatchExecutionDisabled(Forbidden):
    reason_code = "GENERAL_PATCH_EXECUTION_DISABLED"
    http_status = 403


class UnknownTaskRevision(InvalidRequest):
    reason_code = "UNKNOWN_TASK_REVISION"
    http_status = 422


class TrustedSampleRejected(InvalidRequest):
    reason_code = "TRUSTED_SAMPLE_REJECTED"
    http_status = 422


class TrustedSampleNotAllowlisted(TrustedSampleRejected):
    reason_code = "TRUSTED_SAMPLE_NOT_ALLOWLISTED"


class TrustedSampleDigestMismatch(TrustedSampleRejected):
    reason_code = "TRUSTED_SAMPLE_DIGEST_MISMATCH"


class TrustedSampleTaskMismatch(TrustedSampleRejected):
    reason_code = "TRUSTED_SAMPLE_TASK_MISMATCH"


class RiskAcknowledgementRequired(InvalidRequest):
    reason_code = "RISK_ACK_REQUIRED"
    http_status = 422


class UnsupportedEnvironment(MedCodeError):
    reason_code = "UNSUPPORTED_ENVIRONMENT"
    http_status = 503


class PayloadTooLarge(InvalidRequest):
    reason_code = "PAYLOAD_TOO_LARGE"
    http_status = 413


# --- protected artifact verification (fail closed) --------------------------


class ProtectedArtifactError(MedCodeError):
    reason_code = "PROTECTED_ARTIFACT_ERROR"
    http_status = 503


class OraclePackInvalid(ProtectedArtifactError):
    reason_code = "ORACLE_PACK_INVALID"


class OraclePackSignatureMissing(OraclePackInvalid):
    reason_code = "ORACLE_PACK_SIGNATURE_MISSING"


class OraclePackSignatureInvalid(OraclePackInvalid):
    reason_code = "ORACLE_PACK_SIGNATURE_INVALID"


class OraclePackDigestMismatch(OraclePackInvalid):
    reason_code = "ORACLE_PACK_DIGEST_MISMATCH"


class SigningMechanismNotApproved(ProtectedArtifactError):
    reason_code = "SIGNING_MECHANISM_NOT_APPROVED"


class TaskPackInvalid(ProtectedArtifactError):
    reason_code = "TASK_PACK_INVALID"


class PolicyTamperDetected(MedCodeError):
    reason_code = "POLICY_TAMPER_DETECTED"
    http_status = 503


class StorageUnavailable(MedCodeError):
    reason_code = "STORAGE_UNAVAILABLE"
    http_status = 503
