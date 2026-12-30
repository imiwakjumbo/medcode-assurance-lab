"""Database access: connection pool, migrations, health."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ..digests import sha256_text
from ..errors import ServiceUnavailable, StorageUnavailable

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
MIGRATION_LOCK_KEY = 7421_001


@dataclass(frozen=True)
class MigrationRecord:
    version: int
    name: str
    digest: str


class Database:
    def __init__(self, database_url: str, *, min_size: int = 1, max_size: int = 10) -> None:
        self.database_url = database_url
        self._pool: ConnectionPool | None = None
        self._min, self._max = min_size, max_size
        self._lock = threading.Lock()

    @property
    def pool(self) -> ConnectionPool:
        with self._lock:
            if self._pool is None:
                try:
                    self._pool = ConnectionPool(self.database_url, min_size=self._min, max_size=self._max, open=True, timeout=15)
                except Exception as exc:  # noqa: BLE001
                    raise StorageUnavailable(f"cannot connect to PostgreSQL: {exc}", detail={}) from exc
            return self._pool

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        conn = self.pool.getconn()
        conn.row_factory = dict_row  # every query returns dict rows keyed by column name
        try:
            yield conn
            if conn.info.transaction_status == psycopg.pq.TransactionStatus.INTRANS:
                conn.commit()
        except Exception:
            if conn.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
                conn.rollback()
            raise
        finally:
            self.pool.putconn(conn)

    @contextmanager
    def transaction(self) -> Iterator[psycopg.Connection]:
        with self.connect() as conn:
            with conn.transaction():
                yield conn

    def close(self) -> None:
        with self._lock:
            if self._pool is not None:
                self._pool.close()
                self._pool = None

    # -- migrations ---------------------------------------------------------
    @staticmethod
    def pending_migrations(applied: dict[int, str]) -> list[MigrationRecord]:
        records = []
        for sql_file in sorted(MIGRATIONS_DIR.glob("*.sql")):
            version = int(sql_file.name.split("_", 1)[0])
            digest = sha256_text(sql_file.read_text(encoding="utf-8"))
            records.append(MigrationRecord(version, sql_file.stem, digest))
        if not records:
            raise StorageUnavailable("no migrations found", detail={"dir": str(MIGRATIONS_DIR)})
        # Applied migrations whose on-disk digest changed = tampered schema source -> fail closed.
        for rec in records:
            if rec.version in applied and applied[rec.version] != rec.digest:
                raise StorageUnavailable(f"applied migration {rec.version} differs from the on-disk file", detail={"version": rec.version})
        return [r for r in records if r.version not in applied]

    def migrate(self) -> list[MigrationRecord]:
        with self.connect() as conn:
            applied = {int(r["version"]): r["digest"] for r in conn.execute("SELECT version, digest FROM schema_migrations").fetchall()} if _table_exists(conn, "schema_migrations") else {}
            pending = self.pending_migrations(applied)
            if not pending:
                return []
            conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATION_LOCK_KEY,))
            try:
                for rec in pending:
                    sql = (MIGRATIONS_DIR / f"{rec.name}.sql").read_text(encoding="utf-8")
                    with conn.transaction():
                        conn.execute(sql)
                        conn.execute("INSERT INTO schema_migrations (version, name, digest) VALUES (%s, %s, %s)",
                                     (rec.version, rec.name, rec.digest))
            finally:
                conn.execute("SELECT pg_advisory_unlock(%s)", (MIGRATION_LOCK_KEY,))
            return pending

    def applied_migrations(self) -> list[tuple[int, str, str]]:
        with self.connect() as conn:
            if not _table_exists(conn, "schema_migrations"):
                return []
            return [(int(r["version"]), r["name"], r["digest"]) for r in conn.execute("SELECT version, name, digest FROM schema_migrations ORDER BY version").fetchall()]

    def ping(self) -> bool:
        try:
            with self.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except Exception:  # noqa: BLE001
            return False

    def server_version(self) -> str:
        try:
            with self.connect() as conn:
                return conn.execute("SHOW server_version").fetchone()["server_version"]
        except Exception:  # noqa: BLE001
            raise ServiceUnavailable("database unavailable", detail={})


def _table_exists(conn: psycopg.Connection, name: str) -> bool:
    row = conn.execute("SELECT to_regclass(%s)", (name,)).fetchone()
    return row is not None and row["to_regclass"] is not None
