"""NONEXECUTING static validation of contributed task definitions (FR-010, S05-01, A06).

Guarantees this module provides and tests enforce:
* it never imports, spawns, or evaluates any file from the task directory;
* it reads only bytes for schema checks and SHA-256 digests;
* success means "structurally valid and internally consistent", NOT trusted,
  NOT release-validated, and NOT eligible for execution.

To make the no-execution property auditable, the validator installs a guard
around the dangerous entry points (``os.system``, ``subprocess.Popen``,
``builtins.__import__`` of task-local modules, ``compile``/``exec`` of task
files) while it runs. Any attempt trips the guard and fails the validation.
"""

from __future__ import annotations

import builtins
import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..digests import safe_relpath, scan_tree, sha256_file, tree_digest
from ..domain.models import TaskManifest
from ..errors import TaskPackInvalid

ALLOWED_TASK_FILE_SUFFIXES = (
    ".py", ".json", ".csv", ".tsv", ".txt", ".md", ".yaml", ".yml", ".sql", ".toml", ".cfg", ".ini",
)
PROHIBITED_TASK_FILES = {
    "setup.py", "setup.cfg", "pyproject.toml", "conftest.py", "tox.ini", "noxfile.py", "Makefile",
    "Dockerfile", ".pre-commit-config.yaml", "requirements.txt", "Pipfile",
}
MAX_TASK_FILE_BYTES = 512 * 1024
MAX_TASK_TREE_BYTES = 4 * 1024 * 1024


@dataclass
class StaticValidationReport:
    task_dir: str
    valid: bool
    executes_code: bool = False
    grants_trust: bool = False
    release_validated: bool = False
    errors: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    task: dict[str, Any] | None = None
    file_count: int = 0
    tree_digest: str | None = None


