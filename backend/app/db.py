"""
Database access for the invoice backend.

Two modes, chosen at start-up:
- Postgres (Neon) when DATABASE_URL or POSTGRES_URL is set. Used on Vercel, where the
  file system is temporary and a SQLite file would be lost.
- SQLite (backend/data/app.db) otherwise. Used for local development.

The rest of the code writes SQL with "?" placeholders and reads rows as row["col"];
PgConnection below translates both, so main.py works the same in either mode.
"""
import json
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Optional

BASE_DIR = Path(__file__).resolve().parents[1]

IS_SERVERLESS = bool(os.getenv("VERCEL"))
_default_data_dir = Path(tempfile.gettempdir()) / "invoice-data" if IS_SERVERLESS else BASE_DIR / "data"
DATA_DIR = Path(os.getenv("DATA_DIR") or _default_data_dir)
DB_PATH = DATA_DIR / "app.db"

DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or "").strip()
USE_POSTGRES = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if USE_POSTGRES:
    import psycopg
    from psycopg.rows import dict_row

    IntegrityError: tuple = (sqlite3.IntegrityError, psycopg.errors.IntegrityError)
else:
    IntegrityError = (sqlite3.IntegrityError,)


class _PgCursor:
    def __init__(self, cur):
        self._cur = cur

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()


class PgConnection:
    """
    Minimal sqlite3-style wrapper over psycopg.

    Autocommit is on, so each statement stands alone. That matches how main.py
    recovers from IntegrityError: it carries on with more statements, which an
    aborted Postgres transaction would refuse.
    """

    def __init__(self):
        self._conn = psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row)

    @staticmethod
    def _translate(sql: str) -> str:
        # "?" placeholders -> "%s"; a literal "%" must be doubled for psycopg.
        return sql.replace("%", "%%").replace("?", "%s")

    def execute(self, sql: str, params: tuple | list = ()):
        cur = self._conn.execute(self._translate(sql), tuple(params))
        return _PgCursor(cur)

    def commit(self) -> None:
        pass  # autocommit

    def close(self) -> None:
        self._conn.close()


def get_conn():
    if USE_POSTGRES:
        return PgConnection()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


_PG_SCHEMA = [
    """
    CREATE TABLE IF NOT EXISTS documents (
      id TEXT PRIMARY KEY,
      filename TEXT NOT NULL,
      stored_path TEXT NOT NULL,
      content BYTEA,
      is_sample INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY,
      document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
      status TEXT NOT NULL,
      total_pages INTEGER,
      processed_pages INTEGER NOT NULL DEFAULT 0,
      message TEXT,
      error TEXT,
      invoice_ids_json TEXT,
      has_low_readability INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS parties (
      id TEXT PRIMARY KEY,
      type TEXT NOT NULL,
      name_raw TEXT,
      name_norm TEXT,
      ntn_raw TEXT,
      ntn_norm TEXT,
      gst_raw TEXT,
      gst_norm TEXT,
      registration_raw TEXT,
      registration_norm TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS invoices (
      id TEXT PRIMARY KEY,
      document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
      page_no INTEGER NOT NULL,
      supplier_party_id TEXT,
      buyer_party_id TEXT,
      extracted_json TEXT NOT NULL,
      edited_json TEXT,
      status TEXT NOT NULL,
      needs_rescan INTEGER NOT NULL DEFAULT 0,
      unreadable_fields_json TEXT,
      reasons_json TEXT,
      model_avg_confidence DOUBLE PRECISION,
      system_confidence DOUBLE PRECISION,
      system_reasons_json TEXT,
      field_diagnostics_json TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS app_meta (
      key TEXT PRIMARY KEY,
      value TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_invoices_document_id ON invoices(document_id)",
    "CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_document_id ON jobs(document_id)",
    "CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status)",
    "CREATE INDEX IF NOT EXISTS idx_invoices_supplier_party_id ON invoices(supplier_party_id)",
    "CREATE INDEX IF NOT EXISTS idx_invoices_buyer_party_id ON invoices(buyer_party_id)",
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_ntn_unique
      ON parties(type, ntn_norm)
      WHERE ntn_norm IS NOT NULL AND ntn_norm <> ''
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_registration_unique
      ON parties(type, registration_norm)
      WHERE registration_norm IS NOT NULL AND registration_norm <> ''
    """,
]

PG_LOCK_ID = 731001


def _init_postgres() -> None:
    conn = PgConnection()
    try:
        # Serialise schema creation across cold starts that run at the same moment.
        conn.execute("SELECT pg_advisory_lock(?)", (PG_LOCK_ID,))
        try:
            for stmt in _PG_SCHEMA:
                conn.execute(stmt)
        finally:
            conn.execute("SELECT pg_advisory_unlock(?)", (PG_LOCK_ID,))
    finally:
        conn.close()


