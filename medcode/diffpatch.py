"""Strict unified-diff applier used only for verified trusted-sample patches.

The applier is deliberately conservative: it accepts plain text unified diffs
with ``a/`` and ``b/`` prefixes, exact context matching, and refuses anything it
does not fully understand (binary patches, traversal paths, ambiguous hunks).
A rejected hunk is a hard failure: partial application never occurs because the
new tree is computed fully in memory before anything is written.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .digests import safe_relpath

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class PatchRejected(Exception):
    """Raised when a diff cannot be applied safely. Carries a machine-readable reason."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(f"{reason_code}: {message}")
        self.reason_code = reason_code
        self.message = message


@dataclass
class _Hunk:
    old_start: int  # 1-based
    old_len: int
    new_start: int
    new_len: int
    lines: list[tuple[str, str]] = field(default_factory=list)  # (tag, text) tag in {' ', '-', '+'}


@dataclass
class FilePatch:
    path: str
    old_path: str | None
    hunks: list[_Hunk] = field(default_factory=list)
    is_new: bool = False
    is_delete: bool = False


def _strip_prefix(p: str) -> str:
    if p.startswith("a/") or p.startswith("b/"):
        return p[2:]
    return p


def parse_unified_diff(diff_text: str) -> list[FilePatch]:
    if not diff_text.strip():
        return []
    if _CTRL_RE.search(diff_text) and "GIT binary patch" in diff_text:
        raise PatchRejected("BINARY_PATCH_UNSUPPORTED", "binary patches are not accepted")
    if "GIT binary patch" in diff_text:
        raise PatchRejected("BINARY_PATCH_UNSUPPORTED", "binary patches are not accepted")
    if "\r\n" in diff_text:
        diff_text = diff_text.replace("\r\n", "\n")
    lines = diff_text.split("\n")
    patches: list[FilePatch] = []
    i = 0
    n = len(lines)

    def _safe(p: str, what: str) -> str:
        if p != "/dev/null" and not safe_relpath(p):
            raise PatchRejected("UNSAFE_PATH", f"{what} path is not a safe relative path: {p!r}")
        return p

    while i < n:
        line = lines[i]
        if line.startswith("--- "):
            old = _safe(_strip_prefix(line[4:].split("\t")[0].strip()), "old")
            if i + 1 >= n or not lines[i + 1].startswith("+++ "):
                raise PatchRejected("MALFORMED_DIFF", "'---' header without matching '+++' header")
            new = _safe(_strip_prefix(lines[i + 1][4:].split("\t")[0].strip()), "new")
            i += 2
            fp = FilePatch(path=new if new != "/dev/null" else old, old_path=None if old == "/dev/null" else old)
            fp.is_new = old == "/dev/null"
            fp.is_delete = new == "/dev/null"
            # Skip extended header lines such as "new file mode 100644".
            while i < n and not lines[i].startswith("@@") and (lines[i].startswith(("new file", "deleted file", "index ", "old mode", "new mode", "similarity", "rename ")) or lines[i] == ""):
                if lines[i] == "":
                    break
                i += 1
            while i < n and lines[i].startswith("@@"):
                m = _HUNK_RE.match(lines[i])
                if not m:
                    raise PatchRejected("MALFORMED_DIFF", f"bad hunk header: {lines[i]!r}")
                hunk = _Hunk(int(m.group(1)), int(m.group(2) or 1), int(m.group(3)), int(m.group(4) or 1))
                i += 1
                consumed_old = consumed_new = 0
                while i < n and (consumed_old < hunk.old_len or consumed_new < hunk.new_len):
                    l = lines[i]
                    if l.startswith("\\"):
                        raise PatchRejected("NO_NEWLINE_UNSUPPORTED", "\\ No newline at end of file markers are not supported")
                    tag, text = (l[0], l[1:]) if l else (" ", "")
                    if tag not in (" ", "-", "+"):
                        raise PatchRejected("MALFORMED_DIFF", f"unexpected line inside hunk: {l!r}")
                    if tag in (" ", "-"):
                        consumed_old += 1
                    if tag in (" ", "+"):
                        consumed_new += 1
                    hunk.lines.append((tag, text))
                    i += 1
                if consumed_old != hunk.old_len or consumed_new != hunk.new_len:
                    raise PatchRejected("MALFORMED_DIFF", "hunk line counts do not match header")
                fp.hunks.append(hunk)
            if not fp.hunks and not (fp.is_new or fp.is_delete):
                raise PatchRejected("MALFORMED_DIFF", f"file header for {fp.path} has no hunks")
            patches.append(fp)
        elif line.strip() == "" or line.startswith("diff --git") or line.startswith("index "):
            i += 1
        else:
            raise PatchRejected("MALFORMED_DIFF", f"unexpected line: {line!r}")
    return patches