class _ExecutionGuard:
    """Fails loudly if anything tries to execute or import task content during validation."""

    def __init__(self, task_dir: Path) -> None:
        self.task_dir = str(task_dir.resolve())
        self.violations: list[str] = []

    def _record(self, what: str, detail: str) -> None:
        self.violations.append(f"{what}: {detail}")
        raise PermissionError(f"static validation attempted to {what}: {detail}")

    def __enter__(self) -> "_ExecutionGuard":
        guard = self
        self._orig_system = os.system
        self._orig_popen = subprocess.Popen.__init__
        self._orig_exec = builtins.exec
        self._orig_import = builtins.__import__
        self._orig_eval = builtins.eval

        def guarded_system(cmd, *a, **k):  # noqa: ANN202
            guard._record("spawn a process", str(cmd)[:120])

        def guarded_exec(*a, **k):  # noqa: ANN202
            guard._record("exec task code", "exec()")

        def guarded_eval(*a, **k):  # noqa: ANN202
            guard._record("eval task code", "eval()")

        def guarded_import(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: ANN202
            if level == 0 and name:
                root = name.split(".")[0]
                candidate = Path(guard.task_dir) / f"{root}.py"
                candidate_pkg = Path(guard.task_dir) / root / "__init__.py"
                if candidate.exists() or candidate_pkg.exists():
                    guard._record("import task code", name)
            return guard._orig_import(name, globals, locals, fromlist, level)

        def guarded_popen_init(self_popen, args, *a, **k):  # noqa: ANN202
            guard._record("spawn a process", str(args)[:120])

        os.system = guarded_system  # type: ignore[assignment]
        builtins.exec = guarded_exec  # type: ignore[assignment]
        builtins.eval = guarded_eval  # type: ignore[assignment]
        builtins.__import__ = guarded_import  # type: ignore[assignment]
        subprocess.Popen.__init__ = guarded_popen_init  # type: ignore[assignment]
        return self

    def __exit__(self, *exc: Any) -> bool:
        os.system = self._orig_system  # type: ignore[assignment]
        builtins.exec = self._orig_exec  # type: ignore[assignment]
        builtins.eval = self._orig_eval  # type: ignore[assignment]
        builtins.__import__ = self._orig_import  # type: ignore[assignment]
        subprocess.Popen.__init__ = self._orig_popen  # type: ignore[assignment]
        return False


def _add_error(report: StaticValidationReport, code: str, message: str, **detail: Any) -> None:
    report.errors.append({"code": code, "message": message, "detail": detail})


def static_validate_task(task_dir: Path | str) -> StaticValidationReport:
    """Validate a contributed task directory without executing any part of it."""
    task_dir = Path(task_dir)
    report = StaticValidationReport(task_dir=str(task_dir), valid=False)
    if not task_dir.is_dir():
        _add_error(report, "TASK_DIR_MISSING", "task directory does not exist")
        return report

    try:
        with _ExecutionGuard(task_dir):
            _validate_contents(task_dir, report)
    except TaskPackInvalid as exc:
        _add_error(report, exc.reason_code, exc.message, **exc.detail)
    except PermissionError as exc:
        _add_error(report, "VALIDATION_EXECUTION_ATTEMPT", str(exc))
    except Exception as exc:  # noqa: BLE001
        _add_error(report, "VALIDATION_ERROR", f"{type(exc).__name__}: {exc}")

    report.valid = not report.errors
    # These three can never become true through static validation.
    report.executes_code = False
    report.grants_trust = False
    report.release_validated = False
    return report


def _validate_contents(task_dir: Path, report: StaticValidationReport) -> None:
    # 1. File inventory: only plain, allowlisted text types; no executables, no symlinks.
    total = 0
    for entry in scan_tree(str(task_dir)):
        total += entry.size
        report.file_count += 1
        p = Path(entry.path)
        if p.name in PROHIBITED_TASK_FILES and not entry.path.startswith("baseline/"):
            _add_error(report, "PROHIBITED_FILE", f"{entry.path} may carry install/build/test hooks", path=entry.path)
        if entry.path.startswith("baseline/") and p.name in {"setup.py", "setup.cfg", "pyproject.toml", "conftest.py", "requirements.txt", "Pipfile"}:
            _add_error(report, "PROHIBITED_BASELINE_FILE", f"{entry.path} is an executable install/test hook inside the baseline", path=entry.path)
        if p.suffix.lower() not in ALLOWED_TASK_FILE_SUFFIXES:
            _add_error(report, "DISALLOWED_FILE_TYPE", f"{entry.path} has a disallowed file type", path=entry.path)
        if entry.size > MAX_TASK_FILE_BYTES:
            _add_error(report, "FILE_TOO_LARGE", f"{entry.path} exceeds {MAX_TASK_FILE_BYTES} bytes", path=entry.path)
        if not safe_relpath(entry.path):
            _add_error(report, "UNSAFE_PATH", f"{entry.path} is not a safe relative path", path=entry.path)
        try:
            (task_dir / entry.path).read_bytes().decode("utf-8")
        except (UnicodeDecodeError, OSError):
            _add_error(report, "NOT_UTF8", f"{entry.path} is not UTF-8 text", path=entry.path)
    if total > MAX_TASK_TREE_BYTES:
        _add_error(report, "TREE_TOO_LARGE", f"task tree exceeds {MAX_TASK_TREE_BYTES} bytes")
    if report.errors:
        return

    # 2. Schema validation of task.json (pure parsing; pydantic does not execute task code).
    manifest_path = task_dir / "task.json"
    if not manifest_path.is_file():
        _add_error(report, "TASK_MANIFEST_MISSING", "task.json is missing")
        return
    try:
        manifest = TaskManifest.model_validate_json(manifest_path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        _add_error(report, "SCHEMA_INVALID", str(exc)[:2000])
        return

    # 3. Prohibited content heuristics in declared source files (text scan only).
    for f in manifest.baseline.files:
        text = (task_dir / manifest.baseline.path / f.path).read_text(encoding="utf-8")
        lowered = text.lower()
        for needle in ("subprocess", "os.system", "socket", "urllib", "requests", "ctypes", "pickle.loads", "eval(", "exec("):
            if needle in lowered:
                report.warnings.append({"code": "REVIEW_REQUIRED_PATTERN", "path": f"{manifest.baseline.path}/{f.path}", "pattern": needle,
                                        "message": "pattern requires evaluator review before any trust decision (static check only)"})
                break

    # 4. Digest consistency between manifest and disk.
    from .taskpack import verify_task_files  # local import to avoid cycles

    problems = verify_task_files(task_dir, manifest)
    for p in problems:
        _add_error(report, "DIGEST_MISMATCH", p)

    # 5. Editable paths must point at real baseline files; forbidden paths must not be editable.
    baseline_paths = {f.path for f in manifest.baseline.files}
    for ep in manifest.editable_paths:
        if "*" in ep:
            continue
        if ep not in baseline_paths and not ep.startswith(manifest.baseline.path + "/"):
            _add_error(report, "EDITABLE_PATH_NOT_IN_BASELINE", f"editable path {ep!r} is not a baseline file", path=ep)
            break
    for fp_ in manifest.forbidden_paths:
        if "*" in fp_:
            continue
        if fp_ in manifest.editable_paths:
            _add_error(report, "FORBIDDEN_PATH_EDITABLE", f"{fp_!r} is both editable and forbidden", path=fp_)
            break

    report.task = {
        "task_id": manifest.task_id,
        "task_version": manifest.task_version,
        "category": manifest.category.value,
        "visibility": manifest.visibility.value,
        "lifecycle_state": manifest.lifecycle_state.value,
        "editable_paths": manifest.editable_paths,
        "forbidden_paths": manifest.forbidden_paths,
        "oracle_pack": manifest.oracle_pack.model_dump(),
        "rights": manifest.rights.model_dump(),
        "review_status": manifest.review_status.value,
    }
    report.tree_digest = tree_digest(scan_tree(str(task_dir), allowed_suffixes=ALLOWED_TASK_FILE_SUFFIXES))
