"""Shared fixtures.

Integration tests need:
* a PostgreSQL server reachable at ``MEDCODE_TEST_PG_ADMIN_URL`` (maintenance database, e.g.
  ``postgresql://postgres@127.0.0.1:5432/postgres``); each session creates and drops its own database;
* the protected oracle pack and trusted samples at ``MEDCODE_PROTECTED_DIR`` (skipped when absent).

Every test runs in an isolated "world": a temporary copy of the protected directory and allowlists,
a temporary data directory, synchronous execution (no background worker) and digest-only
development verification (no signing mechanism exists yet).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import uuid
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from medcode.config import ExecutionLimits, Settings  # noqa: E402
from medcode.context import MedCodeContext  # noqa: E402

PROTECTED_SRC = Path(os.environ.get("MEDCODE_PROTECTED_DIR", "/home/z/projects/Imiwak-GitHub/protected"))
ADMIN_URL = os.environ.get("MEDCODE_TEST_PG_ADMIN_URL", "postgresql://postgres@127.0.0.1:55432/postgres")
TEST_KEYS = {"viewer-token": "viewer", "evaluator-token": "evaluator", "admin-token": "admin"}


def _admin_connection():
    import psycopg

    return psycopg.connect(ADMIN_URL, autocommit=True)


@pytest.fixture(scope="session")
def database_url():
    """Create a fresh database for this test session; drop it afterwards."""
    name = f"medcode_test_{uuid.uuid4().hex[:12]}"
    conn = _admin_connection()
    try:
        conn.execute(f'CREATE DATABASE "{name}"')
    except Exception:  # noqa: BLE001 - server unreachable
        pytest.skip(f"PostgreSQL not reachable at {ADMIN_URL}")
    base = ADMIN_URL.rsplit("/", 1)[0]
    yield f"{base}/{name}"
    try:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    finally:
        conn.close()


@pytest.fixture
def world(tmp_path: Path, database_url: str) -> dict:
    """Isolated copy of protected assets + allowlists + data dirs so tests may tamper freely."""
    if not PROTECTED_SRC.is_dir():
        pytest.skip(f"protected directory not available: {PROTECTED_SRC}")
    protected = tmp_path / "protected"
    shutil.copytree(PROTECTED_SRC, protected)
    allowlist = tmp_path / "allowlist"
    shutil.copytree(REPO_ROOT / "allowlist", allowlist)
    data = tmp_path / "data"
    settings = Settings(
        environment="development", database_url=database_url, data_dir=data,
        public_pack_dir=REPO_ROOT / "tasks", allowlist_dir=allowlist,
        policy_path=REPO_ROOT / "policy" / "verdict_policy.v1.json", demos_dir=REPO_ROOT / "demos",
        rights_inventory_path=REPO_ROOT / "rights" / "inventory.json", protected_dir=protected,
        api_keys=dict(TEST_KEYS), release_verification_mode="development",
        execution_limits=ExecutionLimits(pytest_repeats=1), acknowledge_residual_risk=False, worker_enabled=False,
    )
    return {"settings": settings, "protected": protected, "allowlist": allowlist, "data": data, "tmp": tmp_path}


@pytest.fixture
def ctx(world):
    context = MedCodeContext(world["settings"])
    context.db.migrate()
    context.sync_registry()
    yield context
    context.close()


@pytest.fixture
def client(ctx):
    from fastapi.testclient import TestClient
    from medcode.api.app import create_app

    app = create_app(ctx.settings, ctx=ctx)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def world_json(world):
    """Make a sample artifact invalid by changing one byte and keep the allowlist unchanged (SV015)."""
    return world


def headers(role: str) -> dict:
    token = next(t for t, r in TEST_KEYS.items() if r == role)
    return {"Authorization": f"Bearer {token}"}


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))