def _apply_hunks(old_lines: list[str], hunks: list[_Hunk]) -> list[str]:
    out: list[str] = []
    cursor = 0  # index into old_lines of next unconsumed line
    for hunk in hunks:
        ctx_old = [(t, x) for t, x in hunk.lines if t in (" ", "-")]
        ctx_text = [x for _, x in ctx_old]
        pos = hunk.old_start - 1
        if hunk.old_len == 0:
            pos = max(pos, 0)

        def _match(at: int) -> bool:
            return 0 <= at and at + len(ctx_text) <= len(old_lines) and old_lines[at:at + len(ctx_text)] == ctx_text

        if not _match(pos):
            # Search near the declared position for a unique exact context match.
            candidates = [c for c in range(max(cursor, 0), len(old_lines) - len(ctx_text) + 1) if _match(c)] if ctx_text else []
            if len(ctx_text) == 0:
                # pure insertion with no context: trust the declared position only
                candidates = [pos] if 0 <= pos <= len(old_lines) else []
            if len(candidates) != 1:
                raise PatchRejected(
                    "CONTEXT_MISMATCH" if not candidates else "AMBIGUOUS_CONTEXT",
                    f"context for hunk at line {hunk.old_start} {'not found' if not candidates else 'is ambiguous'}",
                )
            pos = candidates[0]
        if pos < cursor:
            raise PatchRejected("OVERLAPPING_HUNKS", "hunks overlap or are out of order")
        out.extend(old_lines[cursor:pos])
        k = 0
        for tag, text in hunk.lines:
            if tag == " ":
                if old_lines[pos + k] != text:
                    raise PatchRejected("CONTEXT_MISMATCH", "context line differs")
                out.append(text)
                k += 1
            elif tag == "-":
                if old_lines[pos + k] != text:
                    raise PatchRejected("CONTEXT_MISMATCH", "removed line differs")
                k += 1
            else:
                out.append(text)
        cursor = pos + k
    out.extend(old_lines[cursor:])
    return out


@dataclass
class ApplyResult:
    changes: dict[str, str | None]  # path -> new text (None = deleted)
    touched: list[str]


def apply_patch(baseline: dict[str, str], diff_text: str) -> ApplyResult:
    """Return the full set of file changes; raises ``PatchRejected`` on any problem. Never writes to disk."""
    patches = parse_unified_diff(diff_text)
    if not patches:
        return ApplyResult(changes={}, touched=[])
    changes: dict[str, str | None] = {}
    seen: set[str] = set()
    for fp in patches:
        if fp.path in seen:
            raise PatchRejected("DUPLICATE_FILE", f"multiple patches for {fp.path}")
        seen.add(fp.path)
        if fp.is_new:
            if fp.path in baseline:
                raise PatchRejected("FILE_EXISTS", f"cannot create {fp.path}: already exists in baseline")
            old_lines: list[str] = []
        else:
            if fp.path not in baseline:
                raise PatchRejected("FILE_NOT_FOUND", f"{fp.path} is not part of the pinned baseline")
            text = baseline[fp.path]
            old_lines = text.split("\n")
            if old_lines and old_lines[-1] == "":
                old_lines.pop()  # trailing newline
            else:
                raise PatchRejected("NO_TRAILING_NEWLINE", f"{fp.path} does not end with a newline")
        new_lines = _apply_hunks(old_lines, fp.hunks)
        if fp.is_delete:
            if new_lines:
                raise PatchRejected("DELETE_NOT_EMPTY", f"deletion of {fp.path} leaves content")
            changes[fp.path] = None
        else:
            changes[fp.path] = "\n".join(new_lines) + "\n"
    return ApplyResult(changes=changes, touched=sorted(changes))
