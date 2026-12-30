"""Content digests used everywhere for integrity (NFR-007).

All digests are SHA-256 and are written as ``sha256:<hex>``. Tree digests are
computed over a canonical listing ``"<sha256 of file>  <relative path>\\n"``
sorted by relative path, so that the same set of file contents always yields the
same digest regardless of filesystem ordering or mtimes.
"""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from typing import Any, Iterable

DIGEST_PREFIX = "sha256:"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def digest_ref(hex_digest: str) -> str:
    return f"{DIGEST_PREFIX}{hex_digest}"


def is_digest_ref(value: str) -> bool:
    if not isinstance(value, str) or not value.startswith(DIGEST_PREFIX):
        return False
    tail = value[len(DIGEST_PREFIX):]
    return len(tail) == 64 and all(c in "0123456789abcdef" for c in tail)


def canonical_json(obj: Any) -> bytes:
    """Deterministic JSON encoding: sorted keys, compact separators, UTF-8."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def canonical_json_digest(obj: Any) -> str:
    return digest_ref(sha256_bytes(canonical_json(obj)))


@dataclass(frozen=True)
class FileEntry:
    path: str  # POSIX relative path, no leading "./"
    sha256: str  # hex without prefix
    size: int


def safe_relpath(path: str) -> bool:
    """True when *path* is a safe relative POSIX path (no traversal, no absolute, no symlink component semantics)."""
    if not path or path.startswith("/") or "\\" in path:
        return False
    if path.startswith("./") or path.endswith("/"):
        return False
    parts = path.split("/")
    return all(p not in ("", ".", "..") for p in parts)


def tree_digest(entries: Iterable[FileEntry]) -> str:
    lines = sorted(f"{e.sha256}  {e.path}\n" for e in entries)
    return digest_ref(sha256_text("".join(lines)))


IGNORED_DIRS = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".git", "node_modules"})
IGNORED_SUFFIXES = (".pyc", ".pyo")


def scan_tree(root: str, prefix: str = "", allowed_suffixes: tuple[str, ...] | None = None) -> list[FileEntry]:
    """Scan a directory tree and return file entries (regular files only; symlinks raise).

    Bytecode caches and tool caches are never part of a task tree digest.
    """
    entries: list[FileEntry] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for d in dirnames:
            full = os.path.join(dirpath, d)
            if os.path.islink(full):
                raise ValueError(f"symlink directory is not allowed in task trees: {full}")
        for name in sorted(filenames):
            if name.endswith(IGNORED_SUFFIXES):
                continue
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                raise ValueError(f"symlink file is not allowed in task trees: {full}")
            if not os.path.isfile(full):
                continue
            rel = os.path.relpath(full, root)
            rel_posix = rel.replace(os.sep, "/")
            if allowed_suffixes is not None and not rel_posix.endswith(allowed_suffixes):
                continue
            entries.append(FileEntry(path=rel_posix, sha256=sha256_file(full), size=os.path.getsize(full)))
    if prefix:
        entries = [FileEntry(path=f"{prefix}/{e.path}", sha256=e.sha256, size=e.size) for e in entries]
    return entries


def dir_tree_digest(root: str) -> str:
    return tree_digest(scan_tree(root))
