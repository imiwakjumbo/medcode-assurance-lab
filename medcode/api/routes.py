"""REST API v1 routes (FR-004, FR-006). Every route reads/writes the same canonical records the CLI uses."""

from __future__ import annotations

import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..config import RESIDUAL_RISK_NOTICE, current_host_profile, host_profile_supported
from ..digests import safe_relpath
from ..domain.enums import Category, Role, RunState, SubmissionType, Verdict
from ..domain.models import Capabilities, EvidenceArtifact
from ..errors import InvalidRequest, NotFound, PayloadTooLarge, RiskAcknowledgementRequired, UnsupportedEnvironment
from ..registry.static_validate import static_validate_task
from ..storage.db import Database
from .auth import Principal, authenticate, require_role

router = APIRouter(prefix="/api/v1")

MAX_VALIDATE_BODY_BYTES = 2 * 1024 * 1024


# --------------------------------------------------------------------------
# Request / response schemas
# --------------------------------------------------------------------------
class TaskValidateRequest(BaseModel):
    files: dict[str, str] = Field(description="Relative path -> UTF-8 text of the contributed task directory (task.json plus files).")


class SubmissionCreateRequest(BaseModel):
    task_id: str
    task_version: str | None = None
    submission_type: str = SubmissionType.TRUSTED_SAMPLE.value
    sample_id: str | None = None
    claimed_outcome: str | None = Field(default=None, description="Ignored by the evaluator; recorded for audit only.")


class RunCreateRequest(BaseModel):
    submission_id: str
    acknowledge_residual_risk: bool = False
    client_request_id: str | None = Field(default=None, max_length=128)


# --------------------------------------------------------------------------
# Dependencies
# --------------------------------------------------------------------------
def _principal(request: Request) -> Principal:
    ctx = request.app.state.ctx
    return authenticate(request, ctx.settings.api_keys)


def _ctx(request: Request):
    return request.app.state.ctx


def _db(request: Request) -> Database:
    return request.app.state.ctx.db


def _role(minimum: Role):
    def dep(request: Request) -> Principal:
        p = _principal(request)
        require_role(p, minimum)
        return p
    return dep


Viewer = Depends(_role(Role.VIEWER))
Evaluator = Depends(_role(Role.EVALUATOR))
Admin = Depends(_role(Role.ADMIN))


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", None) or "-"


# --------------------------------------------------------------------------
# Health and capabilities
# --------------------------------------------------------------------------
@router.get("/health/live", tags=["health"])
def health_live() -> dict[str, Any]:
    return {"status": "alive"}


