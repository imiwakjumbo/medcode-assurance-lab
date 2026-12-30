"""Run service: the single path from submission -> execution -> canonical verdict.

Used by the REST API and (through it) by the CLI and dashboard. It owns the
background worker, cancellation, restart recovery, evidence finalisation and
export. It never adjudicates by itself: verdicts come only from
``medcode.domain.verdict.adjudicate``.
"""

from __future__ import annotations

import logging
import queue
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from ..config import RESIDUAL_RISK_NOTICE, host_profile_supported
from ..digests import digest_ref, sha256_bytes
from ..domain.enums import RunState, SubmissionType, Verdict
from ..domain.models import DiagnosticScores, EvidenceArtifact, EvidenceManifest, Submission, TrustedSample, VerdictRecord
from ..domain.verdict import adjudicate, verdict_policy_digest
from ..errors import Conflict, InvalidRequest, MedCodeError, NotFound, RiskAcknowledgementRequired, UnknownTaskRevision, UnsupportedEnvironment
from ..evidence.store import bundle_problems, make_export_bundle
from ..executor.coordinator import ExecutionContext
from ..executor.workspace import Workspace
from ..oracles.runner import RunCancelled
from ..registry.taskpack import RegisteredTask

log = logging.getLogger("medcode.runs")


class WorkerStopped(MedCodeError):
    reason_code = "WORKER_STOPPED"
    http_status = 503


@dataclass
class _Job:
    run_id: str
    submission: dict[str, Any]
    task: RegisteredTask
    sample: TrustedSample
    sample_path: Any
    sample_sha256: str


