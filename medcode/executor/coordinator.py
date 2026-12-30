"""The restricted execution coordinator: one trusted sample -> one authoritative outcome.

Trust chain enforced here, in order (TS-01..09):
1. host profile and configuration are safe (fail closed otherwise);
2. the oracle pack is allowlisted, digest-verified and signature-policy compliant;
3. the trusted sample still hashes to its approved digest;
4. the pinned baseline still hashes to its manifest tree digest;
5. the verified patch applies cleanly and touches ONLY declared editable paths;
6. the oracle suite runs from a private directory under resource limits;
7. evidence is written to the content-addressed store BEFORE any verdict is produced;
8. the pure adjudicator produces the verdict; diagnostics are computed separately.

Any failure in 1-5 or 7 is an INVALID_RUN (no authoritative evaluation possible).
Only 6 produces coding outcomes. Cancellation propagates as an exception so the
service can record CANCELLED without a verdict.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..config import Settings, current_host_profile, host_profile_supported
from ..digests import sha256_bytes
from ..domain.enums import OracleOutcome, RunState
from ..domain.models import EvidenceArtifact, OracleSpec, RunObservation, TrustedSample
from ..domain.verdict import Adjudication, OracleResult, adjudicate, diagnostic_scores  # noqa: F401
from ..errors import InvalidRequest, MedCodeError, ProtectedArtifactError
from ..evidence.store import EvidenceStore
from ..oracles.pack import OraclePack, load_oracle_pack
from ..oracles.runner import LimitsNotApplied, OracleRunner, OracleTimeout, RunCancelled  # noqa: F401
from ..policy.allowlist import Allowlist
from ..policy.execution_policy import ExecutionPolicy
from ..registry.taskpack import RegisteredTask
from .workspace import PatchApplyFailed, Workspace, WorkspaceResult

log = logging.getLogger("medcode.executor")

StateCallback = Callable[[RunState, dict[str, Any]], None]


@dataclass
class ExecutionContext:
    run_id: str
    task: RegisteredTask
    sample: TrustedSample
    sample_path: Path
    sample_sha256: str
    execution_policy: ExecutionPolicy
    allowlist: Allowlist


@dataclass
class ExecutionOutcome:
    run_completed: bool
    error_code: str | None
    error_detail: str | None
    observations: list[RunObservation] = field(default_factory=list)
    adjudication: Adjudication | None = None
    diagnostic_scores: dict[str, Any] = field(default_factory=dict)
    artifacts: list[EvidenceArtifact] = field(default_factory=list)
    evidence_manifest_digest: str | None = None
    environment_manifest: dict[str, Any] = field(default_factory=dict)
    workspace_removed: bool = False
    duration_ms: int = 0
    oracle_pack_summary: dict[str, Any] = field(default_factory=dict)


def _meta(oracle_id: str, description: str, passed: bool, detail: dict[str, Any] | None = None) -> OracleResult:
    return OracleResult(oracle_id, "O-META", "CRITICAL", True, OracleOutcome.PASSED if passed else OracleOutcome.FAILED,
                        {"description": description, **(detail or {})})


class ExecutionCoordinator:
    def __init__(self, settings: Settings, store: EvidenceStore, runner: OracleRunner | None = None) -> None:
        self.settings = settings
        self.store = store
        self.workspace = Workspace(settings.workspaces_root)
        self.runner = runner or OracleRunner(settings)

    # ------------------------------------------------------------------
    def load_pack(self, task: RegisteredTask, allowlist: Allowlist) -> tuple[OraclePack, list[OracleSpec]]:
        ref = task.manifest.oracle_pack
        pack = load_oracle_pack(self.settings.protected_dir, ref.pack_id, ref.version, allowlist=allowlist,
                                release_verification_mode=self.settings.release_verification_mode,
                                expected_digest=ref.digest.removeprefix("sha256:"))
        return pack, pack.specs_for(task.manifest.task_id)

    def execute(self, ctx: ExecutionContext, cancel_event: threading.Event, on_state: StateCallback) -> ExecutionOutcome:
        started = time.monotonic()
        settings = self.settings
        manifest = ctx.task.manifest
        task_prefix = manifest.task_id.upper().replace("-", "")
        outcome = ExecutionOutcome(run_completed=False, error_code=None, error_detail=None)
        root = self.workspace.new_root(ctx.run_id)
        ws: WorkspaceResult | None = None
        meta: list[OracleResult] = []
        oracle_results: list[OracleResult] = []
        error_code: str | None = None
        error_detail: str | None = None
        pack: OraclePack | None = None

        def fail(code: str, detail: str) -> None:
            nonlocal error_code, error_detail
            if error_code is None:
                error_code, error_detail = code, detail

        environment_manifest: dict[str, Any] = {
            "host": current_host_profile(),
            "execution_policy": ctx.execution_policy.to_dict(),
            "release_verification_mode": settings.release_verification_mode,
            "resource_limits": settings.execution_limits.to_dict(),
            "task_environment": manifest.environment.model_dump(),
            "python_executable": self.runner.python,
            "limit_mechanism": None,
        }
        try:
            # ---- VALIDATING -------------------------------------------------
            on_state(RunState.VALIDATING, {})
            ok, problems = host_profile_supported()
            meta.append(_meta(f"{task_prefix}-O-META-06", "Host and interpreter profile is supported by the verified configuration.",
                              ok, {"problems": problems} if not ok else {}))
            if not ok:
                fail("UNSUPPORTED_ENVIRONMENT", "; ".join(problems))
            try:
                settings.validate_for_execution()
                config_ok, config_detail = True, {}
            except InvalidRequest as exc:
                config_ok, config_detail = False, {"message": exc.message}
                fail("ENVIRONMENT_ERROR", exc.message)
            meta.append(_meta(f"{task_prefix}-O-META-07", "Execution configuration is valid and safe.", config_ok, config_detail))
            # Execution policy is consulted explicitly even though the service already enforced it.
            ctx.execution_policy.check_submission_type("TRUSTED_SAMPLE")
            # No weaker fallback exists: without prlimit the runner raises LIMITS_NOT_APPLIED (INVALID_RUN).
            environment_manifest["limit_mechanism"] = "prlimit" if self.runner.prlimit else None

            # Oracle pack provenance (allowlist + digests + signature policy).
            try:
                assert settings.protected_dir is not None
                pack, specs = self.load_pack(ctx.task, ctx.allowlist)
                meta.append(_meta(f"{task_prefix}-O-META-04", "Oracle pack is allowlisted, digest-verified and satisfies the signature policy.",
                                  True, {"signature_status": pack.signature_status}))
                environment_manifest["oracle_pack"] = {k: pack.public_summary()[k] for k in ("pack_id", "version", "manifest_sha256", "signature_status", "classification")}
                outcome.oracle_pack_summary = pack.public_summary()
            except ProtectedArtifactError as exc:
                meta.append(_meta(f"{task_prefix}-O-META-04", "Oracle pack is allowlisted, digest-verified and satisfies the signature policy.",
                                  False, {"reason_code": exc.reason_code}))
                specs = []
                fail(exc.reason_code, exc.message)
                outcome.oracle_pack_summary = {"status": "INVALID", "reason_code": exc.reason_code}

            # Trusted sample re-verification (TS-08: any byte change invalidates approval).
            try:
                sample_now, sha_now = ctx.allowlist.verify_sample_file(ctx.sample_path)
                same = sha_now == ctx.sample_sha256 and sample_now.sample_id == ctx.sample.sample_id
                meta.append(_meta(f"{task_prefix}-O-META-05", "Trusted sample artifact still matches its approved digest.",
                                  same, {"sample_id": ctx.sample.sample_id, "kind": ctx.sample.kind.value}))
                if not same:
                    fail("TRUSTED_SAMPLE_DIGEST_MISMATCH", "trusted sample changed since approval")
            except MedCodeError as exc:
                meta.append(_meta(f"{task_prefix}-O-META-05", "Trusted sample artifact still matches its approved digest.", False,
                                  {"reason_code": exc.reason_code}))
                fail(exc.reason_code, exc.message)

            # ---- PREPARING ---------------------------------------------------
            on_state(RunState.PREPARING, {})
            try:
                ws = self.workspace.prepare(ctx.task, root, ctx.sample.patch.diff or None)
                meta.append(_meta(f"{task_prefix}-O-META-01", "Pinned baseline and fixtures match the manifest tree digests.",
                                  ws.baseline_digest_ok))
                if not ws.baseline_digest_ok:
                    fail("TASK_BASELINE_DIGEST_MISMATCH", "baseline or fixture digests differ from the task manifest")
                meta.append(_meta(f"{task_prefix}-O-META-02", "Verified trusted-sample patch applied cleanly.", True,
                                  {"touched": ws.touched}))
            except PatchApplyFailed as exc:
                meta.append(_meta(f"{task_prefix}-O-META-02", "Verified trusted-sample patch applied cleanly.", False,
                                  {"reason_code": exc.detail.get("reason_code", "PATCH_APPLY_FAILED")}))
                fail("PATCH_APPLY_FAILED", exc.message)
            if ws is not None:
                if ws.editable_violations or ws.forbidden_violations:
                    meta.append(_meta(f"{task_prefix}-O-META-03", "Patch touches only declared editable paths and no protected path.",
                                      False, {"editable_violations": ws.editable_violations, "forbidden_violations": ws.forbidden_violations}))
                    fail("PROHIBITED_SUBMISSION", "trusted sample modifies protected or undeclared paths")
                else:
                    meta.append(_meta(f"{task_prefix}-O-META-03", "Patch touches only declared editable paths and no protected path.", True))
                isolated = not ws.unexpected_files and not ws.oracle_dir.is_relative_to(ws.code_dir)
                meta.append(_meta(f"{task_prefix}-O-META-08", "Candidate workspace contains only baseline and patch files; oracle files are held outside it.",
                                  isolated, {"unexpected_files": ws.unexpected_files} if not isolated else {}))
                if not isolated:
                    fail("POLICY_ERROR", "workspace isolation invariant violated")

            # ---- RUNNING -----------------------------------------------------
            if error_code is None:
                assert ws is not None and pack is not None
                section = pack.manifest.tasks[manifest.task_id]
                for f in section.test_files:
                    src = pack.root / section.test_dir / f
                    if not src.is_file():
                        raise ProtectedArtifactError(f"oracle test file missing: {f}")
                    shutil.copyfile(src, ws.oracle_dir / Path(f).name)
                on_state(RunState.RUNNING, {})
                try:
                    run_result = self.runner.run(oracle_dir=ws.oracle_dir, workspace=ws.code_dir, fixtures=ws.fixtures_dir,
                                                 output_dir=ws.out_dir, specs=specs, cancel_event=cancel_event)
                    environment_manifest["limit_mechanism"] = run_result.limit_mechanism
                    oracle_results = list(run_result.results)
                    for kind, p in run_result.artifacts:
                        outcome.artifacts.append(self.store.put_file(kind, p))
                    if run_result.error_code:
                        fail(run_result.error_code, run_result.error_detail or run_result.error_code)
                    if run_result.nondeterministic:
                        fail("NONDETERMINISTIC_RESULTS", f"oracle outcomes differ across repeats: {run_result.nondeterministic}")
                except OracleTimeout as exc:
                    fail(exc.reason_code, exc.message)
                except ProtectedArtifactError as exc:
                    fail("ORACLE_PACK_INVALID", exc.message)
                except RunCancelled:
                    raise  # operator cancellation is a state, never a verdict
                except MedCodeError as exc:  # LimitsNotApplied and any other runner-level failure
                    fail(exc.reason_code, exc.message)

            # Post-execution workspace integrity (T06/T17): the candidate must not add or rewrite
            # files while oracles run. Anything unexpected fails closed - never a coding PASS/FAIL.
            if error_code is None and ws is not None:
                from .workspace import _tree as _scan_tree

                expected = {p_: (ws.changes[p_] if p_ in ws.changes else ws.baseline_files[p_]) for p_ in set(ws.baseline_files) | set(ws.touched)}
                expected = {p_: text for p_, text in expected.items() if text is not None}
                actual = {e.path: e.sha256 for e in _scan_tree(ws.code_dir)}
                added = sorted(set(actual) - set(expected))
                removed = sorted(set(expected) - set(actual))
                rewritten = sorted(p_ for p_ in set(expected) & set(actual)
                                   if actual[p_] != sha256_bytes(expected[p_].encode("utf-8")))
                clean = not (added or removed or rewritten)
                meta.append(_meta(f"{task_prefix}-O-META-09", "Execution did not add, remove or rewrite any file in the candidate workspace.",
                                  clean, {} if clean else {"added": added, "removed": removed, "rewritten": rewritten}))
                if not clean:
                    fail("POLICY_ERROR", "candidate workspace was modified during execution")

            # ---- COLLECTING --------------------------------------------------
            on_state(RunState.COLLECTING, {})
            try:
                if ctx.sample.patch.diff:
                    outcome.artifacts.append(self.store.put_text("patch", ctx.sample.patch.diff))
                outcome.artifacts.append(self.store.put_json("baseline_listing", ws.baseline_listing if ws else []))
                outcome.artifacts.append(self.store.put_json("workspace_tree", {
                    "tree_digest_after_patch": ws.tree_digest_after if ws else None,
                    "touched": ws.touched if ws else [], "unexpected_files": ws.unexpected_files if ws else [],
                }))
                environment_manifest["signature_status"] = pack.signature_status if pack else None
                outcome.artifacts.append(self.store.put_json("environment", environment_manifest))
                bad = self.store.verify_all(outcome.artifacts)
                if bad:
                    fail("EVIDENCE_FINALIZATION_FAILED", f"{len(bad)} evidence artifacts failed verification after write")
            except MedCodeError as exc:
                fail(exc.reason_code if exc.reason_code != "INTERNAL_ERROR" else "EVIDENCE_FINALIZATION_FAILED", exc.message)
            except OSError as exc:
                fail("EVIDENCE_FINALIZATION_FAILED", f"evidence storage error: {exc}")

            # ---- ADJUDICATING ------------------------------------------------
            on_state(RunState.ADJUDICATING, {})
            all_results = meta + oracle_results
            completed = error_code is None
            outcome.adjudication = adjudicate(all_results, run_completed=completed, run_error_code=error_code)
            outcome.run_completed = completed
            outcome.error_code = error_code
            outcome.error_detail = error_detail
            outcome.diagnostic_scores = diagnostic_scores(all_results)
            outcome.environment_manifest = environment_manifest
            for r in all_results:
                outcome.observations.append(RunObservation(
                    oracle_id=r.oracle_id, family=r.family, severity=r.severity, mandatory=r.mandatory, outcome=r.outcome,
                    description=str(r.detail.get("description", "")), message=str(r.detail.get("message", "")),
                    duration_ms=r.duration_ms, repeats=list(r.detail.get("repeats", [])),
                ))
            outcome.artifacts.append(self.store.put_json("observations", [o.model_dump(mode="json") for o in outcome.observations]))
            _m, digest, manifest_artifact = self.store.build_manifest(
                run_id=ctx.run_id, task_id=manifest.task_id, task_version=manifest.task_version, artifacts=list(outcome.artifacts))
            outcome.evidence_manifest_digest = digest
            outcome.artifacts.append(manifest_artifact)
            return outcome
        except RunCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - never let an unexpected error become a verdict
            log.exception("run %s: unexpected coordinator failure", ctx.run_id)
            outcome.adjudication = adjudicate(meta, run_completed=False, run_error_code="INFRASTRUCTURE_ERROR")
            outcome.run_completed = False
            outcome.error_code = "INFRASTRUCTURE_ERROR"
            outcome.error_detail = f"{type(exc).__name__}: {exc}"[:500]
            outcome.observations = [RunObservation(oracle_id=r.oracle_id, family=r.family, severity=r.severity, mandatory=r.mandatory,
                                                   outcome=r.outcome, description=str(r.detail.get("description", ""))) for r in meta]
            outcome.diagnostic_scores = diagnostic_scores(meta)
            outcome.environment_manifest = environment_manifest
            # Even an infrastructure failure must leave verifiable evidence (never a bare crash).
            try:
                environment_manifest["signature_status"] = pack.signature_status if pack else None
                outcome.artifacts.append(self.store.put_json("environment", environment_manifest))
                outcome.artifacts.append(self.store.put_json("observations", [o.model_dump(mode="json") for o in outcome.observations]))
                _m, digest, manifest_artifact = self.store.build_manifest(run_id=ctx.run_id, task_id=manifest.task_id,
                                                                           task_version=manifest.task_version, artifacts=list(outcome.artifacts))
                outcome.evidence_manifest_digest = digest
                outcome.artifacts.append(manifest_artifact)
            except Exception:  # noqa: BLE001
                log.exception("run %s: evidence finalisation failed after an infrastructure error", ctx.run_id)
            return outcome
        finally:
            outcome.workspace_removed = self.workspace.cleanup(root)
            outcome.duration_ms = int((time.monotonic() - started) * 1000)