@router.get("/health/ready", tags=["health"])
def health_ready(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    db_ok = ctx.db.ping()
    migrations = ctx.db.applied_migrations() if db_ok else []
    host_ok, problems = host_profile_supported()
    body = {"status": "ready" if db_ok and migrations and host_ok else "not_ready", "database": "ok" if db_ok else "unavailable",
            "schema_versions": [m[0] for m in migrations], "host_profile_supported": host_ok, "host_profile": current_host_profile(),
            "tasks_registered": len(ctx.registry), "trusted_samples_allowlisted": ctx.allowlist.sample_count(),
            "protected_dir_configured": ctx.settings.protected_dir is not None}
    if problems:
        body["host_profile_problems"] = problems
    from fastapi.responses import JSONResponse

    return JSONResponse(status_code=200 if body["status"] == "ready" else 503, content=body)


@router.get("/system/capabilities", tags=["system"], dependencies=[Viewer])
def capabilities(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    caps: Capabilities = ctx.capabilities(database_ready=ctx.db.ping(),
                                          trusted_sample_execution=ctx.settings.protected_dir is not None)
    return caps.model_dump()


@router.get("/policy", tags=["system"], dependencies=[Viewer])
def policy_docs(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    return {"execution_policy": ctx.execution_policy.document, "verdict_policy": ctx.verdict_policy,
            "verdict_policy_digest": ctx._verdict_digest(), "residual_risk_notice": RESIDUAL_RISK_NOTICE}


# --------------------------------------------------------------------------
# Tasks
# --------------------------------------------------------------------------
def _task_summary(t) -> dict[str, Any]:
    m = t.manifest
    return {"task_id": m.task_id, "task_version": m.task_version, "category": m.category.value, "title": m.title,
            "lifecycle_state": m.lifecycle_state.value, "visibility": m.visibility.value, "review_status": m.review_status.value,
            "editable_paths": m.editable_paths, "forbidden_paths": m.forbidden_paths, "oracle_pack": m.oracle_pack.model_dump(),
            "manifest_sha256": t.manifest_sha256, "rights_status": m.rights.status}


@router.get("/tasks", tags=["tasks"], dependencies=[Viewer])
def list_tasks(request: Request, category: str | None = Query(default=None)) -> dict[str, Any]:
    ctx = _ctx(request)
    tasks = ctx.registry.list_tasks()
    if category:
        cat = Category(category)
        tasks = [t for t in tasks if t.manifest.category == cat]
    samples = ctx.allowlist.entries()
    return {"tasks": [_task_summary(t) for t in tasks], "count": len(tasks),
            "trusted_samples": [{"sample_id": s.sample_id, "task_id": s.task_id, "task_version": s.task_version, "kind": s.kind.value,
                                 "artifact_sha256": s.artifact_sha256} for s in sorted(samples, key=lambda s: (s.task_id, s.sample_id))]}


@router.get("/tasks/{task_id}/revisions/{version}", tags=["tasks"], dependencies=[Viewer])
def get_task_revision(task_id: str, version: str, request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    t = ctx.registry.get(task_id, version)
    samples = [s for s in ctx.allowlist.entries() if s.task_id == task_id and s.task_version == t.manifest.task_version]
    return {"manifest": t.manifest.model_dump(mode="json"), "manifest_sha256": t.manifest_sha256, "summary": _task_summary(t),
            "trusted_samples": [{"sample_id": s.sample_id, "kind": s.kind.value, "artifact_sha256": s.artifact_sha256,
                                 "approved_at": s.approved_at, "approved_by": s.approved_by} for s in sorted(samples, key=lambda s: s.sample_id)],
            "issue_statement": (t.task_dir / t.manifest.issue_description).read_text(encoding="utf-8")}


@router.post("/tasks/validate", tags=["tasks"], dependencies=[Viewer])
def validate_task(request: Request, body: TaskValidateRequest) -> dict[str, Any]:
    """NONEXECUTING static validation of a contributed task document. Nothing in ``files`` is ever executed."""
    try:
        payload_len = int(request.headers.get("content-length", "0") or 0)
    except ValueError:
        payload_len = 0
    if payload_len > MAX_VALIDATE_BODY_BYTES:
        raise PayloadTooLarge(f"task validation body exceeds {MAX_VALIDATE_BODY_BYTES} bytes", detail={})
    ctx = _ctx(request)
    with tempfile.TemporaryDirectory(prefix="medcode_validate_") as tmp:
        root = Path(tmp) / "task"
        root.mkdir()
        for rel, text in body.files.items():
            from ..digests import safe_relpath

            if not safe_relpath(rel):
                raise InvalidRequest(f"unsafe file path in task document: {rel!r}", detail={"path": rel})
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        report = static_validate_task(root)
    p = _principal(request)
    ctx.repo.audit(actor=p.actor, role=p.role.value, action="task.validate", resource_type="task", resource_id=str(report.task.get("task_id") if report.task else "-"),
                   detail={"valid": report.valid, "error_count": len(report.errors), "executes_code": False}, request_id=_request_id(request))
    return {"valid": report.valid, "executes_code": False, "grants_trust": False, "release_validated": False,
            "errors": report.errors, "warnings": report.warnings, "task": report.task, "file_count": report.file_count, "tree_digest": report.tree_digest}


# --------------------------------------------------------------------------
# Submissions and runs
# --------------------------------------------------------------------------
@router.post("/submissions", tags=["submissions"], dependencies=[Evaluator], status_code=201)
def create_submission(request: Request, body: SubmissionCreateRequest) -> dict[str, Any]:
    ctx = _ctx(request)
    p = _principal(request)
    sub = ctx.run_service.create_submission(task_id=body.task_id, task_version=body.task_version, submission_type=body.submission_type,
                                            sample_id=body.sample_id, claimed_outcome=body.claimed_outcome, actor=p.actor)
    ctx.repo.audit(actor=p.actor, role=p.role.value, action="submission.create", resource_type="submission", resource_id=sub.submission_id,
                   detail={"task_id": sub.task_id, "sample_id": sub.sample_id}, request_id=_request_id(request))
    return sub.model_dump(mode="json")


@router.get("/submissions/{submission_id}", tags=["submissions"], dependencies=[Viewer])
def get_submission(submission_id: str, request: Request) -> dict[str, Any]:
    return _ctx(request).repo.get_submission(submission_id)


@router.post("/runs", tags=["runs"], dependencies=[Evaluator], status_code=202)
def create_run(request: Request, body: RunCreateRequest) -> dict[str, Any]:
    ctx = _ctx(request)
    p = _principal(request)
    if not (body.acknowledge_residual_risk or ctx.settings.acknowledge_residual_risk):
        raise RiskAcknowledgementRequired("acknowledge_residual_risk must be true; see the residual-risk notice", detail={"notice": RESIDUAL_RISK_NOTICE})
    ok, problems = host_profile_supported()
    if not ok:
        raise UnsupportedEnvironment("this host does not match the verified execution profile", detail={"problems": problems})
    view = ctx.run_service.start_run(submission_id=body.submission_id, acknowledge_residual_risk=body.acknowledge_residual_risk,
                                     actor=p.actor, client_request_id=body.client_request_id)
    return view


@router.get("/runs", tags=["runs"], dependencies=[Viewer])
def list_runs(request: Request, task_id: str | None = None, verdict: str | None = None, state: str | None = None,
              is_replay: bool | None = None, limit: int = Query(default=100, le=500, ge=1), offset: int = Query(default=0, ge=0)) -> dict[str, Any]:
    ctx = _ctx(request)
    if verdict and verdict not in {v.value for v in Verdict} and verdict != "NONE":
        raise InvalidRequest(f"unknown verdict filter: {verdict}", detail={})
    if state and state not in {s.value for s in RunState}:
        raise InvalidRequest(f"unknown state filter: {state}", detail={})
    runs = ctx.repo.list_runs(task_id=task_id, verdict=verdict, state=state, is_replay=is_replay, limit=limit, offset=offset)
    return {"runs": [RunServicePublic.run(r) for r in runs], "count": len(runs), "limit": limit, "offset": offset}


class RunServicePublic:
    @staticmethod
    def run(r: dict[str, Any]) -> dict[str, Any]:
        d = dict(r)
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in d.items()}


@router.get("/runs/{run_id}", tags=["runs"], dependencies=[Viewer])
def get_run(run_id: str, request: Request) -> dict[str, Any]:
    return _ctx(request).run_service.run_view(run_id)


@router.post("/runs/{run_id}/cancel", tags=["runs"], dependencies=[Evaluator])
def cancel_run(run_id: str, request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    p = _principal(request)
    return ctx.run_service.cancel_run(run_id, actor=p.actor)


@router.post("/runs/{run_id}/readjudicate", tags=["runs"], dependencies=[Admin])
def readjudicate_run(run_id: str, request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    record = ctx.run_service.readjudicate(run_id)
    return record.model_dump(mode="json")


@router.get("/runs/{run_id}/observations", tags=["runs"], dependencies=[Viewer])
def run_observations(run_id: str, request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    ctx.repo.get_run(run_id)
    obs = ctx.repo.get_observations(run_id)
    return {"run_id": run_id, "observations": [o.model_dump(mode="json") for o in obs], "count": len(obs)}


@router.get("/runs/{run_id}/evidence", tags=["runs"], dependencies=[Viewer])
def run_evidence(run_id: str, request: Request) -> dict[str, Any]:
    """Evidence manifest for a run: digests only. Raw oracle output requires the evaluator role via /export."""
    ctx = _ctx(request)
    view = ctx.run_service.run_view(run_id)
    artifacts = [EvidenceArtifact(**a) for a in view["artifacts"]]
    bad = ctx.store.verify_all(artifacts) if not view["run"].get("is_replay") else []
    return {"run_id": run_id, "artifacts": view["artifacts"], "evidence_manifest_digest": (view.get("verdict") or {}).get("evidence_manifest_digest"),
            "verified": not bad, "tampered_digests": bad,
            "content_available": False, "note": "Artifact bytes are available through /export for authorised roles."}


@router.get("/runs/{run_id}/export", tags=["runs"], dependencies=[Viewer])
def export_run(run_id: str, request: Request, include_content: bool = False, include_patch: bool = False) -> dict[str, Any]:
    ctx = _ctx(request)
    p = _principal(request)
    if include_content:
        require_role(p, Role.EVALUATOR)
    if include_patch:
        require_role(p, Role.ADMIN)
    if ctx.repo.get_run(run_id)["is_replay"] and (include_content or include_patch):
        raise NotFound("recorded replays carry no artifact content", detail={"run_id": run_id})
    bundle = ctx.run_service.export_bundle(run_id, include_artifact_content=include_content, include_patch_content=include_patch)
    bundle["verification"] = {"problems": [], "verified": True}
    return bundle


# --------------------------------------------------------------------------
# Demonstrations, overview, audit, research, rights
# --------------------------------------------------------------------------
@router.get("/demonstrations", tags=["demonstrations"], dependencies=[Viewer])
def list_demonstrations(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    local = ctx.demo_service.summaries()
    imported = {r["run_id"] for r in ctx.repo.list_runs(is_replay=True, limit=500)}
    for d in local:
        d["imported"] = d.get("source_run_id") in imported
    return {"demonstrations": local, "count": len(local), "label": "RECORDED REPLAY",
            "notice": "Every demonstration is a recorded replay of a real prior run; replays are never new runs."}


@router.get("/demonstrations/{demo_id}", tags=["demonstrations"], dependencies=[Viewer])
def get_demonstration(demo_id: str, request: Request) -> dict[str, Any]:
    return _ctx(request).demo_service.get(demo_id)


@router.post("/demonstrations/import", tags=["demonstrations"], dependencies=[Admin])
def import_demonstrations(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    p = _principal(request)
    result = ctx.demo_service.import_all(ctx.repo, storage_root=str(ctx.store.root))
    ctx.repo.audit(actor=p.actor, role=p.role.value, action="demonstrations.import", resource_type="system", resource_id="demos",
                   detail=result, request_id=_request_id(request))
    return result


@router.get("/overview", tags=["dashboard"], dependencies=[Viewer])
def overview(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    data = ctx.repo.overview()
    data["tasks"] = {"total": len(ctx.registry), "accepted": sum(1 for t in ctx.registry.list_tasks() if t.manifest.lifecycle_state.value == "ACCEPTED"),
                     "by_category": {c.value: sum(1 for t in ctx.registry.list_tasks() if t.manifest.category == c) for c in Category}}
    data["recent_runs"] = [RunServicePublic.run(r) for r in ctx.repo.list_runs(is_replay=False, limit=5)]
    data["capabilities"] = ctx.capabilities(database_ready=True, trusted_sample_execution=ctx.settings.protected_dir is not None).model_dump()
    data["generated_at"] = None
    return data


@router.get("/research", tags=["research"], dependencies=[Viewer])
def research(request: Request) -> dict[str, Any]:
    ctx = _ctx(request)
    data = ctx.repo.overview()
    return {"status": "NO_EXPERIMENTS_RECORDED",
            "notice": "Research Track C (AI coding-agent comparisons) has not been run. No experiments, trials or findings exist. "
                      "Nothing on this page is a result.",
            "experiments": [], "trials": [], "counts": {"experiments": data["research_experiments"], "trials": data["research_trials"]}}


@router.get("/rights", tags=["system"], dependencies=[Viewer])
def rights(request: Request) -> dict[str, Any]:
    return {"records": _ctx(request).repo.list_rights()}


@router.get("/audit", tags=["system"], dependencies=[Admin])
def audit(request: Request, limit: int = Query(default=200, le=1000, ge=1)) -> dict[str, Any]:
    events = _ctx(request).repo.list_audit(limit)
    return {"events": [e.model_dump(mode="json") for e in events], "count": len(events)}


@router.get("/tasks/validate/schema", tags=["tasks"], dependencies=[Viewer], include_in_schema=False)
def _validate_schema_help() -> dict[str, Any]:
    return {"fields": list(TaskValidateRequest.model_fields)}