class RunService:
    def __init__(self, ctx) -> None:  # ctx: MedCodeContext (untyped to avoid cycle)
        self.ctx = ctx
        self.repo = ctx.repo
        self._queue: queue.Queue[_Job | None] = queue.Queue()
        self._cancel_events: dict[str, threading.Event] = {}
        self._cancel_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._worker_lock = threading.Lock()
        self.inflight: dict[str, threading.Event] = {}

    # ------------------------------------------------------------------
    # Submissions
    # ------------------------------------------------------------------
    def create_submission(self, *, task_id: str, task_version: str | None, submission_type: str, sample_id: str | None,
                          claimed_outcome: str | None, actor: str) -> Submission:
        self.ctx.execution_policy.check_submission_type(submission_type)  # USER_PATCH -> GENERAL_PATCH_EXECUTION_DISABLED
        if submission_type != SubmissionType.TRUSTED_SAMPLE.value or not sample_id:
            raise InvalidRequest("Release A accepts only TRUSTED_SAMPLE submissions referencing an approved sample_id",
                                 detail={"submission_type": submission_type})
        try:
            task = self.ctx.registry.get(task_id, task_version)
        except NotFound as exc:
            raise UnknownTaskRevision(f"unknown task revision {task_id}@{task_version or 'latest'}", detail=exc.detail) from exc
        sample, sha, path = self.ctx.verify_sample(sample_id)  # allowlist + digest; rejects altered/unlisted samples
        if sample.task_id != task.manifest.task_id or sample.task_version != task.manifest.task_version:
            raise InvalidRequest("trusted sample does not belong to the requested task revision",
                                 detail={"sample_task": [sample.task_id, sample.task_version], "requested": list(task.key)})
        sub = Submission(
            submission_id=f"sub_{uuid.uuid4().hex}",
            task_id=task.manifest.task_id, task_version=task.manifest.task_version, submission_type=submission_type,
            sample_id=sample.sample_id, sample_kind=sample.kind, artifact_digest=digest_ref(sha), claimed_outcome=claimed_outcome,
            status="ACCEPTED", actor=actor, created_at=datetime.now(timezone.utc),
        )
        self.repo.create_submission(submission_id=sub.submission_id, task_id=sub.task_id, task_version=sub.task_version,
                                    submission_type=sub.submission_type, sample_id=sub.sample_id, sample_kind=sub.sample_kind.value if sub.sample_kind else None,
                                    artifact_digest=sub.artifact_digest, claimed_outcome=claimed_outcome, status="ACCEPTED", actor=actor,
                                    detail={"kind": sample.kind.value, "intended_outcome": sample.intended_outcome.value})
        self.repo.audit(actor=actor, role="service", action="submission.create", resource_type="submission", resource_id=sub.submission_id,
                        detail={"task_id": sub.task_id, "task_version": sub.task_version, "sample_id": sample.sample_id,
                                "artifact_digest": sub.artifact_digest, "claimed_outcome_ignored": True})
        return sub

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------
    def start_run(self, *, submission_id: str, acknowledge_residual_risk: bool = False, actor: str = "local",
                  client_request_id: str | None = None, synchronous: bool = False) -> dict[str, Any]:
        sub = self.repo.get_submission(submission_id)
        if client_request_id:
            existing = self.repo.find_run_by_client_request(client_request_id)
            if existing:
                return self.run_view(existing["run_id"])
        ack = acknowledge_residual_risk or self.ctx.settings.acknowledge_residual_risk
        if not ack:
            raise RiskAcknowledgementRequired("the single-host residual-risk notice must be acknowledged before execution",
                                              detail={"notice": RESIDUAL_RISK_NOTICE})
        ok, problems = host_profile_supported()
        if not ok:
            raise UnsupportedEnvironment("this host does not match the verified execution profile", detail={"problems": problems})
        task = self.ctx.registry.get(sub["task_id"], sub["task_version"])
        sample, sha, path = self.ctx.verify_sample(sub["sample_id"])
        if sha != (sub.get("artifact_digest") or "").removeprefix("sha256:"):
            raise Conflict("submission artifact digest no longer matches the trusted sample on disk", detail={})
        if sub.get("status") != "ACCEPTED":
            raise Conflict("submission is not accepted for execution", detail={"status": sub.get("status")})

        run_id = f"run_{uuid.uuid4().hex}"
        ref = task.manifest.oracle_pack
        self.repo.create_run(run_id=run_id, submission_id=submission_id, task_id=sub["task_id"], task_version=sub["task_version"],
                             state=RunState.RECEIVED.value, submission_type=sub["submission_type"], sample_id=sub["sample_id"],
                             sample_kind=sub.get("sample_kind"), policy=self.ctx.execution_policy,
                             oracle_pack={"pack_id": ref.pack_id, "version": ref.version, "digest": ref.digest},
                             signature_status=("UNSIGNED_DEVELOPMENT_MODE" if self.ctx.settings.release_verification_mode == "development" else "REQUIRED"),
                             client_request_id=client_request_id, acknowledged=ack)
        self.repo.transition_run(run_id, from_state=RunState.RECEIVED.value, to_state=RunState.QUEUED.value, detail={"queued_by": actor})
        self.repo.audit(actor=actor, role="service", action="run.start", resource_type="run", resource_id=run_id,
                        detail={"submission_id": submission_id, "task_id": sub["task_id"], "task_version": sub["task_version"],
                                "sample_id": sub["sample_id"], "acknowledged_residual_risk": True})
        job = _Job(run_id=run_id, submission=sub, task=task, sample=sample, sample_path=path, sample_sha256=sha)
        with self._cancel_lock:
            self._cancel_events[run_id] = threading.Event()
        if synchronous or not self.ctx.settings.worker_enabled:
            self._execute(job)
        else:
            self._ensure_worker()
            self._queue.put(job)
        return self.run_view(run_id)

    def _ensure_worker(self) -> None:
        with self._worker_lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._worker_loop, name="medcode-worker", daemon=True)
                self._worker.start()

    def _worker_loop(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                self._queue.task_done()
                return
            try:
                self._execute(job)
            except Exception:  # noqa: BLE001 - the worker must survive any single failure
                log.exception("run %s crashed in worker", job.run_id)
            finally:
                self._queue.task_done()
                with self._cancel_lock:
                    self._cancel_events.pop(job.run_id, None)

    def stop_worker(self) -> None:
        self._queue.put(None)
        w = self._worker
        if w and w.is_alive():
            w.join(timeout=10)

    def wait_all(self, timeout: float = 600) -> None:
        """Block until the queue drains (used by tests and the CLI-local validation pipeline)."""
        import time

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._queue.unfinished_tasks == 0:
                return
            time.sleep(0.05)

    def cancel_run(self, run_id: str, *, actor: str = "local") -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        if run["state"] in (RunState.COMPLETED.value, RunState.TERMINATED.value, RunState.CANCELLED.value):
            raise Conflict("run is already terminal", detail={"state": run["state"]})
        with self._cancel_lock:
            ev = self._cancel_events.get(run_id)
            if ev is not None:
                ev.set()
        if run["state"] == RunState.QUEUED.value:
            # Not yet picked up: cancel immediately; the worker will skip it.
            try:
                self.repo.transition_run(run_id, from_state=RunState.QUEUED.value, to_state=RunState.CANCELLED.value,
                                         detail={"cancelled_by": actor})
            except Conflict:
                pass  # the worker started it; the cancel event will terminate the oracle process
        self.repo.audit(actor=actor, role="service", action="run.cancel", resource_type="run", resource_id=run_id, detail={})
        return self.run_view(run_id)

    def _execute(self, job: _Job) -> None:
        run_id = job.run_id
        ev = self._cancel_events.get(run_id) or threading.Event()
        if ev.is_set():
            try:
                self.repo.transition_run(run_id, from_state=RunState.QUEUED.value, to_state=RunState.CANCELLED.value, detail={"cancelled_while_queued": True})
            except Conflict:
                pass
            return

        def on_state(state: RunState, detail: dict[str, Any]) -> None:
            self.repo.transition_run(run_id, from_state=None, to_state=state.value, detail=detail, started=(state == RunState.VALIDATING))

        ctx = ExecutionContext(run_id=run_id, task=job.task, sample=job.sample, sample_path=job.sample_path,
                               sample_sha256=job.sample_sha256, execution_policy=self.ctx.execution_policy, allowlist=self.ctx.allowlist)
        try:
            outcome = self.ctx.coordinator.execute(ctx, ev, on_state)
        except RunCancelled:
            try:
                self.repo.transition_run(run_id, from_state=None, to_state=RunState.CANCELLED.value,
                                         detail={"reason_code": "CANCELLED", "note": "operator cancellation; no coding verdict"})
            except Conflict:
                pass
            self.repo.finalize_run(run_id, error_code="CANCELLED", error_detail="cancelled by operator; no coding verdict", environment_manifest={}, duration_ms=0)
            return
        except MedCodeError as exc:
            log.error("run %s failed in coordinator: %s", run_id, exc.reason_code)
            outcome = None
            self.repo.transition_run(run_id, from_state=None, to_state=RunState.TERMINATED.value, detail={"reason_code": exc.reason_code})
            self.repo.finalize_run(run_id, error_code=exc.reason_code, error_detail=exc.message, environment_manifest={}, duration_ms=0)
            return
        assert outcome is not None and outcome.adjudication is not None
        if outcome.evidence_manifest_digest is None:
            # Evidence could not be finalised: this can never be a coding outcome (invariant: evidence complete before PASS).
            log.error("run %s: no evidence manifest; recording INVALID_RUN", run_id)
            outcome.run_completed = False
            outcome.error_code, outcome.error_detail = "EVIDENCE_FINALIZATION_FAILED", outcome.error_detail or "no evidence manifest"
            outcome.adjudication = adjudicate([], run_completed=False, run_error_code="EVIDENCE_FINALIZATION_FAILED")
            from ..domain.verdict import diagnostic_scores

            outcome.diagnostic_scores = outcome.diagnostic_scores or diagnostic_scores([])
        adjudication = outcome.adjudication
        self.repo.finalize_run(run_id, error_code=outcome.error_code, error_detail=outcome.error_detail,
                               environment_manifest=outcome.environment_manifest, duration_ms=outcome.duration_ms)
        self.repo.insert_observations(run_id, outcome.observations)
        terminal_state = RunState.COMPLETED if outcome.run_completed else RunState.TERMINATED
        verdict = VerdictRecord(
            verdict_id=f"vd_{run_id[4:]}", run_id=run_id, seq=self.repo.next_verdict_seq(run_id), verdict=adjudication.verdict,
            reason_code=adjudication.reason_code, failed_critical_oracles=adjudication.failed_critical,
            failed_mandatory_oracles=adjudication.failed_mandatory, incomplete_oracles=adjudication.incomplete,
            policy_version=str(self.ctx.verdict_policy["policy_version"]), policy_digest=verdict_policy_digest(self.ctx.verdict_policy),
            diagnostic_scores=DiagnosticScores(**outcome.diagnostic_scores), evidence_manifest_digest=outcome.evidence_manifest_digest,
            adjudicated_at=datetime.now(timezone.utc), supersedes_verdict_id=None,
        )
        self.repo.insert_verdict(verdict, artifacts=outcome.artifacts, storage_root=str(self.ctx.store.root))
        self.repo.transition_run(run_id, from_state=None, to_state=terminal_state.value,
                                 detail={"verdict": verdict.verdict.value, "reason_code": verdict.reason_code,
                                         "evidence_manifest_digest": verdict.evidence_manifest_digest,
                                         "workspace_removed": outcome.workspace_removed})
        self.repo.audit(actor="worker", role="service", action="run.finish", resource_type="run", resource_id=run_id,
                        detail={"verdict": verdict.verdict.value, "reason_code": verdict.reason_code, "state": terminal_state.value})

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def run_view(self, run_id: str) -> dict[str, Any]:
        run = self.repo.get_run(run_id)
        events = self.repo.get_events(run_id)
        observations = self.repo.get_observations(run_id)
        verdicts = self.repo.get_verdicts(run_id)
        artifacts = self.repo.get_run_artifacts(run_id)
        out = {
            "run": self._run_public(run),
            "events": [e.model_dump(mode="json") for e in events],
            "observations": [o.model_dump(mode="json") for o in observations],
            "verdicts": [v.model_dump(mode="json") for v in verdicts],
            "verdict": verdicts[-1].model_dump(mode="json") if verdicts else None,
            "artifacts": [a.model_dump() for a in artifacts],
        }
        return out

    @staticmethod
    def _run_public(run: dict[str, Any]) -> dict[str, Any]:
        d = dict(run)
        d.pop("client_request_id", None)
        return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in d.items()}

    def export_bundle(self, run_id: str, *, include_artifact_content: bool, include_patch_content: bool = False) -> dict[str, Any]:
        view = self.run_view(run_id)
        # Prefer the stored evidence manifest artifact (authoritative list, excludes itself).
        stored_manifest_entry = next((a for a in view["artifacts"] if a["kind"] == "evidence_manifest"), None)
        if stored_manifest_entry is not None:
            stored = EvidenceManifest.model_validate_json(self.ctx.store.read(EvidenceArtifact(**stored_manifest_entry)))
            manifest = stored
        else:
            manifest = EvidenceManifest(run_id=run_id, task_id=view["run"]["task_id"], task_version=view["run"]["task_version"],
                                        created_at=datetime.now(timezone.utc), artifacts=[EvidenceArtifact(**a) for a in view["artifacts"]])
        bundle = make_export_bundle(self.ctx.store, run=view["run"], observations=view["observations"], verdict=view["verdict"],
                                    events=view["events"], manifest=manifest, include_artifact_content=include_artifact_content,
                                    include_patch_content=include_patch_content)
        bundle["verdicts"] = view["verdicts"]
        if view["verdict"] and view["verdict"]["evidence_manifest_digest"]:
            bundle["evidence_manifest_digest"] = view["verdict"]["evidence_manifest_digest"]
        return bundle

    # ------------------------------------------------------------------
    # Re-adjudication (append-only, linked)
    # ------------------------------------------------------------------
    def readjudicate(self, run_id: str) -> VerdictRecord:
        run = self.repo.get_run(run_id)
        if run["is_replay"]:
            raise Conflict("recorded replays are immutable and are never re-adjudicated", detail={})
        observations = self.repo.get_observations(run_id)
        if not observations:
            raise Conflict("run has no observations to adjudicate", detail={})
        from ..domain.enums import OracleOutcome
        from ..domain.verdict import OracleResult

        results = [OracleResult(o.oracle_id, o.family, o.severity, o.mandatory, OracleOutcome(o.outcome), {}, o.duration_ms) for o in observations]
        completed = run["state"] == RunState.COMPLETED.value
        adjudication = adjudicate(results, run_completed=completed, run_error_code=run.get("error_code"))
        previous = self.repo.get_latest_verdict(run_id)
        record = VerdictRecord(
            verdict_id=f"vd_{run_id[4:]}_{self.repo.next_verdict_seq(run_id)}", run_id=run_id, seq=self.repo.next_verdict_seq(run_id),
            verdict=adjudication.verdict, reason_code=adjudication.reason_code, failed_critical_oracles=adjudication.failed_critical,
            failed_mandatory_oracles=adjudication.failed_mandatory, incomplete_oracles=adjudication.incomplete,
            policy_version=str(self.ctx.verdict_policy["policy_version"]), policy_digest=verdict_policy_digest(self.ctx.verdict_policy),
            diagnostic_scores=DiagnosticScores(**{**previous.diagnostic_scores.model_dump()} if previous else {"overall": {}, "families": {}}),
            evidence_manifest_digest=previous.evidence_manifest_digest if previous else None,
            adjudicated_at=datetime.now(timezone.utc), supersedes_verdict_id=previous.verdict_id if previous else None,
        )
        self.repo.insert_verdict(record, artifacts=[], storage_root=str(self.ctx.store.root))
        self.repo.audit(actor="service", role="service", action="verdict.readjudicate", resource_type="run", resource_id=run_id,
                        detail={"verdict": record.verdict.value, "supersedes": record.supersedes_verdict_id})
        return record
