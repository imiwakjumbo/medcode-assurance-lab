"""Task registry: loads the public task pack and verifies every digest (FR-009, FR-011, FR-015).

Loading a pack never executes task code. Only ``*.py`` files are *read* for
digesting; nothing is imported or run.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from ..digests import FileEntry, scan_tree, sha256_file, tree_digest
from ..domain.enums import TaskLifecycleState, TaskVisibility
from ..domain.models import PublicTaskPack, TaskManifest
from ..errors import NotFound, TaskPackInvalid

IGNORED_DIRS = {"__pycache__", ".pytest_cache", ".git"}
IGNORED_SUFFIXES = (".pyc", ".pyo")


def _scan_visible(root: Path) -> list:
    return scan_tree(str(root))


def verify_public_pack(pack_dir: Path, *, enforce_digests: bool = True) -> tuple[PublicTaskPack, list[dict]]:
    """Verify ``pack.json`` and every task manifest it lists. Returns the pack and a list of loaded manifests."""
    pack_path = pack_dir / "pack.json"
    if not pack_path.is_file():
        raise TaskPackInvalid(f"public task pack manifest not found: {pack_path}", detail={})
    try:
        pack = PublicTaskPack.model_validate(json.loads(pack_path.read_text(encoding="utf-8")))
    except Exception as exc:  # noqa: BLE001
        raise TaskPackInvalid(f"public task pack manifest is invalid: {exc}", detail={"path": str(pack_path)}) from exc
    manifests: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for entry in pack.tasks:
        task_file = pack_dir / entry.path
        if not task_file.is_file():
            raise TaskPackInvalid(f"listed task manifest missing: {entry.path}", detail={})
        if enforce_digests:
            actual = sha256_file(str(task_file))
            if actual != entry.sha256:
                raise TaskPackInvalid(f"task manifest digest mismatch: {entry.path}",
                                      detail={"expected": entry.sha256, "actual": actual})
        manifest = load_task(task_file.parent, manifest_path=task_file, enforce_digests=enforce_digests)
        key = (manifest.task_id, manifest.task_version)
        if key in seen:
            raise TaskPackInvalid(f"duplicate task revision in pack: {key}", detail={})
        seen.add(key)
        if manifest.pack_id != pack.pack_id or manifest.pack_version != pack.pack_version:
            raise TaskPackInvalid(f"task {manifest.task_id} declares a different pack than pack.json", detail={})
        manifests.append({"manifest": manifest, "dir": task_file.parent, "sha256": entry.sha256})
    return pack, manifests


def load_task(task_dir: Path, *, manifest_path: Path | None = None, enforce_digests: bool = True) -> TaskManifest:
    """Load one ``task.json`` and verify its baseline/fixture digests against disk. Never executes anything."""
    task_dir = Path(task_dir)
    mpath = manifest_path or (task_dir / "task.json")
    if not mpath.is_file():
        raise TaskPackInvalid(f"task.json not found in {task_dir}", detail={})
    try:
        manifest = TaskManifest.model_validate_json(mpath.read_bytes())
    except Exception as exc:  # noqa: BLE001
        raise TaskPackInvalid(f"task manifest invalid at {mpath}: {exc}", detail={"path": str(mpath)}) from exc
    if enforce_digests:
        problems = verify_task_files(task_dir, manifest)
        if problems:
            raise TaskPackInvalid(f"task {manifest.task_id} files do not match manifest digests", detail={"problems": problems})
    return manifest


def verify_task_files(task_dir: Path, manifest: TaskManifest) -> list[str]:
    """Return a list of digest problems (empty when the tree matches the manifest)."""
    problems: list[str] = []
    for spec, label in ((manifest.baseline, "baseline"), (manifest.fixtures, "fixtures")):
        root = task_dir / spec.path
        if not root.is_dir():
            problems.append(f"{label} directory missing: {spec.path}")
            continue
        actual_entries = [e for e in _scan_visible(root)]
        actual_by_path = {e.path: e for e in actual_entries}
        declared = {f.path: f for f in spec.files}
        for p, f in declared.items():
            a = actual_by_path.get(p)
            if a is None:
                problems.append(f"{label}/{p} declared but missing on disk")
            elif a.sha256 != f.sha256:
                problems.append(f"{label}/{p} digest mismatch")
            elif a.size != f.size:
                problems.append(f"{label}/{p} size mismatch")
        for p in actual_by_path:
            if p not in declared and not p.endswith(IGNORED_SUFFIXES):
                problems.append(f"{label}/{p} present on disk but not declared")
        declared_entries = [FileEntry(f.path, f.sha256, f.size) for f in spec.files]
        if tree_digest(declared_entries) != spec.tree_digest:
            problems.append(f"{label} declared files do not reproduce the manifest tree_digest")
        if tree_digest(actual_entries) != spec.tree_digest:
            problems.append(f"{label} tree digest mismatch")
    issue = task_dir / manifest.issue_description
    if not issue.is_file():
        problems.append(f"issue description missing: {manifest.issue_description}")
    return problems


@dataclass(frozen=True)
class RegisteredTask:
    manifest: TaskManifest
    task_dir: Path
    manifest_sha256: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.manifest.task_id, self.manifest.task_version)


class TaskRegistry:
    """In-memory registry of one verified public pack (the control plane syncs it to PostgreSQL)."""

    def __init__(self, pack_dir: Path, *, heldout_enabled: bool = False) -> None:
        self.pack_dir = Path(pack_dir)
        self.heldout_enabled = heldout_enabled
        self.pack: PublicTaskPack
        self._tasks: dict[tuple[str, str], RegisteredTask] = {}
        self.reload()

    def reload(self) -> None:
        pack, entries = verify_public_pack(self.pack_dir)
        self.pack = pack
        self._tasks = {}
        for e in entries:
            self._tasks[(e["manifest"].task_id, e["manifest"].task_version)] = RegisteredTask(e["manifest"], e["dir"], e["sha256"])

    # -- queries -----------------------------------------------------------
    def list_tasks(self, *, include_heldout: bool | None = None) -> list[RegisteredTask]:
        show_heldout = self.heldout_enabled if include_heldout is None else include_heldout
        out = []
        for t in sorted(self._tasks.values(), key=lambda r: (r.manifest.task_id, r.manifest.task_version)):
            if t.manifest.visibility == TaskVisibility.HELD_OUT and not show_heldout:
                continue
            out.append(t)
        return out

    def latest(self, task_id: str) -> RegisteredTask:
        versions = [t for t in self._tasks.values() if t.manifest.task_id == task_id and
                    (self.heldout_enabled or t.manifest.visibility != TaskVisibility.HELD_OUT)]
        if not versions:
            raise NotFound(f"unknown task: {task_id}", detail={"task_id": task_id})
        # Highest lifecycle precedence first (ACCEPTED > DRAFT > QUARANTINED), then lexicographic version.
        order = {TaskLifecycleState.ACCEPTED: 0, TaskLifecycleState.DRAFT: 1, TaskLifecycleState.QUARANTINED: 2,
                 TaskLifecycleState.REJECTED: 3, TaskLifecycleState.SUPERSEDED: 4}
        versions.sort(key=lambda r: (order.get(r.manifest.lifecycle_state, 9), r.manifest.task_version))
        return versions[0]

    def get(self, task_id: str, task_version: str | None = None) -> RegisteredTask:
        if task_version is None:
            return self.latest(task_id)
        t = self._tasks.get((task_id, task_version))
        if t is None or (t.manifest.visibility == TaskVisibility.HELD_OUT and not self.heldout_enabled):
            raise NotFound("unknown task revision", detail={"task_id": task_id, "task_version": task_version})
        return t

    def __len__(self) -> int:
        return len(self.list_tasks())

    @property
    def pack_digest(self) -> str:
        return sha256_file(str(self.pack_dir / "pack.json"))
