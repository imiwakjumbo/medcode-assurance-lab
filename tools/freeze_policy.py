#!/usr/bin/env python3
"""Write the frozen policy documents (policy/*.v1.json) from the executable constants.

Usage: python tools/freeze_policy.py
The JSON files are review artefacts; the Python constants are authoritative and the
loader refuses to run if the file differs from the constant (tamper detection).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medcode.domain.verdict import VERDICT_POLICY_V1  # noqa: E402
from medcode.policy.execution_policy import EXECUTION_POLICY_V1  # noqa: E402


def main() -> int:
    out = ROOT / "policy"
    out.mkdir(exist_ok=True)
    (out / "verdict_policy.v1.json").write_text(json.dumps(VERDICT_POLICY_V1, indent=2) + "\n", encoding="utf-8")
    (out / "execution_policy.v1.json").write_text(json.dumps(EXECUTION_POLICY_V1, indent=2) + "\n", encoding="utf-8")
    print("wrote", out / "verdict_policy.v1.json")
    print("wrote", out / "execution_policy.v1.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
