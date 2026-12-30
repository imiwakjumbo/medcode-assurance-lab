"""Configuration loaded from environment variables (12-factor; no secrets in files in the repo)."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .errors import InvalidRequest

REPO_ROOT = Path(__file__).resolve().parent.parent

# Binding residual-risk disclosure (D01, S04-04, A08). Shown by the CLI before
# execution, returned by /system/capabilities, and printed by `medcode doctor`.
RESIDUAL_RISK_NOTICE = (
    "RESIDUAL RISK NOTICE: Docker packaging does not prove containment of hostile code. "
    "This release executes ONLY project-supplied, reviewed, hash-verified trusted samples; "
    "general user-supplied patch execution is DISABLED. A single-machine deployment cannot "
    "guarantee protection against host, kernel, runtime, daemon or administrator compromise, "
    "side channels, resource starvation, malicious packages or network exfiltration. "
    "No independent external security review has been performed."
)

SUPPORTED_HOST_PROFILE: dict[str, Any] = {
    "system": "Linux",
    "machine": "x86_64",
    "python_major_minor": "3.12",
}


class ExecutionLimits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cpu_seconds: int = Field(default=30, gt=0)
    memory_mb: int = Field(default=1024, gt=0)
    wall_seconds: int = Field(default=90, gt=0)
    nproc: int = Field(default=128, gt=0)
    fsize_mb: int = Field(default=32, gt=0)
    pytest_repeats: int = Field(default=1, ge=1, le=5)

    def to_dict(self) -> dict[str, int]:
        return self.model_dump()


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment: str = "development"  # development | production
    database_url: str = "postgresql://medcode:medcode@127.0.0.1:5432/medcode"
    data_dir: Path = REPO_ROOT / ".medcode-data"
    evidence_dir: Path | None = None
    workspace_root: Path | None = None
    public_pack_dir: Path = REPO_ROOT / "tasks"
    allowlist_dir: Path = REPO_ROOT / "allowlist"
    policy_path: Path = REPO_ROOT / "policy" / "verdict_policy.v1.json"
    demos_dir: Path = REPO_ROOT / "demos"
    rights_inventory_path: Path = REPO_ROOT / "rights" / "inventory.json"
    protected_dir: Path | None = None
    api_keys: dict[str, str] = Field(default_factory=dict, description="token -> role mapping (viewer|evaluator|admin)")
    release_verification_mode: str = "strict"  # strict | development
    execution_limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    acknowledge_residual_risk: bool = False
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8080
    worker_enabled: bool = True
    heldout_enabled: bool = False

    @property
    def evidence_root(self) -> Path:
        return self.evidence_dir or (self.data_dir / "evidence")

    @property
    def workspaces_root(self) -> Path:
        return self.workspace_root or (self.data_dir / "workspaces")

    def api_keys_json(self) -> str:
        return json.dumps(self.api_keys)

    # -- derived -----------------------------------------------------------
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_execution(self) -> None:
        """Execution fails closed when the configuration is not safe (NFR-012, SV020)."""
        if self.release_verification_mode == "development" and self.is_production():
            raise InvalidRequest("release_verification_mode=development is not allowed in production", detail={})
        if self.protected_dir is None:
            raise InvalidRequest("MEDCODE_PROTECTED_DIR is not configured", detail={})
        if self.execution_limits.pytest_repeats < 1:
            raise InvalidRequest("execution_limits.pytest_repeats must be >= 1", detail={})


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _path(name: str, default: Path | None) -> Path | None:
    v = os.environ.get(name)
    return Path(v).expanduser().resolve() if v else (default.resolve() if default else None)


def current_host_profile() -> dict[str, Any]:
    return {
        "system": platform.system(),
        "machine": platform.machine(),
        "python_major_minor": ".".join(platform.python_version_tuple()[:2]),
        "python": platform.python_version(),
        "kernel": platform.release(),
    }


def host_profile_supported(profile: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    current = profile or current_host_profile()
    problems: list[str] = []
    for key in ("system", "machine", "python_major_minor"):
        expected = SUPPORTED_HOST_PROFILE[key]
        if current.get(key) != expected:
            problems.append(f"{key}: expected {expected!r}, found {current.get(key)!r}")
    return (not problems), problems


def from_env(environ: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if environ is None else environ)
    api_keys: dict[str, str] = {}
    raw_keys = env.get("MEDCODE_API_KEYS", "").strip()
    if raw_keys:
        try:
            parsed = json.loads(raw_keys)
            if not isinstance(parsed, dict) or not all(isinstance(v, str) for v in parsed.values()):
                raise ValueError("MEDCODE_API_KEYS must be a JSON object of token -> role")
            api_keys = {str(k): v for k, v in parsed.items()}
        except (ValueError, json.JSONDecodeError) as exc:
            raise InvalidRequest(f"invalid MEDCODE_API_KEYS: {exc}", detail={}) from exc
    # Convenience for single-operator deployments: one admin token.
    single = env.get("MEDCODE_ADMIN_TOKEN", "").strip()
    if single and single not in api_keys:
        api_keys[single] = "admin"
    limits = ExecutionLimits()
    raw_limits = env.get("MEDCODE_EXECUTION_LIMITS", "").strip()
    if raw_limits:
        try:
            limits = ExecutionLimits.model_validate(json.loads(raw_limits))
        except Exception as exc:  # noqa: BLE001
            raise InvalidRequest(f"invalid MEDCODE_EXECUTION_LIMITS: {exc}", detail={}) from exc
    return Settings(
        environment=env.get("MEDCODE_ENV", "development").strip().lower() or "development",
        database_url=env.get("MEDCODE_DATABASE_URL", "") or "postgresql://medcode:medcode@127.0.0.1:5432/medcode",
        data_dir=_path("MEDCODE_DATA_DIR", REPO_ROOT / ".medcode-data") or REPO_ROOT / ".medcode-data",
        evidence_dir=_path("MEDCODE_EVIDENCE_DIR", None),
        workspace_root=_path("MEDCODE_WORKSPACE_ROOT", None),
        public_pack_dir=_path("MEDCODE_PUBLIC_PACK_DIR", REPO_ROOT / "tasks") or REPO_ROOT / "tasks",
        allowlist_dir=_path("MEDCODE_ALLOWLIST_DIR", REPO_ROOT / "allowlist") or REPO_ROOT / "allowlist",
        policy_path=_path("MEDCODE_POLICY_PATH", REPO_ROOT / "policy" / "verdict_policy.v1.json")
        or REPO_ROOT / "policy" / "verdict_policy.v1.json",
        demos_dir=_path("MEDCODE_DEMOS_DIR", REPO_ROOT / "demos") or REPO_ROOT / "demos",
        rights_inventory_path=_path("MEDCODE_RIGHTS_INVENTORY", REPO_ROOT / "rights" / "inventory.json")
        or REPO_ROOT / "rights" / "inventory.json",
        protected_dir=_path("MEDCODE_PROTECTED_DIR", None),
        api_keys=api_keys,
        release_verification_mode=env.get("MEDCODE_RELEASE_VERIFICATION_MODE", "strict").strip().lower() or "strict",
        execution_limits=limits,
        acknowledge_residual_risk=_bool(env.get("MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK"), False),
        log_level=env.get("MEDCODE_LOG_LEVEL", "INFO").upper(),
        api_host=env.get("MEDCODE_API_HOST", "127.0.0.1"),
        api_port=int(env.get("MEDCODE_API_PORT", "8080") or 8080),
        worker_enabled=_bool(env.get("MEDCODE_WORKER_ENABLED"), True),
        heldout_enabled=_bool(env.get("MEDCODE_HELDOUT_ENABLED"), False),
    )


_settings_cache: Settings | None = None


def get_settings() -> Settings:
    global _settings_cache
    if _settings_cache is None:
        _settings_cache = from_env()
    return _settings_cache


def reset_settings_cache() -> None:
    global _settings_cache
    _settings_cache = None


__all__ = [
    "RESIDUAL_RISK_NOTICE",
    "SUPPORTED_HOST_PROFILE",
    "ExecutionLimits",
    "REPO_ROOT",
    "Settings",
    "current_host_profile",
    "from_env",
    "get_settings",
    "host_profile_supported",
    "reset_settings_cache",
]
