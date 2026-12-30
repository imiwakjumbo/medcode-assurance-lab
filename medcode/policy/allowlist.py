"""Trusted-sample and oracle-pack allowlists (TS-01..09, T13, SV015, SV019).

Only digests live here; the artifacts themselves are distributed separately and
stored under ``MEDCODE_PROTECTED_DIR``, never inside the repository or a
candidate workspace.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..digests import sha256_file
from ..domain.enums import SampleKind
from ..domain.models import OraclePackAllowlist, OraclePackApproval, TrustedSample, TrustedSampleAllowlist, TrustedSampleApproval
from ..errors import (OraclePackInvalid, TrustedSampleDigestMismatch, TrustedSampleNotAllowlisted, TrustedSampleRejected,
                      TrustedSampleTaskMismatch)

TRUSTED_SAMPLES_FILE = "trusted_samples.v1.json"
ORACLE_PACKS_FILE = "oracle_packs.v1.json"


@dataclass(frozen=True)
class AllowlistEntry:
    sample_id: str
    task_id: str
    task_version: str
    kind: SampleKind
    artifact_sha256: str
    approved_at: str
    approved_by: str
    review_record: str


class Allowlist:
    def __init__(self, samples: TrustedSampleAllowlist, packs: OraclePackAllowlist) -> None:
        self._samples: dict[str, TrustedSampleApproval] = {s.sample_id: s for s in samples.samples}
        self._packs: dict[tuple[str, str], OraclePackApproval] = {(p.pack_id, p.version): p for p in packs.packs}
        self.samples_doc = samples
        self.packs_doc = packs

    # -- samples -----------------------------------------------------------
    def has_sample(self, sample_id: str) -> bool:
        return sample_id in self._samples

    def sample_count(self) -> int:
        return len(self._samples)

    def entries(self) -> list[AllowlistEntry]:
        return [AllowlistEntry(s.sample_id, s.task_id, s.task_version, s.kind, s.artifact_sha256, s.approved_at, s.approved_by, s.review_record)
                for s in self._samples.values()]

    def verify_sample_file(self, sample_path: Path) -> tuple[TrustedSample, str]:
        """Load a sample artifact and verify it byte-for-byte against the allowlist.

        Raises a ``TrustedSampleRejected`` subclass; never trusts any field of the artifact itself.
        """
        if not sample_path.is_file():
            raise TrustedSampleNotAllowlisted(f"no approved trusted-sample artifact named {sample_path.stem}",
                                              detail={"sample_file": sample_path.name})
        actual = sha256_file(str(sample_path))
        try:
            sample = TrustedSample.model_validate_json(sample_path.read_bytes())
        except Exception as exc:  # noqa: BLE001
            raise TrustedSampleRejected(f"trusted sample artifact is not a valid sample: {exc}",
                                        detail={"sample_file": sample_path.name}) from exc
        approval = self._samples.get(sample.sample_id)
        if approval is None:
            raise TrustedSampleNotAllowlisted(f"{sample.sample_id} is not an approved project-supplied sample",
                                              detail={"sample_id": sample.sample_id})
        if approval.artifact_sha256 != actual:
            raise TrustedSampleDigestMismatch(
                f"trusted sample {sample.sample_id} differs from its approved digest; any byte change invalidates approval",
                detail={"sample_id": sample.sample_id, "expected_sha256": approval.artifact_sha256, "actual_sha256": actual},
            )
        if approval.task_id != sample.task_id or approval.task_version != sample.task_version or approval.kind != sample.kind:
            raise TrustedSampleTaskMismatch("trusted sample identity does not match its approval record",
                                            detail={"sample_id": sample.sample_id})
        if not sample.review or not str(sample.review.get("reviewed_by", "")).strip():
            raise TrustedSampleRejected("trusted sample has no reviewer record", detail={"sample_id": sample.sample_id})
        return sample, actual

    # -- oracle packs ------------------------------------------------------
    def verify_pack_digest(self, pack_id: str, version: str, manifest_sha256: str) -> OraclePackApproval:
        approval = self._packs.get((pack_id, version))
        if approval is None:
            raise OraclePackInvalid(f"oracle pack {pack_id}@{version} is not allowlisted", detail={})
        if approval.manifest_sha256 != manifest_sha256:
            raise OraclePackInvalid(
                f"oracle pack {pack_id}@{version} manifest digest mismatch",
                detail={"expected": approval.manifest_sha256, "actual": manifest_sha256},
            )
        return approval


def load_allowlists(allowlist_dir: Path) -> Allowlist:
    samples_path = allowlist_dir / TRUSTED_SAMPLES_FILE
    packs_path = allowlist_dir / ORACLE_PACKS_FILE
    if not samples_path.is_file() or not packs_path.is_file():
        raise TrustedSampleRejected("trusted-sample allowlist files are missing", detail={"dir": str(allowlist_dir)})
    samples = TrustedSampleAllowlist.model_validate(json.loads(samples_path.read_text(encoding="utf-8")))
    packs = OraclePackAllowlist.model_validate(json.loads(packs_path.read_text(encoding="utf-8")))
    return Allowlist(samples, packs)
