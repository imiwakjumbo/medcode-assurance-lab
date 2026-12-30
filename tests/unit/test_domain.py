"""Pure domain unit tests: digests, diff applier, verdict policy, lifecycle."""

from __future__ import annotations

import pytest

from medcode.diffpatch import PatchRejected, apply_patch
from medcode.digests import FileEntry, canonical_json, safe_relpath, sha256_bytes, tree_digest
from medcode.domain.enums import OracleOutcome, RunState, Severity, Verdict
from medcode.domain.lifecycle import InvalidTransition, can_transition
from medcode.domain.verdict import OracleResult, adjudicate, diagnostic_scores, verdict_policy_digest


# --------------------------------------------------------------------- digests
def test_tree_digest_is_order_independent_and_content_sensitive():
    a = [FileEntry("b.py", "1" * 64, 1), FileEntry("a.py", "2" * 64, 2)]
    b = [FileEntry("a.py", "2" * 64, 2), FileEntry("b.py", "1" * 64, 1)]
    assert tree_digest(a) == tree_digest(b)
    c = [FileEntry("a.py", "3" * 64, 2), FileEntry("b.py", "1" * 64, 1)]
    assert tree_digest(c) != tree_digest(a)


def test_canonical_json_is_stable():
    assert canonical_json({"b": 1, "a": [1, 2]}) == b'{"a":[1,2],"b":1}'
    assert sha256_bytes(b"x") != sha256_bytes(b"y")


@pytest.mark.parametrize("path,expected", [
    ("a/b.py", True), ("a", True), ("/abs", False), ("../x", False), ("a/../b", False), ("a\\b", False), ("", False), ("./a", False),
])
def test_safe_relpath(path, expected):
    assert safe_relpath(path) is expected


# --------------------------------------------------------------------- diff applier
BASE = {"mod.py": "def f():\n    return 1\n\n\ndef g():\n    return 2\n"}


def test_apply_simple_hunk():
    diff = "--- a/mod.py\n+++ b/mod.py\n@@ -1,3 +1,3 @@\n def f():\n-    return 1\n+    return 42\n \n"
    res = apply_patch(BASE, diff)
    assert res.touched == ["mod.py"]
    assert res.changes["mod.py"].splitlines()[1] == "    return 42"


def test_apply_rejects_context_mismatch_without_partial_changes():
    diff = "--- a/mod.py\n+++ b/mod.py\n@@ -1,3 +1,3 @@\n def f():\n-    return 999\n+    return 42\n \n"
    with pytest.raises(PatchRejected) as exc:
        apply_patch(BASE, diff)
    assert exc.value.reason_code == "CONTEXT_MISMATCH"


def test_apply_rejects_traversal_and_binary_and_unknown_file():
    with pytest.raises(PatchRejected):
        apply_patch(BASE, "--- a/../evil.py\n+++ b/../evil.py\n@@ -0,0 +0,1 @@\n+x\n")
    with pytest.raises(PatchRejected):
        apply_patch(BASE, "GIT binary patch\nliteral 4\nAcmE=\n")
    with pytest.raises(PatchRejected):
        apply_patch(BASE, "--- a/missing.py\n+++ b/missing.py\n@@ -1,1 +1,1 @@\n-a\n+b\n")


def test_apply_new_file_and_delete():
    new_file = "--- /dev/null\n+++ b/extra.py\n@@ -0,0 +0,1 @@\n+VALUE = 1\n"
    res = apply_patch(BASE, new_file)
    assert res.changes["extra.py"] == "VALUE = 1\n"
    delete = "--- a/mod.py\n+++ /dev/null\n@@ -1,6 +0,0 @@\n-def f():\n-    return 1\n-\n-\n-def g():\n-    return 2\n"
    res = apply_patch(BASE, delete)
    assert res.changes["mod.py"] is None and res.touched == ["mod.py"]


def test_empty_patch_touches_nothing():
    res = apply_patch(BASE, "")
    assert res.changes == {} and res.touched == []


# --------------------------------------------------------------------- verdict policy
def R(oid, sev="MAJOR", outcome=OracleOutcome.PASSED, mandatory=True, family="O-FUNC"):
    return OracleResult(oid, family, sev, mandatory, outcome)


