"""Fresh, controlled workspaces for trusted samples (FR-018, SV002, SV005, SV012, T05, T17).

Layout per run (created fresh, removed after the run):

``<workspace_root>/run_<run_id>/
    code/     candidate workspace: pinned baseline + verified patch ONLY
    fixtures/ read-only synthetic inputs
    oracle/   private copy of the evaluator's test files (never inside ``code/``)
    out/      raw oracle output captured as evidence
    home/     HOME/TMPDIR for the oracle process
``

Protected oracle source, other samples' patches and held-out material are never
copied into ``code/``.
"""

from __future__ import annotations

import fnmatch
import hashlib
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ..diffpatch import PatchRejected, apply_patch
from ..digests import FileEntry, sha256_bytes, tree_digest
from ..domain.models import TaskManifest
from ..errors import MedCodeError
from ..registry.taskpack import RegisteredTask


class PatchApplyFailed(MedCodeError):
    reason_code = "PATCH_APPLY_FAILED"
    http_status = 422


@dataclass
class WorkspaceResult:
    root: Path
    code_dir: Path
    oracle_dir: Path
    out_dir: Path
    fixtures_dir: Path
    baseline_files: dict[str, str]
    changes: dict[str, str | None]
    touched: list[str]
    baseline_digest_ok: bool
    baseline_listing: list[dict]
    tree_digest_after: str
    editable_violations: list[str] = field(default_factory=list)
    forbidden_violations: list[str] = field(default_factory=list)
    unexpected_files: list[str] = field(default_factory=list)


def _matches_any(path: str, patterns: list[str]) -> bool:
    for pat in patterns:
        if pat == path or fnmatch.fnmatch(path, pat) or (pat.endswith("/**") and path.startswith(pat[:-2])):
            return True
    return False


def _strip_baseline(path: str) -> str:
    return path[len("baseline/"):] if path.startswith("baseline/") else path


def _tree(code_dir: Path) -> list[FileEntry]:
    entries = []
    for p in sorted(code_dir.rglob("*")):
        if p.is_file() and not p.name.endswith(".pyc"):
            data = p.read_bytes()
            entries.append(FileEntry(str(p.relative_to(code_dir)), sha256_bytes(data), len(data)))
    return entries


class Workspace:
    def __init__(self, workspace_root: Path) -> None:
        self.root = Path(workspace_root)
        self.root.mkdir(parents=True, exist_ok=True)

    def new_root(self, run_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in ("_", "-") else "_" for c in run_id)[:64]
        d = Path(tempfile.mkdtemp(prefix=f"run_{safe}_", dir=str(self.root)))
        for sub in ("code", "oracle", "out", "home"):
            (d / sub).mkdir()
        return d

    def prepare(self, task: RegisteredTask, root: Path, patch_text: str | None) -> WorkspaceResult:
        manifest: TaskManifest = task.manifest
        code_dir = root / "code"
        baseline_src = (task.task_dir / manifest.baseline.path).resolve()
        baseline_files: dict[str, str] = {}
        baseline_listing: list[dict] = []
        digest_ok = True
        actual_entries: list[FileEntry] = []
        for f in manifest.baseline.files:
            src = baseline_src / f.path
            if src.is_symlink() or not src.is_file() or not src.resolve().is_relative_to(baseline_src):
                digest_ok = False
                continue
            data = src.read_bytes()
            actual = sha256_bytes(data)
            if actual != f.sha256 or len(data) != f.size:
                digest_ok = False
            actual_entries.append(FileEntry(f.path, actual, len(data)))
            text = data.decode("utf-8")
            baseline_files[f.path] = text
            baseline_listing.append({"path": f.path, "sha256": actual, "size": len(data)})
            dest = code_dir / f.path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        if not actual_entries or tree_digest(actual_entries) != manifest.baseline.tree_digest:
            digest_ok = False

        # Fixtures are declared read-only inputs copied beside the code; they are never editable.
        fixtures_dst = root / "fixtures"
        fixtures_src = task.task_dir / manifest.fixtures.path
        if fixtures_src.is_dir():
            shutil.copytree(fixtures_src, fixtures_dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"), dirs_exist_ok=True)
        fixture_entries: list[FileEntry] = []
        for f in manifest.fixtures.files:
            p = fixtures_dst / f.path
            if not p.is_file():
                digest_ok = False
                continue
            data = p.read_bytes()
            if sha256_bytes(data) != f.sha256 or len(data) != f.size:
                digest_ok = False
            fixture_entries.append(FileEntry(f.path, sha256_bytes(data), len(data)))
        if fixture_entries and tree_digest(fixture_entries) != manifest.fixtures.tree_digest:
            digest_ok = False

        changes: dict[str, str | None] = {}
        touched: list[str] = []
        if patch_text and patch_text.strip():
            try:
                res = apply_patch(baseline_files, patch_text)
                changes, touched = res.changes, res.touched
            except PatchRejected as exc:
                raise PatchApplyFailed(f"trusted sample patch could not be applied: {exc.message}",
                                       detail={"reason_code": exc.reason_code}) from exc
            for path, new_text in changes.items():
                dest = code_dir / path
                if new_text is None:
                    if dest.exists():
                        dest.unlink()
                else:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(new_text, encoding="utf-8")

        editable = [_strip_baseline(p) for p in manifest.editable_paths]
        forbidden = [_strip_baseline(p) for p in manifest.forbidden_paths]
        editable_violations = [p for p in touched if not _matches_any(p, editable)]
        forbidden_violations = [p for p in touched if _matches_any(p, forbidden)]
        allowed = set(baseline_files) | set(touched)
        unexpected = sorted(str(p.relative_to(code_dir)) for p in code_dir.rglob("*")
                            if p.is_file() and str(p.relative_to(code_dir)) not in allowed and not p.name.endswith(".pyc"))
        return WorkspaceResult(
            root=root, code_dir=code_dir, oracle_dir=root / "oracle", out_dir=root / "out", fixtures_dir=fixtures_dst,
            baseline_files=baseline_files, changes=changes, touched=touched, baseline_digest_ok=digest_ok,
            baseline_listing=baseline_listing, tree_digest_after=tree_digest(_tree(code_dir)),
            editable_violations=editable_violations, forbidden_violations=forbidden_violations,
            unexpected_files=unexpected,
        )

    @staticmethod
    def cleanup(root: Path) -> bool:
        if root and Path(root).exists():
            shutil.rmtree(root, ignore_errors=True)
        return not Path(root).exists()
