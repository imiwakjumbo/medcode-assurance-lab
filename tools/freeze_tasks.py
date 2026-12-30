#!/usr/bin/env python3
"""Freeze task manifests: fill digests and write tasks/pack.json.

Usage: python tools/freeze_tasks.py [--pack-dir tasks] [--protected-dir DIR]

For every ``<task_dir>/task.json`` this tool:
  * recomputes baseline and fixture file digests and tree digests,
  * pins the oracle pack manifest digest declared for the task (from the protected
    pack directory, which this tool only READS),
  * never executes task code.

It then writes ``tasks/pack.json`` listing every frozen manifest with its digest.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medcode.digests import FileEntry, scan_tree, sha256_file, tree_digest  # noqa: E402
from medcode.domain.models import TaskManifest  # noqa: E402

IGNORED = ("__pycache__", ".pytest_cache")


def freeze(task_dir: Path, protected_dir: Path | None) -> tuple[str, str]:
    mpath = task_dir / "task.json"
    raw = json.loads(mpath.read_text(encoding="utf-8"))
    for key in ("baseline", "fixtures"):
        spec = raw[key]
        root = task_dir / spec["path"]
        entries = [e for e in scan_tree(str(root)) if not any(part.endswith(IGNORED) for part in e.path.split("/")) and not e.path.endswith(".pyc")]
        spec["files"] = [{"path": e.path, "sha256": e.sha256, "size": e.size} for e in sorted(entries, key=lambda e: e.path)]
        spec["tree_digest"] = tree_digest(entries)
    if protected_dir is not None:
        ref = raw["oracle_pack"]
        pack_json = protected_dir / "oracle_packs" / ref["pack_id"] / ref["version"] / "pack.json"
        if pack_json.is_file():
            ref["digest"] = "sha256:" + sha256_file(str(pack_json))
    manifest = TaskManifest.model_validate(raw)  # schema check before writing
    text = json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n"
    mpath.write_text(text, encoding="utf-8")
    return manifest.task_id, sha256_file(str(mpath))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack-dir", default=str(ROOT / "tasks"))
    ap.add_argument("--protected-dir", default=None)
    args = ap.parse_args()
    pack_dir = Path(args.pack_dir).resolve()
    protected_dir = Path(args.protected_dir).resolve() if args.protected_dir else None
    tasks = []
    for task_dir in sorted(p for p in pack_dir.iterdir() if p.is_dir() and (p / "task.json").is_file()):
        task_id, digest = freeze(task_dir, protected_dir)
        tasks.append({"path": f"{task_dir.name}/task.json", "sha256": digest, "size": (task_dir / "task.json").stat().st_size})
        print(f"froze {task_id:<8} {digest[:16]}")
    # Pack identity comes from the first task (all tasks must agree; verified on load).
    first = json.loads((pack_dir / tasks[0]["path"]).read_text(encoding="utf-8")) if tasks else {}
    pack = {"schema_version": "1.0", "pack_id": first.get("pack_id", "public-healthcare-v1"),
            "pack_version": first.get("pack_version", "1.0.0"), "classification": "PUBLIC",
            "policy_version": "1", "tasks": tasks}
    (pack_dir / "pack.json").write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {pack_dir / 'pack.json'} with {len(tasks)} task(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
