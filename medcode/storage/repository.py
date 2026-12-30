"""Repository: every SQL statement in one place. Rows are dicts keyed by column name."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from psycopg.types.json import Json

from ..domain.enums import TERMINAL_STATES, RunState
from ..domain.models import AuditEvent, EvidenceArtifact, RunEvent, RunObservation, TrustedSampleAllowlist, VerdictRecord, OraclePackAllowlist
from ..errors import Conflict, NotFound
from ..policy.execution_policy import ExecutionPolicy
from .db import Database

TERMINAL_VALUES = tuple(s.value for s in TERMINAL_STATES)


def _json(value: Any) -> Json:
    return Json(value)


def _dt(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value))


def _iso(value: Any) -> str | None:
    d = _dt(value)
    return d.isoformat() if d else None


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # =====================================================================
    # Registry synchronisation (public pack -> PostgreSQL, immutable revisions)
    # =====================================================================
    def sync_registry(self, *, pack: dict[str, Any], tasks: list[dict[str, Any]], oracle_packs: OraclePackAllowlist,
                      samples: TrustedSampleAllowlist, execution_policy: ExecutionPolicy, verdict_policy_digest: str,
                      settings_snapshot: dict[str, Any], rights: list[dict[str, Any]]) -> dict[str, int]:
        counts = {"tasks": 0, "oracle_packs": 0, "samples": 0, "rights": 0}
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO benchmark_packs (pack_id, pack_version, classification, manifest_sha256) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (pack_id, pack_version) DO NOTHING",
                (pack["pack_id"], pack["pack_version"], pack["classification"], pack["manifest_sha256"]))
            for t in tasks:
                existing = conn.execute("SELECT manifest_sha256 FROM benchmark_tasks WHERE task_id=%s AND task_version=%s",
                                        (t["task_id"], t["task_version"])).fetchone()
                if existing and existing["manifest_sha256"] != t["manifest_sha256"]:
                    raise Conflict(f"task revision {t['task_id']}@{t['task_version']} is immutable; publish a new version instead",
                                   detail={"task_id": t["task_id"], "task_version": t["task_version"]})
                conn.execute(
                    "INSERT INTO benchmark_tasks (task_id, task_version, pack_id, pack_version, category, visibility, lifecycle_state, "
                    "review_status, title, manifest_json, manifest_sha256) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (task_id, task_version) DO NOTHING",
                    (t["task_id"], t["task_version"], t["pack_id"], t["pack_version"], t["category"], t["visibility"],
                     t["lifecycle_state"], t["review_status"], t["title"], _json(t["manifest"]), t["manifest_sha256"]))
                counts["tasks"] += 1
            for p in oracle_packs.packs:
                conn.execute(
                    "INSERT INTO oracle_packs (pack_id, version, classification, manifest_sha256, approved_at, approved_by) "
                    "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (pack_id, version) DO NOTHING",
                    (p.pack_id, p.version, p.classification, p.manifest_sha256, p.approved_at, p.approved_by))
                counts["oracle_packs"] += 1
            for s in samples.samples:
                conn.execute(
                    "INSERT INTO trusted_sample_approvals (sample_id, task_id, task_version, kind, artifact_sha256, approved_at, approved_by, review_record) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (sample_id) DO NOTHING",
                    (s.sample_id, s.task_id, s.task_version, s.kind.value, s.artifact_sha256, s.approved_at, s.approved_by, s.review_record))
                counts["samples"] += 1
            for r in rights:
                conn.execute(
                    "INSERT INTO rights_records (rights_id, subject_type, subject_id, license, status, provenance, notes) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (rights_id) DO NOTHING",
                    (r["rights_id"], r["subject_type"], r["subject_id"], r["license"], r["status"], _json(r.get("provenance", {})), r.get("notes", "")))
                counts["rights"] += 1
            conn.execute(
                "INSERT INTO project_configuration (config_id, settings_json, policy_version, execution_policy_digest, verdict_policy_digest) "
                "VALUES ('default', %s, %s, %s, %s) ON CONFLICT (config_id) DO NOTHING",
                (_json(settings_snapshot), execution_policy.version, execution_policy.digest, verdict_policy_digest))
        return counts

    # =====================================================================
    # Submissions and runs
    # =====================================================================
    def create_submission(self, *, submission_id: str, task_id: str, task_version: str, submission_type: str, sample_id: str | None,
                          sample_kind: str | None, artifact_digest: str | None, claimed_outcome: str | None, status: str, actor: str,
                          detail: dict[str, Any]) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO submissions (submission_id, task_id, task_version, submission_type, sample_id, sample_kind, artifact_digest, "
                "claimed_outcome, status, actor, detail_json) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (submission_id) DO NOTHING",
                (submission_id, task_id, task_version, submission_type, sample_id, sample_kind, artifact_digest, claimed_outcome, status, actor, _json(detail)))

    def get_submission(self, submission_id: str) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM submissions WHERE submission_id=%s", (submission_id,)).fetchone()
        if row is None:
            raise NotFound("submission not found", detail={"submission_id": submission_id})
        return self._submission_row(row)

    @staticmethod
    def _submission_row(row: dict[str, Any]) -> dict[str, Any]:
        d = dict(row)
        d["created_at"] = _iso(d["created_at"])
        return d

    def create_run(self, *, run_id: str, submission_id: str, task_id: str, task_version: str, state: str, submission_type: str,
                   sample_id: str | None, sample_kind: str | None, policy: ExecutionPolicy, oracle_pack: dict[str, Any],
                   signature_status: str, client_request_id: str | None, acknowledged: bool) -> None:
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO evaluation_runs (run_id, submission_id, task_id, task_version, state, submission_type, sample_id, sample_kind, "
                    "policy_mode, policy_version, policy_digest, oracle_pack_id, oracle_pack_version, oracle_digest, signature_status, "
                    "client_request_id, acknowledged_residual_risk) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (run_id, submission_id, task_id, task_version, state, submission_type, sample_id, sample_kind, policy.mode.value,
                     policy.version, policy.digest, oracle_pack.get("pack_id", ""), oracle_pack.get("version", ""),
                     oracle_pack.get("digest", ""), signature_status, client_request_id, acknowledged))
                conn.execute("INSERT INTO run_events (run_id, seq, from_state, to_state, detail) VALUES (%s, 0, NULL, %s, %s)",
                             (run_id, state, _json({"note": "run created"})))
        except Exception as exc:  # noqa: BLE001
            if "evaluation_runs_client_request_id_key" in str(exc):
                raise Conflict("a run already exists for this client_request_id", detail={"client_request_id": client_request_id}) from exc
            raise

    def find_run_by_client_request(self, client_request_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM evaluation_runs WHERE client_request_id=%s", (client_request_id,)).fetchone()
        return self.run_row(row) if row else None

    def transition_run(self, run_id: str, *, from_state: str | None, to_state: str, detail: dict[str, Any], started: bool = False) -> int:
        """Append a state event and update the run's current state atomically. Returns the event sequence number (-1 if superseded by cancellation)."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT state FROM evaluation_runs WHERE run_id=%s FOR UPDATE", (run_id,)).fetchone()
            if row is None:
                raise NotFound("run not found", detail={"run_id": run_id})
            current = row["state"]
            if current == RunState.CANCELLED.value and to_state != RunState.CANCELLED.value:
                return -1  # cancellation wins; late transitions from the worker are dropped
            if current in TERMINAL_VALUES and to_state not in TERMINAL_VALUES:
                raise Conflict(f"run {run_id} is already terminal ({current})", detail={"state": current})
            if from_state is not None and current != from_state and current not in TERMINAL_VALUES:
                detail = {**detail, "stale_from_state": from_state, "actual_state": current}
            seq = int(conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 AS seq FROM run_events WHERE run_id=%s", (run_id,)).fetchone()["seq"])
            sets = ["state=%s"]
            params: list[Any] = [to_state]
            if started:
                sets.append("started_at=COALESCE(started_at, now())")
            if to_state in TERMINAL_VALUES:
                sets.append("finished_at=now()")
            conn.execute(f"UPDATE evaluation_runs SET {', '.join(sets)} WHERE run_id=%s", (*params, run_id))
            conn.execute("INSERT INTO run_events (run_id, seq, from_state, to_state, detail) VALUES (%s,%s,%s,%s,%s)",
                         (run_id, seq, current, to_state, _json(detail)))
            return seq

    def finalize_run(self, run_id: str, *, error_code: str | None, error_detail: str | None, environment_manifest: dict[str, Any],
                     duration_ms: int) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE evaluation_runs SET error_code=%s, error_detail=%s, environment_manifest=%s, duration_ms=%s, finished_at=now() WHERE run_id=%s",
                (error_code, error_detail, _json(environment_manifest), duration_ms, run_id))

    def insert_observations(self, run_id: str, observations: Iterable[RunObservation]) -> int:
        rows = [(run_id, o.oracle_id, o.family, o.severity, o.mandatory, o.outcome.value, o.description, o.message, o.duration_ms,
                 _json(list(o.repeats))) for o in observations]
        if not rows:
            return 0
        with self.db.connect() as conn, conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO run_observations (run_id, oracle_id, family, severity, mandatory, outcome, description, message, duration_ms, repeats) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
        return len(rows)

    def insert_verdict(self, v: VerdictRecord, *, artifacts: list[EvidenceArtifact], storage_root: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO verdicts (verdict_id, run_id, seq, verdict, reason_code, failed_critical_oracles, failed_mandatory_oracles, "
                "incomplete_oracles, policy_version, policy_digest, diagnostic_scores, evidence_manifest_digest, adjudicated_at, supersedes_verdict_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (v.verdict_id, v.run_id, v.seq, v.verdict.value, v.reason_code, _json(v.failed_critical_oracles),
                 _json(v.failed_mandatory_oracles), _json(v.incomplete_oracles), v.policy_version, v.policy_digest,
                 _json(v.diagnostic_scores.model_dump()), v.evidence_manifest_digest, v.adjudicated_at, v.supersedes_verdict_id))
            for a in artifacts:
                conn.execute(
                    "INSERT INTO artifacts (sha256, digest, kind, size, storage_path) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (sha256) DO NOTHING",
                    (a.sha256, a.digest, a.kind, a.size, f"{storage_root}/{a.sha256[:2]}/{a.sha256}"))
                conn.execute("INSERT INTO run_artifacts (run_id, sha256) VALUES (%s,%s) ON CONFLICT DO NOTHING", (v.run_id, a.sha256))

    def next_verdict_seq(self, run_id: str) -> int:
        with self.db.connect() as conn:
            return int(conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 AS seq FROM verdicts WHERE run_id=%s", (run_id,)).fetchone()["seq"])

    # -- queries ---------------------------------------------------------------
    @staticmethod
    def run_row(row: dict[str, Any]) -> dict[str, Any]:
        d = dict(row)
        for k in ("created_at", "started_at", "finished_at"):
            d[k] = _iso(d.get(k))
        return d

    def get_run(self, run_id: str) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM evaluation_runs WHERE run_id=%s", (run_id,)).fetchone()
        if row is None:
            raise NotFound("run not found", detail={"run_id": run_id})
        return self.run_row(row)

    def list_runs(self, *, task_id: str | None = None, verdict: str | None = None, state: str | None = None, is_replay: bool | None = None,
                  limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        where, params = [], []
        if task_id:
            where.append("task_id=%s"); params.append(task_id)
        if state:
            where.append("state=%s"); params.append(state)
        if is_replay is not None:
            where.append("is_replay=%s"); params.append(is_replay)
        if verdict:
            if verdict == "NONE":
                where.append("NOT EXISTS (SELECT 1 FROM verdicts v WHERE v.run_id=r.run_id)")
            else:
                where.append("(SELECT v.verdict FROM verdicts v WHERE v.run_id=r.run_id ORDER BY seq DESC LIMIT 1)=%s")
                params.append(verdict)
        sql = f"""
            SELECT r.*, (SELECT v.verdict FROM verdicts v WHERE v.run_id=r.run_id ORDER BY seq DESC LIMIT 1) AS verdict
            FROM evaluation_runs r {'WHERE ' + ' AND '.join(where) if where else ''}
            ORDER BY created_at DESC LIMIT %s OFFSET %s"""
        with self.db.connect() as conn:
            rows = conn.execute(sql, (*params, limit, offset)).fetchall()
        return [self.run_row(r) for r in rows]

    def get_events(self, run_id: str) -> list[RunEvent]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT seq, from_state, to_state, at, detail FROM run_events WHERE run_id=%s ORDER BY seq", (run_id,)).fetchall()
        return [RunEvent(seq=r["seq"], from_state=r["from_state"], to_state=r["to_state"], at=_dt(r["at"]), detail=r["detail"] or {}) for r in rows]

    def get_observations(self, run_id: str) -> list[RunObservation]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT oracle_id, family, severity, mandatory, outcome, description, message, duration_ms, repeats "
                "FROM run_observations WHERE run_id=%s ORDER BY observation_id", (run_id,)).fetchall()
        return [RunObservation(oracle_id=r["oracle_id"], family=r["family"], severity=r["severity"], mandatory=r["mandatory"], outcome=r["outcome"],
                               description=r["description"], message=r["message"], duration_ms=r["duration_ms"], repeats=list(r["repeats"] or [])) for r in rows]

    def get_latest_verdict(self, run_id: str) -> VerdictRecord | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM verdicts WHERE run_id=%s ORDER BY seq DESC LIMIT 1", (run_id,)).fetchone()
        return self.verdict_row(row) if row else None

    def get_verdicts(self, run_id: str) -> list[VerdictRecord]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM verdicts WHERE run_id=%s ORDER BY seq", (run_id,)).fetchall()
        return [self.verdict_row(r) for r in rows]

    @staticmethod
    def verdict_row(d: dict[str, Any]) -> VerdictRecord:
        return VerdictRecord(verdict_id=d["verdict_id"], run_id=d["run_id"], seq=d["seq"], verdict=d["verdict"], reason_code=d["reason_code"],
                             failed_critical_oracles=d["failed_critical_oracles"], failed_mandatory_oracles=d["failed_mandatory_oracles"],
                             incomplete_oracles=d["incomplete_oracles"], policy_version=d["policy_version"], policy_digest=d["policy_digest"],
                             diagnostic_scores=d["diagnostic_scores"], evidence_manifest_digest=d["evidence_manifest_digest"],
                             adjudicated_at=_dt(d["adjudicated_at"]), supersedes_verdict_id=d["supersedes_verdict_id"])

    def get_run_artifacts(self, run_id: str) -> list[EvidenceArtifact]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT a.digest, a.kind, a.size, a.sha256 FROM run_artifacts ra JOIN artifacts a ON a.sha256=ra.sha256 WHERE ra.run_id=%s ORDER BY a.kind, a.sha256",
                (run_id,)).fetchall()
        return [EvidenceArtifact(digest=r["digest"], kind=r["kind"], size=r["size"], sha256=r["sha256"]) for r in rows]

    def recover_interrupted_runs(self, *, policy_version: str = "1", policy_digest: str = "", diagnostic_template: dict | None = None) -> list[str]:
        """Startup recovery (NFR-010, SV016).

        Runs left mid-flight by a crash or restart can never PASS: each is TERMINATED and receives an
        append-only INVALID_RUN verdict (reason WORKER_RESTARTED). Cancellation is different and
        never carries a verdict.
        """
        recovered: list[str] = []
        with self.db.transaction() as conn:
            rows = conn.execute(
                "SELECT run_id, state FROM evaluation_runs WHERE state NOT IN ('COMPLETED','TERMINATED','CANCELLED') FOR UPDATE").fetchall()
            for row in rows:
                run_id, state = row["run_id"], row["state"]
                seq = int(conn.execute("SELECT COALESCE(MAX(seq), -1) + 1 AS seq FROM run_events WHERE run_id=%s", (run_id,)).fetchone()["seq"])
                conn.execute("UPDATE evaluation_runs SET state='TERMINATED', error_code='WORKER_RESTARTED', "
                             "error_detail='execution interrupted by service restart; evidence incomplete', finished_at=now() WHERE run_id=%s", (run_id,))
                conn.execute("INSERT INTO run_events (run_id, seq, from_state, to_state, detail) VALUES (%s,%s,%s,'TERMINATED',%s)",
                             (run_id, seq, state, _json({"reason_code": "WORKER_RESTARTED"})))
                verdict_id = f"vd_{run_id[4:] if run_id.startswith('run_') else run_id}"
                if not conn.execute("SELECT 1 AS present FROM verdicts WHERE verdict_id=%s", (verdict_id,)).fetchone():
                    conn.execute(
                        "INSERT INTO verdicts (verdict_id, run_id, seq, verdict, reason_code, failed_critical_oracles, failed_mandatory_oracles, "
                        "incomplete_oracles, policy_version, policy_digest, diagnostic_scores, evidence_manifest_digest, adjudicated_at) "
                        "VALUES (%s,%s,1,'INVALID_RUN','WORKER_RESTARTED','[]','[]','[]',%s,%s,%s,NULL,now())",
                        (verdict_id, run_id, policy_version, policy_digest, _json(diagnostic_template or {
                            "authoritative": False, "affects_verdict": False, "overall": {"passed": 0, "total": 0, "ratio": None}, "families": {}})))
                recovered.append(run_id)
        return recovered

    # -- statistics ------------------------------------------------------------
    def overview(self) -> dict[str, Any]:
        with self.db.connect() as conn:
            live = conn.execute("SELECT state, COUNT(*) AS n FROM evaluation_runs WHERE is_replay=false GROUP BY state").fetchall()
            replays = conn.execute("SELECT COUNT(*) AS n FROM evaluation_runs WHERE is_replay=true").fetchone()["n"]
            verdicts = conn.execute(
                "SELECT v.verdict, COUNT(*) AS n FROM verdicts v JOIN evaluation_runs r ON r.run_id=v.run_id "
                "WHERE v.seq=(SELECT MAX(seq) FROM verdicts w WHERE w.run_id=v.run_id) GROUP BY v.verdict").fetchall()
            tasks = conn.execute("SELECT lifecycle_state, COUNT(*) AS n FROM benchmark_tasks GROUP BY lifecycle_state").fetchall()
            samples = conn.execute("SELECT kind, COUNT(*) AS n FROM trusted_sample_approvals GROUP BY kind").fetchall()
            experiments = conn.execute("SELECT COUNT(*) AS n FROM research_experiments").fetchone()["n"]
            trials = conn.execute("SELECT COUNT(*) AS n FROM research_trials").fetchone()["n"]
            last = conn.execute("SELECT MAX(created_at) AS last FROM evaluation_runs WHERE is_replay=false").fetchone()["last"]
        return {
            "live_runs": {r["state"]: int(r["n"]) for r in live},
            "replay_count": int(replays),
            "verdict_counts": {r["verdict"]: int(r["n"]) for r in verdicts},
            "tasks_by_lifecycle": {r["lifecycle_state"]: int(r["n"]) for r in tasks},
            "trusted_samples_by_kind": {r["kind"]: int(r["n"]) for r in samples},
            "research_experiments": int(experiments),
            "research_trials": int(trials),
            "last_live_run_at": _iso(last),
        }

    def verdict_breakdown_by_task(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT r.task_id, r.sample_kind, v.verdict, COUNT(*) AS n FROM evaluation_runs r JOIN verdicts v ON v.run_id=r.run_id "
                "WHERE v.seq=(SELECT MAX(seq) FROM verdicts w WHERE w.run_id=v.run_id) AND r.is_replay=false GROUP BY 1,2,3 ORDER BY 1,2,3").fetchall()
        return [{"task_id": r["task_id"], "sample_kind": r["sample_kind"], "verdict": r["verdict"], "count": int(r["n"])} for r in rows]

    # -- audit -----------------------------------------------------------------
    def audit(self, *, actor: str, role: str, action: str, resource_type: str, resource_id: str, detail: dict[str, Any], request_id: str | None = None) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (actor, role, action, resource_type, resource_id, detail, request_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (actor, role, action, resource_type, resource_id, _json(detail), request_id))

    def list_audit(self, limit: int = 200) -> list[AuditEvent]:
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT audit_id, at, actor, role, action, resource_type, resource_id, detail, request_id FROM audit_events ORDER BY audit_id DESC LIMIT %s",
                (limit,)).fetchall()
        return [AuditEvent(audit_id=r["audit_id"], at=_dt(r["at"]), actor=r["actor"], role=r["role"], action=r["action"],
                           resource_type=r["resource_type"], resource_id=r["resource_id"], detail=r["detail"] or {}, request_id=r["request_id"]) for r in rows]

    def list_rights(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT rights_id, subject_type, subject_id, license, status, provenance, notes FROM rights_records ORDER BY subject_type, subject_id").fetchall()
        return [dict(r) for r in rows]

    # -- replay import ---------------------------------------------------------
    def import_replay(self, bundle: dict[str, Any], *, storage_root: str) -> bool:
        """Import a recorded, sanitized demonstration as ``is_replay=true``. Returns False when already present."""
        run = bundle["run"]
        run_id = run["run_id"]
        with self.db.transaction() as conn:
            if conn.execute("SELECT 1 AS present FROM evaluation_runs WHERE run_id=%s", (run_id,)).fetchone():
                return False
            conn.execute(
                "INSERT INTO submissions (submission_id, task_id, task_version, submission_type, sample_id, sample_kind, artifact_digest, status, actor, created_at, detail_json) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,'RECORDED','replay-import',%s,%s) ON CONFLICT DO NOTHING",
                (run["submission_id"], run["task_id"], run["task_version"], run["submission_type"], run.get("sample_id"), run.get("sample_kind"),
                 run.get("artifact_digest"), _dt(run["created_at"]), _json({"replay": True, "source": bundle.get("source", "recorded demonstration")})))
            conn.execute(
                "INSERT INTO evaluation_runs (run_id, submission_id, task_id, task_version, state, attempt, submission_type, sample_id, sample_kind, policy_mode, "
                "policy_version, policy_digest, oracle_pack_id, oracle_pack_version, oracle_digest, signature_status, environment_manifest, error_code, error_detail, "
                "created_at, started_at, finished_at, duration_ms, is_replay, source_run_id, acknowledged_residual_risk) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,%s,%s)",
                (run_id, run["submission_id"], run["task_id"], run["task_version"], run["state"], run.get("attempt", 1), run["submission_type"],
                 run.get("sample_id"), run.get("sample_kind"), run["policy_mode"], run["policy_version"], run["policy_digest"], run.get("oracle_pack_id", ""),
                 run.get("oracle_pack_version", ""), run.get("oracle_digest", ""), run.get("signature_status", ""), _json(run.get("environment_manifest", {})),
                 run.get("error_code"), run.get("error_detail"), _dt(run["created_at"]), _dt(run.get("started_at")), _dt(run.get("finished_at")),
                 run.get("duration_ms"), run["run_id"], bool(run.get("acknowledged_residual_risk", False))))
            for e in bundle.get("events", []):
                conn.execute("INSERT INTO run_events (run_id, seq, from_state, to_state, detail, at) VALUES (%s,%s,%s,%s,%s,%s)",
                             (run_id, e["seq"], e.get("from_state"), e["to_state"], _json(e.get("detail", {})), _dt(e["at"])))
            for o in bundle.get("observations", []):
                conn.execute(
                    "INSERT INTO run_observations (run_id, oracle_id, family, severity, mandatory, outcome, description, message, duration_ms, repeats) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (run_id, o["oracle_id"], o["family"], o["severity"], o["mandatory"], o["outcome"], o.get("description", ""), o.get("message", ""),
                     o.get("duration_ms"), _json(o.get("repeats", []))))
            for v in bundle.get("verdicts", []) or ([bundle["verdict"]] if bundle.get("verdict") else []):
                conn.execute(
                    "INSERT INTO verdicts (verdict_id, run_id, seq, verdict, reason_code, failed_critical_oracles, failed_mandatory_oracles, incomplete_oracles, "
                    "policy_version, policy_digest, diagnostic_scores, evidence_manifest_digest, adjudicated_at, supersedes_verdict_id) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (v["verdict_id"], run_id, v["seq"], v["verdict"], v["reason_code"], _json(v["failed_critical_oracles"]),
                     _json(v["failed_mandatory_oracles"]), _json(v["incomplete_oracles"]), v["policy_version"], v["policy_digest"], _json(v["diagnostic_scores"]),
                     v["evidence_manifest_digest"], _dt(v["adjudicated_at"]), v.get("supersedes_verdict_id")))
            for a in (bundle.get("evidence_manifest") or {}).get("artifacts", []):
                conn.execute("INSERT INTO artifacts (sha256, digest, kind, size, storage_path) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (sha256) DO NOTHING",
                             (a["sha256"], a["digest"], a["kind"], a["size"], f"{storage_root}/{a['sha256'][:2]}/{a['sha256']}"))
                conn.execute("INSERT INTO run_artifacts (run_id, sha256) VALUES (%s,%s) ON CONFLICT DO NOTHING", (run_id, a["sha256"]))
        return True
