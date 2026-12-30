"""MedCode Assurance Lab command-line interface.

Exit codes (stable, machine-readable):
  0  command succeeded (for ``runs result``: verdict PASS)
  2  usage error
  3  request rejected (validation failure, policy rejection, HTTP 4xx)
  4  verdict FAIL
  5  verdict CRITICAL_FAIL
  6  verdict INVALID_RUN (or run terminated without a coding outcome)
  7  could not reach the API
  1  any other error

Server-backed commands talk to the REST API only (``MEDCODE_API_URL``); they never
load protected artifacts or adjudicate locally, so CLI, API and dashboard always
show the same canonical record.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .. import __version__
from ..config import RESIDUAL_RISK_NOTICE, current_host_profile, from_env, host_profile_supported
from ..digests import canonical_json, sha256_file
from ..domain.enums import Verdict
from ..errors import GeneralPatchExecutionDisabled, MedCodeError

EXIT_OK, EXIT_ERROR, EXIT_USAGE, EXIT_REJECTED, EXIT_FAIL, EXIT_CRITICAL, EXIT_INVALID, EXIT_UNREACHABLE = 0, 1, 2, 3, 4, 5, 6, 7
VERDICT_EXIT = {Verdict.PASS: EXIT_OK, Verdict.FAIL: EXIT_FAIL, Verdict.CRITICAL_FAIL: EXIT_CRITICAL, Verdict.INVALID_RUN: EXIT_INVALID}


# ---------------------------------------------------------------------------
# HTTP client (stdlib only)
# ---------------------------------------------------------------------------
class ApiClient:
    def __init__(self, base_url: str, token: str | None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def request(self, method: str, path: str, body: dict[str, Any] | None = None, timeout: float = 120) -> tuple[int, Any]:
        data = None
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = resp.read()
                return resp.status, (json.loads(payload) if payload else None)
        except urllib.error.HTTPError as exc:
            payload = exc.read()
            try:
                parsed = json.loads(payload) if payload else {}
            except json.JSONDecodeError:
                parsed = {}
            code = parsed.get("title") or parsed.get("reason_code") or f"HTTP_{exc.code}"
            raise _rehydrate(code, {"detail": parsed.get("detail") or code, "data": parsed.get("data"), "status": exc.code}) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Transport-level failure (refused, DNS, timeout): classify it, so the exit code is 7 and not a generic error.
            unreachable = MedCodeError(f"cannot reach API at {self.base_url}: {getattr(exc, 'reason', exc)}", detail={"reason_code": "API_UNREACHABLE"})
            unreachable.reason_code = "API_UNREACHABLE"
            raise unreachable from exc

    def get(self, path: str, **kw):  # noqa: ANN201
        return self.request("GET", path, **kw)

    def post(self, path: str, body: dict[str, Any] | None = None, **kw):  # noqa: ANN201
        return self.request("POST", path, body=body, **kw)


def _rehydrate(code: str, parsed: dict[str, Any]) -> MedCodeError:
    exc = MedCodeError(parsed.get("detail") or code, detail={**parsed.get("data", {}), "http_status": parsed.get("status")})
    exc.reason_code = code
    return exc


def _client() -> ApiClient:
    return ApiClient(os.environ.get("MEDCODE_API_URL", "http://127.0.0.1:8080"), os.environ.get("MEDCODE_API_TOKEN") or None)


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------
def _emit(args: argparse.Namespace, obj: Any) -> None:
    if args.json:
        print(json.dumps(obj, indent=2, default=str))
    else:
        print(obj)


def _fail(args: argparse.Namespace, exc: Exception, code: int) -> int:
    payload = exc.to_dict() if isinstance(exc, MedCodeError) else {"reason_code": "ERROR", "message": str(exc), "detail": {}}
    if args.json:
        print(json.dumps({"ok": False, **payload}, indent=2))
    else:
        print(f"ERROR [{payload['reason_code']}]: {payload['message']}", file=sys.stderr)
    return code


def _exit_for_http(exc: MedCodeError) -> int:
    if exc.reason_code == "API_UNREACHABLE":
        return EXIT_UNREACHABLE
    status = exc.detail.get("http_status")
    return EXIT_REJECTED if isinstance(status, int) and 400 <= status < 500 else EXIT_ERROR


# ---------------------------------------------------------------------------
# Local commands
# ---------------------------------------------------------------------------
def cmd_version(args: argparse.Namespace) -> int:
    _emit(args, {"service": "medcode-assurance-lab", "version": __version__, "python": current_host_profile()["python"],
                 "general_patch_execution": False})
    return EXIT_OK


def cmd_doctor(args: argparse.Namespace) -> int:
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, status: str = "", severity: str = "ERROR", detail: Any = None) -> None:
        checks.append({"check": name, "ok": ok, "status": status or ("PASS" if ok else "FAIL"), "severity": severity, "detail": detail or {}})

    ok, problems = host_profile_supported()
    add("host_profile", ok, detail={"profile": current_host_profile(), "problems": problems})
    import shutil

    add("resource_limit_tool", shutil.which("prlimit") is not None, detail={"prlimit": shutil.which("prlimit")})
    try:
        settings = from_env()
        add("configuration", True, detail={"environment": settings.environment, "release_verification_mode": settings.release_verification_mode})
    except MedCodeError as exc:
        add("configuration", False, detail=exc.detail)
        _emit(args, {"ok": False, "checks": checks, "residual_risk_notice": RESIDUAL_RISK_NOTICE})
        return EXIT_ERROR
    try:
        from ..context import MedCodeContext

        ctx = MedCodeContext(settings)
        add("public_task_pack", True, detail={"tasks": len(ctx.registry), "pack": ctx.registry.pack.pack_id, "version": ctx.registry.pack.pack_version})
        add("allowlists", True, detail={"trusted_samples": ctx.allowlist.sample_count(), "oracle_packs": len(ctx.allowlist.packs_doc.packs)})
        add("policy_documents", True, detail={"execution": ctx.execution_policy.digest, "verdict": ctx._verdict_digest()})
    except MedCodeError as exc:
        add("public_task_pack_or_policy", False, detail=exc.to_dict())
        _emit(args, {"ok": False, "checks": checks, "residual_risk_notice": RESIDUAL_RISK_NOTICE})
        return EXIT_ERROR
    if settings.protected_dir is None:
        add("protected_dir", False, severity="WARN", detail={"note": "MEDCODE_PROTECTED_DIR not set: trusted-sample execution unavailable (tooling and static validation still work)"})
    else:
        from ..oracles.pack import load_oracle_pack

        pack_results = []
        for p in settings.allowlist_dir and ctx.allowlist.packs_doc.packs:
            try:
                pack = load_oracle_pack(settings.protected_dir, p.pack_id, p.version, allowlist=ctx.allowlist,
                                        release_verification_mode=settings.release_verification_mode)
                pack_results.append({"pack": f"{p.pack_id}@{p.version}", "ok": True, "signature_status": pack.signature_status})
            except MedCodeError as exc:
                pack_results.append({"pack": f"{p.pack_id}@{p.version}", "ok": False, "reason_code": exc.reason_code, "message": exc.message})
        add("oracle_packs", all(r["ok"] for r in pack_results), severity="WARN" if settings.release_verification_mode == "strict" else "ERROR", detail={"packs": pack_results})
        samples_ok = 0
        for e in ctx.allowlist.entries():
            try:
                ctx.verify_sample(e.sample_id)
                samples_ok += 1
            except MedCodeError:
                pass
        add("trusted_samples", samples_ok == ctx.allowlist.sample_count(), detail={"verified": samples_ok, "allowlisted": ctx.allowlist.sample_count()})
    for label, path in (("evidence_dir_writable", settings.evidence_root), ("workspace_root_writable", settings.workspaces_root)):
        try:
            path.mkdir(parents=True, exist_ok=True)
            test = path / f".doctor_{os.getpid()}"
            test.write_text("ok")
            test.unlink()
            add(label, True, detail={"path": str(path)})
        except OSError as exc:
            add(label, False, detail={"path": str(path), "error": str(exc)})
    try:
        ctx.db.migrate()
        add("database", True, detail={"migrations": [m[0] for m in ctx.db.applied_migrations()], "server_version": ctx.db.server_version()})
    except Exception as exc:  # noqa: BLE001
        add("database", False, severity="WARN", detail={"error": str(exc)[:200]})
    add("api_keys_configured", bool(settings.api_keys), severity="WARN", detail={"keys": len(settings.api_keys)})
    add("residual_risk_acknowledged_via_env", settings.acknowledge_residual_risk, severity="INFO")
    if os.environ.get("MEDCODE_API_URL"):
        try:
            status, caps = _client().get("/api/v1/health/ready", timeout=10)
            add("api_reachable", status == 200, detail={"status": status, "body": caps})
        except MedCodeError as exc:
            add("api_reachable", False, severity="WARN", detail=exc.detail)
    ok_overall = all(c["ok"] for c in checks if c["severity"] == "ERROR")
    _emit(args, {"ok": ok_overall, "version": __version__, "checks": checks, "residual_risk_notice": RESIDUAL_RISK_NOTICE})
    return EXIT_OK if ok_overall else EXIT_ERROR


def cmd_tasks_list(args: argparse.Namespace) -> int:
    from ..context import MedCodeContext

    ctx = MedCodeContext(from_env())
    tasks = ctx.registry.list_tasks()
    if args.category:
        tasks = [t for t in tasks if t.manifest.category.value == args.category.upper()]
    rows = [{"task_id": t.manifest.task_id, "version": t.manifest.task_version, "category": t.manifest.category.value, "title": t.manifest.title,
             "lifecycle_state": t.manifest.lifecycle_state.value, "visibility": t.manifest.visibility.value, "review_status": t.manifest.review_status.value}
            for t in tasks]
    if args.json:
        print(json.dumps({"tasks": rows, "count": len(rows)}, indent=2))
    else:
        for r in rows:
            print(f"{r['task_id']:<8} {r['version']:<7} {r['category']:<30} {r['lifecycle_state']:<12} {r['title']}")
        print(f"{len(rows)} task(s)")
    return EXIT_OK


def cmd_tasks_show(args: argparse.Namespace) -> int:
    from ..context import MedCodeContext

    ctx = MedCodeContext(from_env())
    t = ctx.registry.get(args.task_id, args.version)
    samples = [e for e in ctx.allowlist.entries() if e.task_id == t.manifest.task_id and e.task_version == t.manifest.task_version]
    out = {"manifest": t.manifest.model_dump(mode="json"), "manifest_sha256": t.manifest_sha256,
           "issue_statement": (t.task_dir / t.manifest.issue_description).read_text(encoding="utf-8"),
           "trusted_samples": [{"sample_id": e.sample_id, "kind": e.kind.value, "artifact_sha256": e.artifact_sha256} for e in samples]}
    _emit(args, out)
    return EXIT_OK


def cmd_tasks_validate(args: argparse.Namespace) -> int:
    from ..registry.static_validate import static_validate_task

    report = static_validate_task(Path(args.task_dir))
    out = {"valid": report.valid, "executes_code": False, "grants_trust": False, "release_validated": False, "errors": report.errors,
           "warnings": report.warnings, "task": report.task, "file_count": report.file_count, "tree_digest": report.tree_digest,
           "note": "Static validation is NONEXECUTING. Success does NOT make a task trusted or release-validated; execution of "
                   "contributed tasks remains prohibited in this release."}
    _emit(args, out)
    return EXIT_OK if report.valid else EXIT_REJECTED


def cmd_release_verify(args: argparse.Namespace) -> int:
    """Release provenance gate: manifest + digests + signature. Fails CLOSED when anything is missing or unapproved."""
    from ..context import MedCodeContext
    from ..errors import SigningMechanismNotApproved
    from ..oracles.pack import load_oracle_pack

    settings = from_env()
    ctx = MedCodeContext(settings)
    result: dict[str, Any] = {"release_gate": "BLOCKED", "checks": [], "reason_codes": []}
    result["checks"].append({"check": "public_task_pack_manifest_and_digests", "ok": True, "detail": {"tasks": len(ctx.registry)}})
    packs_ok, codes, signature_status = True, [], None
    if settings.protected_dir is None:
        packs_ok, codes = False, ["ORACLE_PACK_MISSING"]
    else:
        for p in ctx.allowlist.packs_doc.packs:
            try:
                pack = load_oracle_pack(settings.protected_dir, p.pack_id, p.version, allowlist=ctx.allowlist, release_verification_mode="strict")
                signature_status = pack.signature_status
            except MedCodeError as exc:
                packs_ok = False
                codes.append(exc.reason_code)
    result["checks"].append({"check": "oracle_pack_digests", "ok": packs_ok, "detail": {"reason_codes": codes}})
    signing_approved = False  # No signing mechanism has been approved for this project (see docs/release-verification.md).
    result["checks"].append({"check": "approved_signing_mechanism", "ok": signing_approved,
                             "detail": {"reason_code": SigningMechanismNotApproved.reason_code,
                                        "note": "No signing mechanism is approved; release verification fails closed. No scheme was invented."}})
    samples_ok = True
    for e in ctx.allowlist.entries():
        try:
            ctx.verify_sample(e.sample_id)
        except MedCodeError:
            samples_ok = False
    result["checks"].append({"check": "trusted_sample_digests", "ok": samples_ok, "detail": {"allowlisted": ctx.allowlist.sample_count()}})
    result["release_gate"] = "PASS" if all(c["ok"] for c in result["checks"]) else "BLOCKED"
    result["reason_codes"] = [c["detail"].get("reason_code") for c in result["checks"] if not c["ok"] and c["detail"].get("reason_code")] + codes
    _emit(args, result)
    return EXIT_OK if result["release_gate"] == "PASS" else EXIT_REJECTED


def cmd_evidence_verify(args: argparse.Namespace) -> int:
    from ..evidence.store import bundle_problems

    bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8"))
    problems = bundle_problems(bundle)
    _emit(args, {"bundle": args.bundle, "verified": not problems, "problems": problems, "verdict": (bundle.get("verdict") or {}).get("verdict")})
    return EXIT_OK if not problems else EXIT_ERROR


def cmd_demos_list(args: argparse.Namespace) -> int:
    from ..context import MedCodeContext

    demos = MedCodeContext(from_env()).demo_service.summaries()
    if args.json:
        print(json.dumps({"label": "RECORDED REPLAY", "demos": demos, "count": len(demos)}, indent=2))
    else:
        for d in demos:
            print(f"{d['demo_id']:<42} {str(d.get('task_id')):<8} {str(d.get('sample_kind')):<18} {str(d.get('verdict')):<14} RECORDED REPLAY / {d.get('classification')}")
        print(f"{len(demos)} recorded demonstration(s); replays are never new runs")
    return EXIT_OK


def cmd_demos_show(args: argparse.Namespace) -> int:
    from ..context import MedCodeContext

    _emit(args, MedCodeContext(from_env()).demo_service.get(args.demo_id))
    return EXIT_OK


# ---------------------------------------------------------------------------
# Server-backed commands
# ---------------------------------------------------------------------------
def cmd_submissions_create(args: argparse.Namespace) -> int:
    body: dict[str, Any] = {"task_id": args.task_id, "submission_type": "TRUSTED_SAMPLE", "sample_id": args.sample_id}
    if args.task_version:
        body["task_version"] = args.task_version
    if args.patch_file:
        return _fail(args, GeneralPatchExecutionDisabled("user-supplied patches are not evaluated in this release; only approved trusted samples execute",
                                                          detail={"gate": "Release C"}), EXIT_REJECTED)
    try:
        status, sub = _client().post("/api/v1/submissions", body)
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    _emit(args, sub)
    return EXIT_OK


def cmd_runs_start(args: argparse.Namespace) -> int:
    if not (args.acknowledge_residual_risk or os.environ.get("MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK", "").lower() in ("1", "true", "yes")):
        print(RESIDUAL_RISK_NOTICE, file=sys.stderr)
        print("Re-run with --acknowledge-residual-risk (or set MEDCODE_ACKNOWLEDGE_RESIDUAL_RISK=true) to confirm you have read this notice.", file=sys.stderr)
        return _fail(args, MedCodeError("residual-risk notice must be acknowledged before execution", detail={"reason_code": "RISK_ACK_REQUIRED"}), EXIT_REJECTED)
    if not args.json:
        print(RESIDUAL_RISK_NOTICE, file=sys.stderr)
    body: dict[str, Any] = {"submission_id": args.submission_id, "acknowledge_residual_risk": True}
    if args.client_request_id:
        body["client_request_id"] = args.client_request_id
    try:
        client = _client()
        _status, view = client.post("/api/v1/runs", body)
        if args.wait:
            view = _wait(client, view["run"]["run_id"])
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    _emit(args, view)
    return EXIT_OK


def _wait(client: ApiClient, run_id: str, timeout: float = 900) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _s, view = client.get(f"/api/v1/runs/{run_id}")
        if view["run"]["state"] in ("COMPLETED", "TERMINATED", "CANCELLED"):
            return view
        time.sleep(0.5)
    raise MedCodeError("timed out waiting for run", detail={"reason_code": "WAIT_TIMEOUT"})


def cmd_runs_status(args: argparse.Namespace) -> int:
    try:
        client = _client()
        _s, view = client.get(f"/api/v1/runs/{args.run_id}")
        if args.wait and view["run"]["state"] not in ("COMPLETED", "TERMINATED", "CANCELLED"):
            view = _wait(client, args.run_id)
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    if args.json:
        print(json.dumps(view, indent=2))
    else:
        r = view["run"]
        v = view.get("verdict") or {}
        print(f"run {r['run_id']}  state={r['state']}  verdict={v.get('verdict', '-')}  reason={v.get('reason_code', '-')}  task={r['task_id']}@{r['task_version']}  sample={r.get('sample_id')}")
    return EXIT_OK


def cmd_runs_result(args: argparse.Namespace) -> int:
    try:
        _s, view = _client().get(f"/api/v1/runs/{args.run_id}")
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    verdict = view.get("verdict")
    if args.json:
        print(json.dumps({"verdict": verdict, "diagnostic_scores": (verdict or {}).get("diagnostic_scores"), "observations": view["observations"], "state": view["run"]["state"]}, indent=2))
    else:
        if not verdict:
            print(f"state={view['run']['state']}  no coding verdict (cancelled or not yet adjudicated)")
        else:
            print(f"VERDICT: {verdict['verdict']}  reason={verdict['reason_code']}  policy={verdict['policy_version']}  evidence={verdict['evidence_manifest_digest']}")
            print("Diagnostic scores (NOT authoritative; never change the verdict):")
            print(json.dumps(verdict["diagnostic_scores"], indent=2))
            for o in view["observations"]:
                print(f"  [{o['outcome']:<7}] {o['oracle_id']:<28} {o['family']:<8} {o['severity']:<8} mandatory={o['mandatory']}  {o['description']}")
    if not verdict:
        return EXIT_INVALID if view["run"]["state"] in ("TERMINATED",) else EXIT_OK
    return VERDICT_EXIT.get(Verdict(verdict["verdict"]), EXIT_ERROR)


def cmd_runs_cancel(args: argparse.Namespace) -> int:
    try:
        _s, view = _client().post(f"/api/v1/runs/{args.run_id}/cancel")
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    _emit(args, {"run_id": args.run_id, "state": view["run"]["state"], "verdict": view.get("verdict")})
    return EXIT_OK


def cmd_runs_export(args: argparse.Namespace) -> int:
    try:
        q = []
        if args.include_content:
            q.append("include_content=true")
        if args.include_patch:
            q.append("include_patch=true")
        _s, bundle = _client().get(f"/api/v1/runs/{args.run_id}/export" + ("?" + "&".join(q) if q else ""))
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    from ..evidence.store import bundle_problems

    problems = bundle_problems(bundle) if args.verify else []
    out = Path(args.out) if args.out else None
    if out:
        out.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
        _emit(args, {"written": str(out), "verified": args.verify and not problems, "problems": problems, "verdict": (bundle.get("verdict") or {}).get("verdict")})
    else:
        print(json.dumps(bundle, indent=2))
    return EXIT_OK if not problems else EXIT_ERROR


def cmd_runs_list(args: argparse.Namespace) -> int:
    q = [f"limit={args.limit}", f"offset={args.offset}"]
    if args.task_id:
        q.append(f"task_id={args.task_id}")
    if args.verdict:
        q.append(f"verdict={args.verdict}")
    if args.state:
        q.append(f"state={args.state}")
    if args.replay:
        q.append("is_replay=true")
    try:
        _s, body = _client().get("/api/v1/runs?" + "&".join(q))
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    if args.json:
        print(json.dumps(body, indent=2))
    else:
        for r in body["runs"]:
            print(f"{r['run_id']}  {r['created_at'][:19]}  {r['task_id']:<8} {str(r.get('sample_kind')):<18} {r['state']:<11} {str(r.get('verdict')):<14} replay={r['is_replay']}")
        print(f"{body['count']} run(s)")
    return EXIT_OK


def cmd_demos_import(args: argparse.Namespace) -> int:
    try:
        _s, result = _client().post("/api/v1/demonstrations/import")
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    _emit(args, result)
    return EXIT_OK


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("medcode.api.app:create_app", factory=True, host=args.host, port=args.port, log_level=os.environ.get("MEDCODE_LOG_LEVEL", "info").lower())
    return EXIT_OK


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="medcode", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--version", action="version", version=f"medcode {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add_json(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--json", action="store_true", help="machine-readable JSON output")

    sp = sub.add_parser("version", help="show version and host profile"); add_json(sp); sp.set_defaults(func=cmd_version)
    sp = sub.add_parser("doctor", help="preflight: configuration, policies, packs, storage, database"); add_json(sp); sp.set_defaults(func=cmd_doctor)
    sp = sub.add_parser("release", help="release provenance gates").add_subparsers(dest="sub", required=True)
    spv = sp.add_parser("verify", help="verify manifests, digests and signature policy (fails closed)"); add_json(spv); spv.set_defaults(func=cmd_release_verify)
    sp = sub.add_parser("evidence").add_subparsers(dest="sub", required=True)
    spe = sp.add_parser("verify", help="verify an exported evidence bundle"); spe.add_argument("bundle"); add_json(spe); spe.set_defaults(func=cmd_evidence_verify)

    t = sub.add_parser("tasks", help="task registry (local, non-executing)").add_subparsers(dest="sub", required=True)
    s = t.add_parser("list"); add_json(s); s.add_argument("--category"); s.set_defaults(func=cmd_tasks_list)
    s = t.add_parser("show"); add_json(s); s.add_argument("task_id"); s.add_argument("--version"); s.set_defaults(func=cmd_tasks_show)
    s = t.add_parser("validate", help="NONEXECUTING static validation of a task directory"); add_json(s); s.add_argument("task_dir"); s.set_defaults(func=cmd_tasks_validate)

    s = sub.add_parser("submissions", help="trusted-sample submissions (API)").add_subparsers(dest="sub", required=True)
    s = s.add_parser("create"); add_json(s); s.add_argument("--task-id", required=True); s.add_argument("--task-version"); s.add_argument("--sample-id", required=True)
    s.add_argument("--patch-file", help="rejected: user patches are not evaluated in this release"); s.set_defaults(func=cmd_submissions_create)

    r = sub.add_parser("runs", help="evaluation runs (API)").add_subparsers(dest="sub", required=True)
    s = r.add_parser("start"); add_json(s); s.add_argument("--submission-id", required=True); s.add_argument("--acknowledge-residual-risk", action="store_true")
    s.add_argument("--client-request-id"); s.add_argument("--wait", action="store_true"); s.set_defaults(func=cmd_runs_start)
    s = r.add_parser("status"); add_json(s); s.add_argument("run_id"); s.add_argument("--wait", action="store_true"); s.set_defaults(func=cmd_runs_status)
    s = r.add_parser("result", help="authoritative verdict; exit code reflects verdict"); add_json(s); s.add_argument("run_id"); s.set_defaults(func=cmd_runs_result)
    s = r.add_parser("cancel"); add_json(s); s.add_argument("run_id"); s.set_defaults(func=cmd_runs_cancel)
    s = r.add_parser("export"); add_json(s); s.add_argument("run_id"); s.add_argument("--out"); s.add_argument("--include-content", action="store_true")
    s.add_argument("--include-patch", action="store_true"); s.add_argument("--verify", action="store_true"); s.set_defaults(func=cmd_runs_export)
    s = r.add_parser("list"); add_json(s); s.add_argument("--task-id"); s.add_argument("--verdict"); s.add_argument("--state"); s.add_argument("--replay", action="store_true")
    s.add_argument("--limit", type=int, default=50); s.add_argument("--offset", type=int, default=0); s.set_defaults(func=cmd_runs_list)

    d = sub.add_parser("demos", help="recorded demonstrations (RECORDED REPLAY)").add_subparsers(dest="sub", required=True)
    s = d.add_parser("list"); add_json(s); s.set_defaults(func=cmd_demos_list)
    s = d.add_parser("show"); add_json(s); s.add_argument("demo_id"); s.set_defaults(func=cmd_demos_show)
    s = d.add_parser("import", help="import recorded replays into the database (admin)"); add_json(s); s.set_defaults(func=cmd_demos_import)

    s = sub.add_parser("serve", help="run the REST API server"); s.add_argument("--host", default=os.environ.get("MEDCODE_API_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("MEDCODE_API_PORT", "8080"))); s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except MedCodeError as exc:
        return _fail(args, exc, _exit_for_http(exc))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
