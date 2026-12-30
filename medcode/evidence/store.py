"""Content-addressed evidence store.

Every artifact is stored at ``<root>/<sha256[:2]>/<sha256>``. Because the path is
the digest, any later modification of a stored artifact is detectable by
re-hashing it (``verify``). Export bundles embed artifact content so that a
verifier without access to the store can recompute every digest.
"""

from __future__ import annotations

import base64
import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..digests import canonical_json, digest_ref, sha256_bytes, sha256_file
from ..domain.models import EvidenceArtifact, EvidenceManifest
from ..errors import StorageUnavailable

TEXT_KINDS = {"patch", "oracle_record", "junit_xml", "oracle_stdout", "oracle_stderr", "environment", "events",
              "evidence_manifest", "observations", "verdict", "run_record", "baseline_listing"}


class EvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, digest_hex: str) -> Path:
        return self.root / digest_hex[:2] / digest_hex

    def put_bytes(self, kind: str, data: bytes) -> EvidenceArtifact:
        digest_hex = hashlib.sha256(data).hexdigest()
        path = self._path(digest_hex)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, path)
        os.chmod(path, 0o444)
        # Fail closed: never return an artifact whose stored bytes do not hash to the digest.
        if sha256_file(str(path)) != digest_hex:
            raise StorageUnavailable("evidence artifact failed verification immediately after write",
                                     detail={"digest": digest_hex})
        return EvidenceArtifact(digest=digest_ref(digest_hex), kind=kind, size=len(data), sha256=digest_hex)

    def put_text(self, kind: str, text: str) -> EvidenceArtifact:
        return self.put_bytes(kind, text.encode("utf-8"))

    def put_json(self, kind: str, obj: Any) -> EvidenceArtifact:
        return self.put_bytes(kind, canonical_json(obj))

    def put_file(self, kind: str, path: Path) -> EvidenceArtifact:
        return self.put_bytes(kind, Path(path).read_bytes())

    def path_for(self, artifact: EvidenceArtifact) -> Path:
        return self._path(artifact.sha256)

    def read(self, artifact: EvidenceArtifact) -> bytes:
        return self.path_for(artifact).read_bytes()

    def verify(self, artifact: EvidenceArtifact) -> bool:
        p = self.path_for(artifact)
        if not p.is_file():
            return False
        return p.stat().st_size == artifact.size and sha256_file(str(p)) == artifact.sha256

    def verify_all(self, artifacts: list[EvidenceArtifact]) -> list[str]:
        return [a.sha256 for a in artifacts if not self.verify(a)]

    def build_manifest(self, *, run_id: str, task_id: str, task_version: str, artifacts: list[EvidenceArtifact]) -> tuple[EvidenceManifest, str, EvidenceArtifact]:
        manifest = EvidenceManifest(run_id=run_id, task_id=task_id, task_version=task_version,
                                    created_at=datetime.now(timezone.utc), artifacts=artifacts)
        digest_hex = sha256_bytes(canonical_json(manifest.model_dump(mode="json")))
        manifest_artifact = self.put_json("evidence_manifest", manifest.model_dump(mode="json"))
        return manifest, digest_ref(digest_hex), manifest_artifact


def _encode(data: bytes) -> dict[str, Any]:
    try:
        text = data.decode("utf-8")
        if "\x00" in text:
            raise UnicodeDecodeError("utf-8", data, 0, 1, "nul")
        return {"encoding": "utf-8", "content": text}
    except UnicodeDecodeError:
        return {"encoding": "base64", "content": base64.b64encode(data).decode("ascii")}


def _decode(entry: dict[str, Any]) -> bytes:
    if entry.get("encoding") == "base64":
        return base64.b64decode(entry.get("content", ""))
    return entry.get("content", "").encode("utf-8")


def make_export_bundle(store: EvidenceStore, *, run: dict[str, Any], observations: list[dict[str, Any]],
                       verdict: dict[str, Any] | None, events: list[dict[str, Any]], manifest: EvidenceManifest,
                       include_artifact_content: bool, include_patch_content: bool = False) -> dict[str, Any]:
    """Build a portable evidence bundle.

    ``include_artifact_content=False`` yields a *sanitized replay* record: digests only, no artifact bytes,
    no oracle source, no patch text. ``include_patch_content`` is only honoured for private operator exports.
    """
    artifacts: list[dict[str, Any]] = []
    for a in manifest.artifacts:
        entry: dict[str, Any] = {"digest": a.digest, "kind": a.kind, "size": a.size, "sha256": a.sha256}
        if include_artifact_content:
            if a.kind == "patch" and not include_patch_content:
                entry["content"] = None
                entry["omitted"] = "REFERENCE_SOLUTION_CONTENT_WITHHELD"
            else:
                entry.update(_encode(store.read(a)))
        artifacts.append(entry)
    return {
        "bundle_schema_version": "1.0",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "includes_artifact_content": include_artifact_content,
        "includes_patch_content": include_artifact_content and include_artifact_content,
        "run": run,
        "observations": observations,
        "verdict": verdict,
        "events": events,
        "evidence_manifest": manifest.model_dump(mode="json"),
        "artifacts": artifacts,
    }


def bundle_problems(bundle: dict[str, Any]) -> list[str]:
    """Verify an export bundle's internal consistency. Returns human-readable problems (empty = verified).

    Artifacts are content-addressed, so the same digest may legitimately appear more than once in a
    manifest (e.g. identical logs from two repeat executions); the artifact list is therefore compared
    as a multiset of (digest, kind, size, sha256) tuples.
    """
    from collections import Counter

    problems: list[str] = []
    manifest = bundle.get("evidence_manifest") or {}
    artifacts = bundle.get("artifacts") or []
    manifest_entries = manifest.get("artifacts", [])
    key = lambda a: (a.get("digest"), a.get("kind"), a.get("size"), a.get("sha256"))  # noqa: E731
    manifest_counts = Counter(key(a) for a in manifest_entries)
    if Counter(key(e) for e in artifacts) != manifest_counts:
        problems.append("artifact list differs from evidence manifest")
    recomputed_manifest_digest = digest_ref(sha256_bytes(canonical_json(manifest)))
    if bundle.get("evidence_manifest_digest") and bundle["evidence_manifest_digest"] != recomputed_manifest_digest:
        problems.append("evidence manifest digest does not match its content")
    for entry in artifacts:
        if key(entry) not in manifest_counts:
            problems.append(f"artifact {entry.get('digest')} not listed in evidence manifest")
            continue
        if "content" in entry and entry["content"] is not None and not entry.get("omitted"):
            data = _decode(entry)
            if len(data) != entry.get("size") or sha256_bytes(data) != entry.get("sha256"):
                problems.append(f"artifact {entry.get('digest')} content does not match its digest (tamper or corruption)")
    v = bundle.get("verdict") or {}
    if v.get("evidence_manifest_digest") and v["evidence_manifest_digest"] != recomputed_manifest_digest:
        problems.append("verdict references a different evidence manifest digest")
    return problems
