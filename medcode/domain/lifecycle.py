"""Run lifecycle state machine (FR-019, FR-020, NFR-010).

Execution status is strictly separate from the coding verdict. Cancellation is a
terminal *state* that never carries a verdict; infrastructure failures terminate
the run with an INVALID_RUN verdict produced by the adjudicator, not by this
module.
"""

from __future__ import annotations

from ..errors import MedCodeError
from .enums import RunState

_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.RECEIVED: frozenset({RunState.VALIDATING, RunState.QUEUED, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.VALIDATING: frozenset({RunState.QUEUED, RunState.PREPARING, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.QUEUED: frozenset({RunState.PREPARING, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.PREPARING: frozenset({RunState.RUNNING, RunState.COLLECTING, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.RUNNING: frozenset({RunState.COLLECTING, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.COLLECTING: frozenset({RunState.ADJUDICATING, RunState.TERMINATED, RunState.CANCELLED}),
    RunState.ADJUDICATING: frozenset({RunState.COMPLETED, RunState.TERMINATED}),
    RunState.COMPLETED: frozenset(),
    RunState.TERMINATED: frozenset(),
    RunState.CANCELLED: frozenset(),
}


class InvalidTransition(MedCodeError):
    reason_code = "INVALID_STATE_TRANSITION"
    http_status = 409

    def __init__(self, current: RunState, target: RunState) -> None:
        super().__init__(f"invalid run state transition {current.value} -> {target.value}",
                         detail={"current": current.value, "target": target.value})
        self.current = current
        self.target = target


def can_transition(current: RunState, target: RunState) -> bool:
    return target in _TRANSITIONS[current]


def assert_transition(current: RunState, target: RunState) -> None:
    if not can_transition(current, target):
        raise InvalidTransition(current, target)
