"""Evaluator-controlled oracle packs: verification and execution (protected assets).

Nothing in this package is reachable from a candidate workspace. The oracle
source lives under ``MEDCODE_PROTECTED_DIR`` and is copied into a private
per-run directory only for the duration of a run.
"""

from .pack import OraclePack, OraclePackError, load_oracle_pack  # noqa: F401
from .runner import OracleRunResult, OracleRunner, OracleTimeout, RunCancelled  # noqa: F401
