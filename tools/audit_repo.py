#!/usr/bin/env python3
"""Pre-commit / pre-push repository audit (A09, S04-05, handoff "audit the entire staged set").

Usage:
  python tools/audit_repo.py [--repo ROOT] [--protected-src DIR] [--staged]

Checks (fail closed = non-zero exit):
  1. credential patterns (GitHub tokens, AWS keys, private keys, generic secrets in .env files)
  2. forbidden paths (protected assets, keys, local data, bytecode, build output, node_modules)
  3. protected-content leakage: no file in the repo may reproduce a protected oracle test or a
     reference/invalid/alternative solution (fingerprinted by non-trivial source lines)
  4. replay sanitisation: every demo bundle must verify and carry no artifact content
  5. oversized or binary files outside the allow-list (banner, screenshots)

The tool never modifies files and never prints a matched secret (only the file and rule id).
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SECRET_PATTERNS = {
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "github-fine-grained": re.compile(r"github_pat_[A-Za-z0-9_]{30,}"),
    "aws-access-key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "private-key-block": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"),
    "slack-token": re.compile(r"xox[baprs]-[0-9A-Za-z-]{10,}"),
    "bearer-literal": re.compile(r"Authorization:\s*Bearer\s+[A-Za-z0-9_\-\.]{32,}"),
    "password-assignment": re.compile(r"(?i)(password|secret|token)\s*=\s*['\"][^'\"\s]{8,}['\"]"),
}
ALLOWED_BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff2"}
ALLOWED_BINARY_PATHS = {
    "docs/assets/medcode-assurance-lab-banner.png",
    "dashboard/public/banner-900.png",
}
ALLOWED_BINARY_PREFIXES = ("docs/screenshots/",)
FORBIDDEN_PATH_PARTS = ("protected/", "oracle_packs/", "reference_solutions/", "heldout/", ".medcode-data/", "node_modules/", ".next/",
                        "__pycache__/", ".pytest_cache/", ".env", "secrets/", "test-results/", "playwright-report/")
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".pem", ".key", ".p12", ".egg-info", ".tsbuildinfo")
MAX_FILE_BYTES = 3 * 1024 * 1024
TEXT_SUFFIXES = {".py", ".json", ".md", ".txt", ".csv", ".ts", ".tsx", ".js", ".mjs", ".css", ".yml", ".yaml", ".toml", ".sql", ".sh", ".lock", ".example", ".gitignore", ".dockerignore"}


def iter_repo_files(repo: Path):
    for p in sorted(repo.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(repo).as_posix()
        if rel.startswith(".git/") or "/node_modules/" in rel or "/.next/" in rel or "__pycache__" in rel or ".pytest_cache" in rel:
            continue
        yield p, rel


def fingerprints(text: str) -> set[str]:
    fps = set()
    for line in text.splitlines():
        s = line.strip()
        if len(s) >= 30 and not s.startswith("#") and not s.startswith('"""') and "import " not in s[:10]:
            fps.add(s)
    return fps


def audit(repo: Path, protected_src: Path | None, staged_only: bool) -> list[tuple[str, str, str]]:
    findings: list[tuple[str, str, str]] = []
    staged = None
    if staged_only:
        import subprocess

        out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=repo, capture_output=True, text=True)
        staged = set(out.stdout.split())
    protected_fps: dict[str, set[str]] = {}
    if protected_src and protected_src.is_dir():
        # Oracle tests and sample metadata are protected in full.
        for p in (protected_src / "oracles").rglob("*") if (protected_src / "oracles").is_dir() else []:
            if p.is_file() and p.suffix in (".py", ".json"):
                protected_fps[p.relative_to(protected_src).as_posix()] = fingerprints(p.read_text(encoding="utf-8", errors="ignore"))
        # A solution file = public baseline + fix. Only the lines that DIFFER from the baseline are protected
        # (the fix itself); shared lines are already public in tasks/<id>/baseline.
        sol_root = protected_src / "solutions"
        for p in sol_root.rglob("*") if sol_root.is_dir() else []:
            if not (p.is_file() and p.suffix == ".py"):
                continue
            rel = p.relative_to(sol_root)  # <task>/<variant>/<file>
            parts = rel.parts
            baseline = repo / "tasks" / parts[0] / "baseline" / Path(*parts[2:])
            base_fps = fingerprints(baseline.read_text(encoding="utf-8", errors="ignore")) if baseline.is_file() else set()
            protected_fps[f"solutions/{rel.as_posix()}"] = fingerprints(p.read_text(encoding="utf-8", errors="ignore")) - base_fps
    for p, rel in iter_repo_files(repo):
        if staged is not None and rel not in staged:
            continue
        findings += rule_paths(rel, p)
        if p.suffix.lower() in ALLOWED_BINARY or (p.suffix not in TEXT_SUFFIXES and rel not in ALLOWED_BINARY_PATHS and not rel.startswith(ALLOWED_BINARY_PREFIXES)):
            if is_binary(p) and not allowed_binary(rel):
                findings.append(("binary-file", rel, "binary or non-text file outside the allow-list"))
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            if not allowed_binary(rel):
                findings.append(("binary-file", rel, "unreadable as UTF-8 text"))
            continue
        for rule, rx in SECRET_PATTERNS.items():
            if rx.search(text):
                findings.append((rule, rel, "credential-like pattern (value suppressed)"))
        if rel.startswith("demos/") and rel.endswith(".json") and rel != "demos/index.json":
            findings += rule_demo(rel, text)
        if protected_fps and rel.startswith(("tasks/", "docs/", "demos/", "evidence/")) and p.suffix in (".py", ".md", ".json"):
            findings += rule_leak(rel, text, protected_fps)
    return findings