def init_db() -> None:
    if USE_POSTGRES:
        _init_postgres()
        return

    conn = get_conn()
    try:
        conn.executescript(
            """
            PRAGMA journal_mode=WAL;

            CREATE TABLE IF NOT EXISTS documents (
              id TEXT PRIMARY KEY,
              filename TEXT NOT NULL,
              stored_path TEXT NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS jobs (
              id TEXT PRIMARY KEY,
              document_id TEXT NOT NULL,
              status TEXT NOT NULL, -- queued | running | completed | failed
              total_pages INTEGER,
              processed_pages INTEGER NOT NULL DEFAULT 0,
              message TEXT,
              error TEXT,
              invoice_ids_json TEXT,
              has_low_readability INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              FOREIGN KEY(document_id) REFERENCES documents(id)
            );

            CREATE TABLE IF NOT EXISTS parties (
              id TEXT PRIMARY KEY,
              type TEXT NOT NULL, -- supplier | buyer
              name_raw TEXT,
              name_norm TEXT,
              ntn_raw TEXT,
              ntn_norm TEXT,
              gst_raw TEXT,
              gst_norm TEXT,
              registration_raw TEXT,
              registration_norm TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS invoices (
              id TEXT PRIMARY KEY,
              document_id TEXT NOT NULL,
              page_no INTEGER NOT NULL,
              supplier_party_id TEXT,
              buyer_party_id TEXT,
              extracted_json TEXT NOT NULL,
              edited_json TEXT,
              status TEXT NOT NULL,
              needs_rescan INTEGER NOT NULL DEFAULT 0,
              unreadable_fields_json TEXT,
              reasons_json TEXT,
              model_avg_confidence REAL,
              system_confidence REAL,
              system_reasons_json TEXT,
              field_diagnostics_json TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              FOREIGN KEY(document_id) REFERENCES documents(id)
            );

            CREATE TABLE IF NOT EXISTS app_meta (
              key TEXT PRIMARY KEY,
              value TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_invoices_document_id ON invoices(document_id);
            CREATE INDEX IF NOT EXISTS idx_invoices_status ON invoices(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_document_id ON jobs(document_id);
            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);

            -- Prefer stable identifiers over names; normalize before storage.
            CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_ntn_unique
              ON parties(type, ntn_norm)
              WHERE ntn_norm IS NOT NULL AND ntn_norm <> '';
            CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_registration_unique
              ON parties(type, registration_norm)
              WHERE registration_norm IS NOT NULL AND registration_norm <> '';
            """
        )
        conn.commit()

        # If an older DB has non-partial UNIQUE indexes on identifiers, they can cause
        # failures for placeholder/blank-like IDs (or if we need to merge parties).
        # Drop those legacy indexes and ensure the partial ones exist.
        legacy = conn.execute(
            """
            SELECT name, sql
              FROM sqlite_master
             WHERE type = 'index'
               AND tbl_name = 'parties'
               AND sql LIKE 'CREATE UNIQUE INDEX%'
            """
        ).fetchall()
        for r in legacy:
            name = r["name"]
            sql = (r["sql"] or "").upper()
            if "REGISTRATION_NORM" in sql and "WHERE REGISTRATION_NORM IS NOT NULL" not in sql:
                conn.execute(f"DROP INDEX IF EXISTS {name}")
            if "NTN_NORM" in sql and "WHERE NTN_NORM IS NOT NULL" not in sql:
                conn.execute(f"DROP INDEX IF EXISTS {name}")
        # Recreate expected partial unique indexes (idempotent).
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_ntn_unique
              ON parties(type, ntn_norm)
              WHERE ntn_norm IS NOT NULL AND ntn_norm <> '';
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_parties_type_registration_unique
              ON parties(type, registration_norm)
              WHERE registration_norm IS NOT NULL AND registration_norm <> '';
            """
        )
        conn.commit()

        # Data hygiene: treat placeholder IDs as missing to avoid UNIQUE conflicts like "NA".
        # (Older DBs may already contain these.)
        conn.execute(
            """
            UPDATE parties
               SET registration_raw = NULL,
                   registration_norm = NULL,
                   updated_at = updated_at
             WHERE UPPER(COALESCE(registration_raw, '')) IN ('N/A','NA','N.A','N.A.','NOT APPLICABLE','NOTAPPLICABLE','NONE','NULL')
                OR UPPER(COALESCE(registration_norm, '')) IN ('NA','NONE','NULL');
            """
        )
        conn.execute(
            """
            UPDATE parties
               SET ntn_raw = NULL,
                   ntn_norm = NULL,
                   updated_at = updated_at
             WHERE UPPER(COALESCE(ntn_raw, '')) IN ('N/A','NA','N.A','N.A.','NOT APPLICABLE','NOTAPPLICABLE','NONE','NULL')
                OR UPPER(COALESCE(ntn_norm, '')) IN ('NA','NONE','NULL');
            """
        )
        conn.commit()

        # Lightweight migrations for existing DBs: add missing columns.
        existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(invoices)").fetchall()}
        desired = {
            "supplier_party_id": "TEXT",
            "buyer_party_id": "TEXT",
            "model_avg_confidence": "REAL",
            "system_confidence": "REAL",
            "system_reasons_json": "TEXT",
            "field_diagnostics_json": "TEXT",
        }
        for col, col_type in desired.items():
            if col not in existing_cols:
                conn.execute(f"ALTER TABLE invoices ADD COLUMN {col} {col_type}")
        doc_cols = {r["name"] for r in conn.execute("PRAGMA table_info(documents)").fetchall()}
        if "content" not in doc_cols:
            conn.execute("ALTER TABLE documents ADD COLUMN content BLOB")
        if "is_sample" not in doc_cols:
            conn.execute("ALTER TABLE documents ADD COLUMN is_sample INTEGER NOT NULL DEFAULT 0")
        conn.commit()

        # Create indexes that depend on migrated columns (avoid startup failures on old DBs).
        existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(invoices)").fetchall()}
        if "supplier_party_id" in existing_cols:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_invoices_supplier_party_id ON invoices(supplier_party_id)"
            )
        if "buyer_party_id" in existing_cols:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_invoices_buyer_party_id ON invoices(buyer_party_id)"
            )
        conn.commit()
    finally:
        conn.close()


def get_meta(conn, key: str) -> Optional[str]:
    row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn, key: str, value: str) -> None:
    conn.execute("DELETE FROM app_meta WHERE key = ?", (key,))
    conn.execute("INSERT INTO app_meta (key, value) VALUES (?, ?)", (key, value))


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(s: Optional[str]) -> Any:
    if not s:
        return None
    return json.loads(s)