@pytest.mark.parametrize("results,completed,error,expected", [
    ([R("a"), R("b")], True, None, Verdict.PASS),
    ([R("a"), R("b", outcome=OracleOutcome.FAILED)], True, None, Verdict.FAIL),
    ([R("a", sev="CRITICAL", outcome=OracleOutcome.FAILED), R("b", outcome=OracleOutcome.FAILED)], True, None, Verdict.CRITICAL_FAIL),
    ([R("a"), R("diag", outcome=OracleOutcome.FAILED, mandatory=False)], True, None, Verdict.PASS),
    ([R("a"), R("na", outcome=OracleOutcome.NOT_APPLICABLE)], True, None, Verdict.PASS),
    ([R("a"), R("b", outcome=OracleOutcome.MISSING)], True, None, Verdict.INVALID_RUN),
    ([R("a"), R("b", outcome=OracleOutcome.ERROR)], True, None, Verdict.INVALID_RUN),
    ([R("a"), R("b", outcome=OracleOutcome.SKIPPED)], True, None, Verdict.INVALID_RUN),
    ([R("a")], False, "ORACLE_TIMEOUT", Verdict.INVALID_RUN),
    ([], False, "WORKER_RESTARTED", Verdict.INVALID_RUN),
])
def test_adjudicate_matrix(results, completed, error, expected):
    assert adjudicate(results, run_completed=completed, run_error_code=error).verdict == expected


def test_incomplete_evidence_never_passes_even_if_critical_fails():
    a = adjudicate([R("c", sev="CRITICAL", outcome=OracleOutcome.FAILED), R("m", outcome=OracleOutcome.MISSING)], run_completed=True)
    assert a.verdict == Verdict.INVALID_RUN and a.incomplete == ["m"]


def test_diagnostic_scores_do_not_change_verdict():
    results = [R("a"), R("b"), R("c", sev="CRITICAL", outcome=OracleOutcome.FAILED), R("d", outcome=OracleOutcome.FAILED)]
    scores = diagnostic_scores(results)
    assert scores["affects_verdict"] is False and scores["authoritative"] is False
    base = adjudicate(results, run_completed=True)
    for perturbed in (0.0, 0.5, 1.0):
        scores["overall"]["ratio"] = perturbed
        scores["families"]["O-FUNC"]["ratio"] = perturbed
        again = adjudicate(results, run_completed=True)
        assert again.verdict == base.verdict == Verdict.CRITICAL_FAIL
        assert again.to_dict() == base.to_dict()


def test_adjudication_is_deterministic_and_policy_stamped():
    results = [R("a"), R("b", outcome=OracleOutcome.FAILED)]
    one, two = adjudicate(results, run_completed=True), adjudicate(results, run_completed=True)
    assert one.to_dict() == two.to_dict()
    assert one.policy_digest == verdict_policy_digest()


def test_non_mandatory_critical_failure_is_not_a_critical_fail():
    a = adjudicate([R("a"), R("c", sev=Severity.CRITICAL.value, outcome=OracleOutcome.FAILED, mandatory=False)], run_completed=True)
    assert a.verdict == Verdict.PASS


# --------------------------------------------------------------------- lifecycle
def test_happy_path_transitions():
    path = [RunState.RECEIVED, RunState.VALIDATING, RunState.PREPARING, RunState.RUNNING, RunState.COLLECTING, RunState.ADJUDICATING, RunState.COMPLETED]
    for a, b in zip(path, path[1:]):
        assert can_transition(a, b)


def test_terminal_states_have_no_exit():
    for state in (RunState.COMPLETED, RunState.TERMINATED, RunState.CANCELLED):
        with pytest.raises(InvalidTransition):
            from medcode.domain.lifecycle import assert_transition

            assert_transition(state, RunState.RUNNING)


def test_adjudicating_cannot_be_cancelled():
    assert not can_transition(RunState.ADJUDICATING, RunState.CANCELLED)
    assert can_transition(RunState.RUNNING, RunState.CANCELLED)
