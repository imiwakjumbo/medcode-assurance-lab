#!/usr/bin/env python3
"""Build protected oracle packs and trusted-sample artifacts from an AUTHORING directory, and
write the public allowlists (digests only) into the repository.

This tool contains no protected content. It READS the authoring directory, which lives
outside the repository, and WRITES:

  <protected>/oracle_packs/<pack_id>/<version>/pack.json          (+ per-task oracles.json and tests/)
  <protected>/samples/<sample_id>.json                             (trusted sample artifacts, unified diffs)
  <protected>/reference_solutions/<task>/<variant>/...              (full solution sources)
  <repo>/allowlist/trusted_samples.v1.json                         (ids + artifact digests)
  <repo>/allowlist/oracle_packs.v1.json                            (pack ids + manifest digests)

Authoring layout:
  <authoring>/samples.json                      sample metadata list (see below)
  <authoring>/oracles/<task_id>/oracles.json    list of oracle specs
  <authoring>/oracles/<task_id>/tests/*.py      evaluator test files (+ optional _oracle_*.py helpers)
  <authoring>/solutions/<task_id>/<variant>/... solution sources mirroring baseline paths
                                                 variant in {reference, invalid, alternative}

samples.json entry: {"sample_id","task_id","kind","intended_outcome","intended_failing_oracles",
                     "description","variant"}  (task_version comes from the frozen task manifest)

Usage: python tools/build_protected_assets.py --authoring DIR --protected-out DIR [--repo ROOT]
"""
import argparse
import difflib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medcode.digests import FileEntry, sha256_bytes, sha256_file, tree_digest  # noqa: E402
from medcode.domain.enums import SampleKind, Verdict  # noqa: E402
from medcode.domain.models import OraclePackManifest, OracleSpec, OracleTaskSection, TrustedSample  # noqa: E402

REVIEWER = "GLM engineering handoff (automated machine review; no independent human review)"


def unified(path: str, old: str, new: str, is_new: bool = False) -> str:
    if is_new:
        fromfile = "/dev/null"
    else:
        fromfile = f"a/{path}"
    lines = difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=fromfile, tofile=f"b/{path}", n=3)
    return "".join(lines)


