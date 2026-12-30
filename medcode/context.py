"""Application context: wires configuration, policies, registry, allowlist, storage and services.

Both the REST API and the CLI-local commands build this same context, so they
operate on the same canonical records and the same adjudicator.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import __version__
from .config import RESIDUAL_RISK_NOTICE, SUPPORTED_HOST_PROFILE, Settings
from .digests import sha256_file
from .domain.enums import SubmissionType
from .domain.models import Capabilities, PublicTaskPack
from .errors import InvalidRequest, TrustedSampleRejected
from .executor.coordinator import ExecutionCoordinator
from .evidence.store import EvidenceStore
from .policy.allowlist import Allowlist, load_allowlists
from .policy.execution_policy import ExecutionPolicy, load_execution_policy
from .policy.verdict_policy import load_verdict_policy
from .registry.taskpack import TaskRegistry
from .storage.db import Database
from .storage.repository import Repository


class MedCodeContext:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or Settings()
        s = self.settings
        self.execution_policy: ExecutionPolicy = load_execution_policy(
            s.policy_path.parent / "execution_policy.v1.json" if s.policy_path.parent.is_dir() else None)
        self.verdict_policy = load_verdict_policy(s.policy_path)
        self.registry = TaskRegistry(s.public_pack_dir, heldout_enabled=s.heldout_enabled)
        self.allowlist: Allowlist = load_allowlists(s.allowlist_dir)
        self.store = EvidenceStore(s.evidence_root)
        self.db = Database(s.database_url)
        self.repo = Repository(self.db)
        self.coordinator = ExecutionCoordinator(s, self.store)
        from .services.run_service import RunService  # local import avoids cycles
        from .services.demo_service import DemoService

        self.run_service = RunService(self)
        self.demo_service = DemoService(s.demos_dir)
        self._rights_cache: list[dict[str, Any]] | None = None

    # -- protected artifacts -------------------------------------------------
    def sample_path(self, sample_id: str) -> Path:
        if self.settings.protected_dir is None:
            raise TrustedSampleRejected("MEDCODE_PROTECTED_DIR is not configured; trusted samples are unavailable",
                                        detail={"sample_id": sample_id})
        if not sample_id or "/" in sample_id or "\\" in sample_id or sample_id.startswith("."):
            raise TrustedSampleRejected("invalid sample id", detail={"sample_id": sample_id})
        return self.settings.protected_dir / "samples" / f"{sample_id}.json"

    def verify_sample(self, sample_id: str):
        """Verify a trusted sample by id against the allowlist. Returns (sample, sha256, path)."""
        return self._verify(self.allowlist.verify_sample_file(self.sample_path(sample_id)), sample_id)

    def _verify(self, pair, sample_id):
        sample, sha = pair
        return sample, sha, self.sample_path(sample_id)

    # -- registry sync -----------------------------------------------------------
    def registry_sync_payload(self) -> dict[str, Any]:
        pack = self.registry.pack
        tasks = []
        for t in self.registry.list_tasks(include_heldout=True):
            m = t.manifest
            tasks.append({
                "task_id": m.task_id, "task_version": m.task_version, "pack_id": m.pack_id, "pack_version": m.pack_version,
                "category": m.category.value, "visibility": m.visibility.value, "lifecycle_state": m.lifecycle_state.value,
                "review_status": m.review_status.value, "title": m.title, "manifest": m.model_dump(mode="json"),
                "manifest_sha256": t.manifest_sha256,
            })
        return {"pack": {"pack_id": pack.pack_id, "pack_version": pack.pack_version, "classification": pack.classification,
                         "manifest_sha256": sha256_file(str(self.registry.pack_dir / "pack.json"))},
                "tasks": tasks}

    def rights_inventory(self) -> list[dict[str, Any]]:
        if self._rights_cache is None:
            p = self.settings.rights_inventory_path
            if p.is_file():
                data = json.loads(p.read_text(encoding="utf-8"))
                self._rights_cache = data.get("records", [])
            else:
                self._rights_cache = []
        return self._rights_cache

    def sync_registry(self) -> dict[str, int]:
        payload = self.registry_sync_payload()
        return self.repo.sync_registry(pack=payload["pack"], tasks=payload["tasks"], oracle_packs=self.allowlist.packs_doc,
                                       samples=self.allowlist.samples_doc, execution_policy=self.execution_policy,
                                       verdict_policy_digest=self._verdict_digest(), settings_snapshot=self.public_settings_snapshot(),
                                       rights=self.rights_inventory())

    def recover_interrupted(self) -> list[str]:
        from .domain.verdict import diagnostic_scores

        return self.repo.recover_interrupted_runs(policy_version=str(self.verdict_policy["policy_version"]),
                                                  policy_digest=self._verdict_digest(),
                                                  diagnostic_template=diagnostic_scores([]))

    def _verdict_digest(self) -> str:
        from .domain.verdict import verdict_policy_digest

        return verdict_policy_digest(self.verdict_policy)

    def public_settings_snapshot(self) -> dict[str, Any]:
        """Configuration that is safe to expose (no credentials)."""
        s = self.settings
        return {"environment": s.environment, "release_verification_mode": s.release_verification_mode,
                "execution_limits": s.execution_limits.to_dict(), "heldout_enabled": s.heldout_enabled,
                "supported_host_profile": SUPPORTED_HOST_PROFILE, "api_keys_configured": bool(s.api_keys)}

    # -- capabilities ------------------------------------------------------------
    def capabilities(self, *, database_ready: bool = True, trusted_sample_execution: bool = True) -> Capabilities:
        s = self.settings
        return Capabilities(
            version=__version__, environment=s.environment, execution_policy_mode=self.execution_policy.mode.value,
            general_patch_execution=False, trusted_sample_execution=trusted_sample_execution,
            requires_risk_acknowledgement=not s.acknowledge_residual_risk, residual_risk_notice=RESIDUAL_RISK_NOTICE,
            release_verification_mode=s.release_verification_mode, signing_mechanism_approved=False,
            supported_host_profile=SUPPORTED_HOST_PROFILE, oracle_repeats=s.execution_limits.pytest_repeats,
            database_ready=database_ready,
        )

    def close(self) -> None:
        self.db.close()
        self.run_service.stop_worker()
