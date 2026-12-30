"""Frozen verdict policy document loading with tamper detection."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..digests import canonical_json
from ..domain.verdict import VERDICT_POLICY_V1, verdict_policy_digest
from ..errors import PolicyTamperDetected


def load_verdict_policy(path: Path | str | None = None) -> dict[str, Any]:
    """Return the verdict policy document. When a file path is given, it must be byte-equivalent to the built-in policy."""
    if path is None:
        return dict(VERDICT_POLICY_V1)
    p = Path(path)
    if not p.is_file():
        # The frozen document is optional for local tooling; the built-in policy is authoritative.
        return dict(VERDICT_POLICY_V1)
    doc = json.loads(p.read_text(encoding="utf-8"))
    if canonical_json(doc) != canonical_json(VERDICT_POLICY_V1) or verdict_policy_digest(doc) != verdict_policy_digest(VERDICT_POLICY_V1):
        raise PolicyTamperDetected(
            "policy/verdict_policy.v1.json differs from the executable verdict policy; refusing to run with an unreviewed policy",
            detail={"file_digest": verdict_policy_digest(doc), "builtin_digest": verdict_policy_digest(VERDICT_POLICY_V1)},
        )
    return dict(VERDICT_POLICY_V1)