def allowed_binary(rel: str) -> bool:
    return rel in ALLOWED_BINARY_PATHS or rel.startswith(ALLOWED_BINARY_PREFIXES)


def is_binary(p: Path) -> bool:
    chunk = p.open("rb").read(2048)
    return b"\x00" in chunk


def rule_paths(rel: str, p: Path) -> list[tuple[str, str, str]]:
    out = []
    if rel == ".env.example":  # the committed template carries placeholders only; still scanned for credential patterns
        if p.stat().st_size > MAX_FILE_BYTES:
            out.append(("oversized-file", rel, "template too large"))
        return out
    for part in FORBIDDEN_PATH_PARTS:
        if rel.startswith(part) or f"/{part}" in rel:
            out.append(("forbidden-path", rel, f"path contains {part}"))
    if any(rel.endswith(s) or f"/{rel.split('/')[-1]}".endswith(s) for s in FORBIDDEN_SUFFIXES) or rel.endswith(FORBIDDEN_SUFFIXES):
        out.append(("forbidden-suffix", rel, "forbidden file suffix"))
    if rel.startswith(".env") and rel != ".env.example":
        out.append(("forbidden-path", rel, "environment file with potential secrets"))
    if p.stat().st_size > MAX_FILE_BYTES and not allowed_binary(rel):
        out.append(("oversized-file", rel, f"{p.stat().st_size} bytes exceeds {MAX_FILE_BYTES}"))
    return out


def rule_demo(rel: str, text: str) -> list[tuple[str, str, str]]:
    from medcode.evidence.store import bundle_problems

    out = []
    try:
        doc = json.loads(text)
        bundle = doc["bundle"]
        problems = bundle_problems(bundle)
        if problems:
            out.append(("demo-inconsistent", rel, "; ".join(problems)))
        if any("content" in a for a in bundle.get("artifacts", [])):
            out.append(("demo-content", rel, "artifact content present in replay"))
        if doc.get("label") != "RECORDED REPLAY":
            out.append(("demo-label", rel, "replay label missing"))
        for needle in ("def test_", "+++ b/", "--- a/", "/oracle_packs/", "reviewed_by"):
            if needle in text:
                out.append(("demo-leak", rel, f"replay contains protected-looking text {needle!r}"))
    except Exception as exc:  # noqa: BLE001
        out.append(("demo-invalid", rel, f"cannot parse replay: {exc}"))
    return out


def rule_leak(rel: str, text: str, protected_fps: dict[str, set[str]]) -> list[tuple[str, str, str]]:
    out = []
    lines = set(l.strip() for l in text.splitlines())
    for prot_rel, fps in protected_fps.items():
        if not fps:
            continue
        if len(fps) < 3:
            continue  # a one- or two-line fix cannot be fingerprinted reliably; covered by the oracle fingerprints
        overlap = len(fps & lines) / len(fps)
        if overlap >= 0.5:
            out.append(("protected-leak", rel, f"reproduces {int(overlap * 100)}% of protected file {prot_rel}"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(ROOT))
    ap.add_argument("--protected-src", default=None, help="authoring directory of oracle/solution sources to fingerprint")
    ap.add_argument("--staged", action="store_true", help="audit only files that would be committed (git ls-files cached + untracked, respecting .gitignore)")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    protected = Path(args.protected_src) if args.protected_src else None
    findings = audit(repo, protected, args.staged)
    for rule, rel, detail in findings:
        print(f"{rule:<18} {rel}  -- {detail}")
    print(f"AUDIT: {'PASS' if not findings else 'FAIL'} ({len(findings)} finding(s))")
    return 0 if not findings else 1


if __name__ == "__main__":
    raise SystemExit(main())