def build(args: argparse.Namespace) -> int:
    authoring = Path(args.authoring).resolve()
    protected_out = Path(args.protected_out).resolve()
    repo = Path(args.repo).resolve() if args.repo else ROOT
    tasks_dir = repo / "tasks"
    pack_id, pack_version = args.pack_id, args.pack_version
    samples_meta: list[dict] = []
    samples_dir = authoring / "samples"
    if samples_dir.is_dir():
        for f in sorted(samples_dir.glob("*.json")):
            samples_meta.extend(json.loads(f.read_text(encoding="utf-8")))
    elif (authoring / "samples.json").is_file():
        samples_meta = json.loads((authoring / "samples.json").read_text(encoding="utf-8"))
    else:
        raise SystemExit("no sample metadata found (expected <authoring>/samples/*.json)")

    pack_root = protected_out / "oracle_packs" / pack_id / pack_version
    if pack_root.exists():
        shutil.rmtree(pack_root)
    (protected_out / "samples").mkdir(parents=True, exist_ok=True)
    shutil.rmtree(protected_out / "reference_solutions", ignore_errors=True)

    task_versions: dict[str, str] = {}
    for tdir in sorted(p for p in tasks_dir.iterdir() if (p / "task.json").is_file()):
        m = json.loads((tdir / "task.json").read_text(encoding="utf-8"))
        task_versions[m["task_id"]] = m["task_version"]

    # ---- oracle pack -------------------------------------------------------
    tasks_section: dict[str, dict] = {}
    for odir in sorted(p for p in (authoring / "oracles").iterdir() if p.is_dir()):
        task_id = odir.name
        specs = [OracleSpec.model_validate(s) for s in json.loads((odir / "oracles.json").read_text(encoding="utf-8"))]
        dest = pack_root / task_id
        (dest / "tests").mkdir(parents=True)
        shutil.copyfile(odir / "oracles.json", dest / "oracles.json")
        test_files = []
        for f in sorted((odir / "tests").glob("*.py")):
            if f.name.startswith("__") :
                continue
            shutil.copyfile(f, dest / "tests" / f.name)
            test_files.append(f.name)
        tasks_section[task_id] = OracleTaskSection(oracle_spec=f"{task_id}/oracles.json", test_dir=f"{task_id}/tests", test_files=test_files).model_dump()

    files = []
    for p in sorted(pack_root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(pack_root).as_posix()
            files.append({"path": rel, "sha256": sha256_file(str(p)), "size": p.stat().st_size})
    manifest = OraclePackManifest(pack_id=pack_id, version=pack_version, classification="PUBLIC", policy_version="1",
                                  signature=None, files=files, tasks=tasks_section)
    pack_json = pack_root / "pack.json"
    pack_json.write_text(json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    pack_digest = sha256_file(str(pack_json))
    print(f"oracle pack {pack_id}@{pack_version}: {len(tasks_section)} task section(s), {len(files)} files, manifest sha256 {pack_digest}")

    # ---- trusted samples ---------------------------------------------------
    now = datetime.now(timezone.utc).isoformat()
    approvals = []
    task_ids = sorted({s["task_id"] for s in samples_meta} | set(tasks_section))
    generated = []
    for meta in samples_meta:
        generated.append(meta)
    for task_id in tasks_section:
        if not any(m["task_id"] == task_id and m["kind"] == "BASELINE_PROBE" for m in samples_meta):
            # auto-generate the baseline probe (empty patch) with the task's declared baseline expectation
            m = json.loads((tasks_dir / task_id / "task.json").read_text(encoding="utf-8"))
            expected = m["expected_baseline_outcome"]
            generated.append({"sample_id": f"{task_id}-baseline-probe", "task_id": task_id, "kind": "BASELINE_PROBE",
                              "intended_outcome": expected, "intended_failing_oracles": m["expected_baseline_failing_oracles"],
                              "description": f"Empty patch: exposes the unrepaired {task_id} defect and confirms pass-to-pass tests still hold.",
                              "variant": None})
    for meta in sorted(generated, key=lambda m: (m["task_id"], m["sample_id"])):
        task_id, version = meta["task_id"], task_versions[meta["task_id"]]
        kind = SampleKind(meta["kind"])
        tdir = tasks_dir / task_id
        baseline_dir = tdir / "baseline"
        diff_text = ""
        if kind != SampleKind.BASELINE_PROBE:
            variant_dir = authoring / "solutions" / task_id / meta["variant"]
            parts = []
            for sol in sorted(p for p in variant_dir.rglob("*") if p.is_file()):
                rel = sol.relative_to(variant_dir).as_posix()
                base_file = baseline_dir / rel
                new_text = sol.read_text(encoding="utf-8")
                old_text = base_file.read_text(encoding="utf-8") if base_file.exists() else ""
                d = unified(rel, old_text, new_text, is_new=not base_file.exists())
                if d:
                    parts.append(d)
                dest = protected_out / "reference_solutions" / task_id / meta["variant"] / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(new_text, encoding="utf-8")
            diff_text = "".join(parts)
            if not diff_text:
                raise SystemExit(f"sample {meta['sample_id']} produces an empty diff")
        sample = TrustedSample(
            sample_id=meta["sample_id"], sample_version="1.0.0", task_id=task_id, task_version=version, kind=kind,
            intended_outcome=Verdict(meta["intended_outcome"]), intended_failing_oracles=meta.get("intended_failing_oracles", []),
            description=meta["description"],
            patch={"format": "unified-diff", "target_paths": sorted({ln[6:].split("\t")[0] for ln in diff_text.splitlines() if ln.startswith("+++ b/")}), "diff": diff_text},
            review={"reviewed_by": REVIEWER, "reviewed_at": now, "method": "automated structural review + validation pipeline",
                    "independent_human_review": False},
        )
        sample_file = protected_out / "samples" / f"{meta['sample_id']}.json"
        sample_file.write_bytes(sample.model_dump_json(indent=2).encode("utf-8") + b"\n")
        digest = sha256_file(str(sample_file))
        approvals.append({"schema_version": "1.0", "sample_id": meta["sample_id"], "task_id": task_id, "task_version": version,
                          "kind": kind.value, "artifact_sha256": digest, "approved_at": now, "approved_by": REVIEWER,
                          "review_record": meta["description"]})
        print(f"sample {meta['sample_id']:<40} {kind.value:<18} sha256 {digest[:16]}")
    (protected_out / "reference_solutions" / "README.md").write_text(
        "# Protected reference solutions\n\nThese sources are authoritative reference solutions and negative controls. They are NOT part of the "
        "source repository and must never be placed in a candidate workspace or a public pack.\n", encoding="utf-8")

    # ---- allowlists (public; digests only) -----------------------------------
    allow = repo / "allowlist"
    allow.mkdir(exist_ok=True)
    (allow / "trusted_samples.v1.json").write_text(json.dumps({
        "schema_version": "1.0", "allowlist_id": "medcode-trusted-samples", "allowlist_version": "1",
        "samples": approvals}, indent=2) + "\n", encoding="utf-8")
    (allow / "oracle_packs.v1.json").write_text(json.dumps({
        "schema_version": "1.0", "allowlist_id": "medcode-oracle-packs", "allowlist_version": "1",
        "packs": [{"schema_version": "1.0", "pack_id": pack_id, "version": pack_version, "classification": "PUBLIC",
                   "manifest_sha256": pack_digest, "approved_at": now, "approved_by": REVIEWER}]}, indent=2) + "\n", encoding="utf-8")
    print(f"wrote allowlists: {len(approvals)} trusted samples, 1 oracle pack")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--authoring", required=True)
    ap.add_argument("--protected-out", required=True)
    ap.add_argument("--repo", default=None)
    ap.add_argument("--pack-id", default="public-healthcare-v1")
    ap.add_argument("--pack-version", default="1.0.0")
    raise SystemExit(build(ap.parse_args()))
