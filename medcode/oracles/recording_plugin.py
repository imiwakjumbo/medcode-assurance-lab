"""pytest plugin (loaded with ``-p medcode.oracles.recording_plugin``) that records exact node ids and outcomes.

The evaluator owns this module; it is part of the platform package and is never
present in a candidate workspace. The oracle runner uses the JSON record as the
authoritative per-test outcome source and cross-checks it against pytest's own
JUnit XML, which is retained as an independent evidence artifact.
"""

from __future__ import annotations

import json
import os
import time

_RECORD: list[dict] = []
_START: dict[str, float] = {}


def pytest_runtest_logreport(report) -> None:  # noqa: ANN001
    nodeid = report.nodeid
    when = report.when
    if when == "setup":
        _START[nodeid] = time.monotonic()
    outcome = report.outcome  # passed | failed | skipped | xfailed...
    if when == "teardown" and outcome == "passed":
        return  # teardown success is implied; record only failures in teardown
    phase_outcome = outcome
    if when == "call" and outcome == "skipped":
        phase_outcome = "skipped"
    _RECORD.append({"nodeid": nodeid, "when": when, "outcome": phase_outcome,
                    "duration_ms": int((time.monotonic() - _START.get(nodeid, time.monotonic())) * 1000),
                    "wasxfail": getattr(report, "wasxfail", None) is not None})


def pytest_sessionfinish(session, exitstatus) -> None:  # noqa: ANN001
    path = os.environ.get("MEDCODE_ORACLE_RECORD_PATH")
    if not path:
        return
    items = []
    for item in getattr(session, "items", []):
        items.append(str(item.nodeid))
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"exitstatus": int(exitstatus), "collected": items, "reports": _RECORD}, fh)
