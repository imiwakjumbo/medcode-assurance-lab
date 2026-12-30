"""Oracle pack loading with fail-closed provenance (S05-04, SV019, SV004).

Verification chain:
1. ``pack.json`` bytes -> SHA-256 must equal the allowlisted manifest digest.
2. Every file listed in ``pack.json`` must exist with the declared size and digest,
   and no unlisted file may be present in the pack.
3. Signature: in ``strict`` mode a signature is required AND must verify through an
   approved signing mechanism. No mechanism has been approved yet, so strict mode
   fails closed with ``SIGNING_MECHANISM_NOT_APPROVED``. In ``development`` mode the
   signature requirement is explicitly waived and every run is stamped
   ``UNSIGNED_DEVELOPMENT_MODE`` so that evidence can never be mistaken for
   release-grade verification.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..digests import FileEntry, sha256_bytes, sha256_file, tree_digest
from ..domain.models import OraclePackManifest, OracleSpec
from ..errors import OraclePackDigestMismatch, OraclePackInvalid, OraclePackSignatureInvalid, OraclePackSignatureMissing, SigningMechanismNotApproved
from ..policy.allowlist import Allowlist

PACK_MANIFEST_NAME = "pack.json"


@dataclass(frozen=True)
class OraclePack:
    manifest: OraclePackManifest
    root: Path
    manifest_sha256: str
    files_tree_digest: str
    signature_status: str
    specs: dict[str, list[OracleSpec]]  # task_id -> oracle specs

    @property
    def pack_id(self) -> str:
        return self.manifest.pack_id

    @property
    def version(self) -> str:
        return self.manifest.version

    def specs_for(self, task_id: str) -> list[OracleSpec]:
        if task_id not in self.specs:
            raise OraclePackInvalid(f"oracle pack has no section for task {task_id}", detail={"task_id": task_id})
        return self.specs[task_id]

    def test_files_for(self, task_id: str) -> list[Path]:
        section = self.manifest.tasks.get(task_id)
        if section is None:
            raise OraclePackInvalid(f"oracle pack has no section for task {task_id}", detail={"task_id": task_id})
        base = self.root / section.test_dir
        out = []
        for f in section.test_files:
            p = base / f
            if not p.is_file():
                raise OraclePackInvalid(f"oracle test file missing: {section.test_dir}/{f}", detail={})
            out.append(p)
        return out

    def public_summary(self) -> dict:
        """Non-sensitive description (oracle ids, families, severities) safe for APIs and replays."""
        return {
            "pack_id": self.pack_id,
            "version": self.version,
            "classification": self.manifest.classification,
            "manifest_sha256": self.manifest_sha256,
            "signature_status": self.signature_status,
            "tasks": {tid: [s.model_dump() for s in specs] for tid, specs in sorted(self.specs.items())},
        }


class OraclePackError(OraclePackInvalid):
    pass


def load_oracle_pack(protected_dir: Path, pack_id: str, version: str, *, allowlist: Allowlist,
                     release_verification_mode: str = "strict", expected_digest: str | None = None) -> OraclePack:
    root = Path(protected_dir) / "oracle_packs" / pack_id / version
    manifest_path = root / PACK_MANIFEST_NAME
    if not manifest_path.is_file():
        raise OraclePackInvalid(f"oracle pack manifest not found: {manifest_path}", detail={})
    raw = manifest_path.read_bytes()
    manifest_sha = sha256_bytes(raw)
    if expected_digest is not None and expected_digest != manifest_sha:
        raise OraclePackDigestMismatch("oracle pack manifest digest does not match the task's pinned oracle digest",
                                       detail={"expected": expected_digest, "actual": manifest_sha})
    allowlist.verify_pack_digest(pack_id, version, manifest_sha)
    try:
        manifest = OraclePackManifest.model_validate_json(raw)
    except Exception as exc:  # noqa: BLE001
        raise OraclePackInvalid(f"oracle pack manifest invalid: {exc}", detail={}) from exc
    if manifest.pack_id != pack_id or manifest.version != version:
        raise OraclePackInvalid("oracle pack manifest identity does not match requested pack", detail={})

    # File-level integrity: every listed file must match; nothing unlisted may exist.
    declared = {f.path: f for f in manifest.files}
    listed = {f.path for f in manifest.files}
    if len(listed) != len(manifest.files):
        raise OraclePackInvalid("oracle pack manifest lists duplicate files", detail={})
    actual_entries: list[FileEntry] = []
    for p in sorted(root.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(root).as_posix()
        if rel == PACK_MANIFEST_NAME or rel.endswith(".pyc") or "__pycache__" in rel:
            continue
        if p.is_symlink() or not p.is_file():
            raise OraclePackInvalid(f"oracle pack contains a non-regular file: {rel}", detail={})
        if rel not in listed:
            raise OraclePackInvalid(f"oracle pack contains an unlisted file: {rel}", detail={})
        actual_entries.append(FileEntry(rel, sha256_file(str(p)), p.stat().st_size))
    for rel, f in declared.items():
        a = next((e for e in actual_entries if e.path == rel), None)
        if a is None:
            raise OraclePackInvalid(f"oracle pack file listed but missing: {rel}", detail={})
        if a.sha256 != f.sha256:
            raise OraclePackDigestMismatch(f"oracle pack file digest mismatch: {rel}", detail={"path": rel})
        if a.size != f.size:
            raise OraclePackInvalid(f"oracle pack file size mismatch: {rel}", detail={"path": rel})

    specs: dict[str, list[OracleSpec]] = {}
    for task_id, section in manifest.tasks.items():
        spec_path = root / section.oracle_spec
        if not spec_path.is_file():
            raise OraclePackInvalid(f"oracle spec missing for {task_id}: {section.oracle_spec}", detail={})
        try:
            raw_specs = json.loads(spec_path.read_text(encoding="utf-8"))
            specs[task_id] = [OracleSpec.model_validate(s) for s in raw_specs]
        except Exception as exc:  # noqa: BLE001
            raise OraclePackInvalid(f"oracle spec invalid for {task_id}: {exc}", detail={}) from exc

    signature_status = _verify_signature(manifest, release_verification_mode, manifest_sha)
    return OraclePack(manifest=manifest, root=root, manifest_sha256=manifest_sha, files_tree_digest=tree_digest(actual_entries),
                      signature_status=signature_status, specs=specs)


def _verify_signature(manifest: OraclePackManifest, mode: str, manifest_sha: str) -> str:
    if mode == "strict":
        if manifest.signature is None or not manifest.signature:
            raise OraclePackSignatureMissing(
                "oracle pack is unsigned and strict release verification is required; no release may proceed without an approved signature",
                detail={"manifest_sha256": manifest_sha},
            )
        # A signature field is present, but no signing mechanism has been approved for this project.
        # Inventing a verifier would defeat the gate, so verification fails closed here.
        raise SigningMechanismNotApproved(
            "an oracle pack signature is present but no signing mechanism has been approved; refusing to verify with an unapproved scheme",
            detail={"manifest_sha256": manifest_sha, "signature": {k: v for k, v in manifest.signature.items() if k != "value"}},
        )
    if mode == "development":
        return "UNSIGNED_DEVELOPMENT_MODE"
    raise OraclePackSignatureInvalid(f"unknown release verification mode: {mode}", detail={"mode": mode})
