"""Recorded demonstrations (D03, FR-036, FR-037, S04-05).

A demonstration is a *sanitized replay* of a real run: run record, events,
observations (oracle ids/outcomes/evaluator descriptions), verdicts and evidence
digests. It never contains oracle source, patch text, held-out material or
secrets. Every replay is labelled ``RECORDED REPLAY`` and carries a
``PUBLIC``/``HELD_OUT`` classification; replays are never counted as new runs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..errors import NotFound

INDEX_NAME = "index.json"
REPLAY_LABEL = "RECORDED REPLAY"


class DemoService:
    def __init__(self, demos_dir: Path) -> None:
        self.demos_dir = Path(demos_dir)

    def index(self) -> list[dict[str, Any]]:
        p = self.demos_dir / INDEX_NAME
        if not p.is_file():
            return []
        data = json.loads(p.read_text(encoding="utf-8"))
        return list(data.get("demos", []))

    def get(self, demo_id: str) -> dict[str, Any]:
        for d in self.index():
            if d.get("demo_id") == demo_id:
                full = self.demos_dir / d["file"]
                if full.is_file():
                    return json.loads(full.read_text(encoding="utf-8"))
        raise NotFound("demonstration not found", detail={"demo_id": demo_id})

    def summaries(self) -> list[dict[str, Any]]:
        out = []
        for d in self.index():
            out.append({**d, "label": REPLAY_LABEL, "is_replay": True})
        return sorted(out, key=lambda x: (x.get("task_id", ""), x.get("verdict", ""), x.get("demo_id", "")))

    def import_all(self, repo, storage_root: str) -> dict[str, int]:
        imported = skipped = 0
        for d in self.index():
            demo = self.get(d["demo_id"])
            bundle = demo.get("bundle") or {}
            run = bundle.get("run") or {}
            if not run:
                continue
            if repo.import_replay({**bundle, "source": f"demo:{d['demo_id']}"}, storage_root=storage_root):
                repo.audit(actor="demo-import", role="system", action="replay.import", resource_type="run", resource_id=run["run_id"],
                           detail={"demo_id": d["demo_id"], "label": REPLAY_LABEL, "classification": demo.get("classification")})
                imported += 1
            else:
                skipped += 1
        return {"imported": imported, "skipped": skipped}


def write_demo(demos_dir: Path, *, demo_id: str, bundle: dict[str, Any], task: dict[str, Any], sample: dict[str, Any],
               recorded_at: str, classification: str = "PUBLIC", notes: str = "") -> dict[str, Any]:
    """Write one sanitized replay file and refresh the index. Artifact content is stripped defensively."""
    demos_dir = Path(demos_dir)
    demos_dir.mkdir(parents=True, exist_ok=True)
    sanitized_bundle = json.loads(json.dumps(bundle))
    sanitized_bundle["includes_artifact_content"] = False
    sanitized_bundle["includes_patch_content"] = False
    for a in sanitized_bundle.get("artifacts", []):
        a.pop("content", None)
    run = sanitized_bundle.get("run", {})
    run.pop("client_request_id", None)
    verdict = (sanitized_bundle.get("verdict") or {}).get("verdict")
    doc = {
        "demo_schema_version": "1.0",
        "demo_id": demo_id,
        "label": REPLAY_LABEL,
        "classification": classification,
        "recorded_at": recorded_at,
        "source_run_id": run.get("run_id"),
        "sanitized": True,
        "sanitization": {"artifact_content_included": False, "patch_content_included": False, "oracle_source_included": False,
                         "held_out_material_included": False},
        "notes": notes,
        "task": task,
        "sample": sample,
        "bundle": sanitized_bundle,
    }
    file_name = f"{demo_id}.json"
    (demos_dir / file_name).write_text(json.dumps(doc, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    index_path = demos_dir / INDEX_NAME
    index: dict[str, Any] = json.loads(index_path.read_text(encoding="utf-8")) if index_path.is_file() else {"schema_version": "1.0", "demos": []}
    index["demos"] = [d for d in index.get("demos", []) if d.get("demo_id") != demo_id]
    index["demos"].append({
        "demo_id": demo_id, "file": file_name, "label": REPLAY_LABEL, "classification": classification,
        "source_run_id": run.get("run_id"),
        "task_id": task.get("task_id"), "task_version": task.get("task_version"), "category": task.get("category"),
        "sample_id": sample.get("sample_id"), "sample_kind": sample.get("kind"), "intended_outcome": sample.get("intended_outcome"),
        "verdict": verdict, "reason_code": (sanitized_bundle.get("verdict") or {}).get("reason_code"),
        "recorded_at": recorded_at,
    })
    index["generated_at"] = datetime.now(timezone.utc).isoformat()
    index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    return doc
