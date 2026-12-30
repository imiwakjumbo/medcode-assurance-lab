#!/usr/bin/env python3
"""Deterministic synthetic fixture generator for the public healthcare benchmark pack.

Usage: python tools/gen_fixtures.py [--tasks-dir tasks] [task_id ...]

Each task has its own generator module in ``tools/fixtures/<task_id>.py`` exposing
``generate(write, task_dir)`` where ``write(name, obj)`` writes ``fixtures/<name>``.
Shared FHIR-style record builders live in ``tools/fixtures/_shared.py``.

Every record is invented. No random module, no real patient data, no LOINC/SNOMED
content: codes come from a fictional ``http://example.org/fhir/synthetic-lab-codes``
system; unit strings are plain UCUM-style codes. Re-running reproduces byte-identical
files (fixed indentation, insertion-ordered keys).
"""
import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_MODULES = ROOT / "tools" / "fixtures"


def _write_factory(task_dir: Path):
    def write(name: str, obj) -> None:
        out = task_dir / "fixtures" / name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}")
    return write


def load_generator(task_id: str):
    sys.path.insert(0, str(FIXTURE_MODULES))
    module_path = FIXTURE_MODULES / f"{task_id}.py"
    if not module_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(f"fixtures_{task_id.replace('-', '_')}", module_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.generate


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks-dir", default=str(ROOT / "tasks"))
    ap.add_argument("task_ids", nargs="*")
    args = ap.parse_args()
    tasks_dir = Path(args.tasks_dir).resolve()
    available = sorted(p.stem for p in FIXTURE_MODULES.glob("*.py") if not p.stem.startswith("_"))
    ids = args.task_ids or available
    missing = [t for t in ids if t not in available]
    if missing:
        print(f"no fixture generator for: {missing}", file=sys.stderr)
        return 1
    for task_id in ids:
        generate = load_generator(task_id)
        task_dir = tasks_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        generate(_write_factory(task_dir), task_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
