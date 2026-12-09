from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any, Generator

import pymysql
from pymysql.cursors import DictCursor
from fastapi import HTTPException, status

from app.config import settings

_CONTROL_SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    db_name TEXT NOT NULL UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    full_name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    user_id INTEGER NULL,
    action TEXT NOT NULL,
    resource TEXT NULL,
    details TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

_TENANT_SCHEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS vendors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    contact_email TEXT,
    phone TEXT,
    payment_terms TEXT,
    rating REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT,
    unit_price REAL NOT NULL,
    cost_price REAL NOT NULL,
    vendor_id INTEGER NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (vendor_id) REFERENCES vendors(id)
);

CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    warehouse TEXT NOT NULL,
    quantity_on_hand INTEGER NOT NULL DEFAULT 0,
    reorder_level INTEGER NOT NULL DEFAULT 10,
    unit_cost REAL NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS sales_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT NOT NULL UNIQUE,
    customer_name TEXT NOT NULL,
    status TEXT NOT NULL,
    total_amount REAL NOT NULL,
    order_date TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sales_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sales_order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    line_total REAL NOT NULL,
    FOREIGN KEY (sales_order_id) REFERENCES sales_orders(id),
    FOREIGN KEY (product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_number TEXT NOT NULL UNIQUE,
    vendor_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    total_amount REAL NOT NULL,
    order_date TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (vendor_id) REFERENCES vendors(id)
);

CREATE TABLE IF NOT EXISTS purchase_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_cost REAL NOT NULL,
    line_total REAL NOT NULL,
    FOREIGN KEY (purchase_order_id) REFERENCES purchase_orders(id),
    FOREIGN KEY (product_id) REFERENCES products(id)
);
"""


class _SqliteCursor:
    def __init__(self, cursor: sqlite3.Cursor) -> None:
        self._cursor = cursor

    def __enter__(self) -> "_SqliteCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self._cursor.close()

    def execute(self, query: str, params: tuple | list | None = None) -> "_SqliteCursor":
        translated = query.replace("%s", "?")
        if params is None:
            self._cursor.execute(translated)
        else:
            self._cursor.execute(translated, params)
        return self

    def fetchone(self) -> dict | None:
        row = self._cursor.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self) -> list[dict]:
        return [dict(row) for row in self._cursor.fetchall()]


class _SqliteConnection:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._conn.row_factory = sqlite3.Row

    def cursor(self) -> _SqliteCursor:
        return _SqliteCursor(self._conn.cursor())

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def ensure_sqlite_dbs_initialized(sqlite_dir: str | None = None) -> None:
    base = Path(sqlite_dir or settings.sqlite_dir)
    base.mkdir(parents=True, exist_ok=True)

    control_path = base / "control_db.sqlite"
    if not control_path.exists():
        conn = sqlite3.connect(str(control_path))
        try:
            conn.executescript(_CONTROL_SCHEMA_SQLITE)
            conn.commit()
        finally:
            conn.close()

    for db_name in settings.tenant_db_map.values():
        tenant_path = base / f"{db_name}.sqlite"
        if not tenant_path.exists():
            conn = sqlite3.connect(str(tenant_path))
            try:
                conn.executescript(_TENANT_SCHEMA_SQLITE)
                conn.commit()
            finally:
                conn.close()


def _open_sqlite(db_name: str, readonly: bool = False) -> _SqliteConnection:
    ensure_sqlite_dbs_initialized(settings.sqlite_dir)
    db_path = (Path(settings.sqlite_dir) / f"{db_name}.sqlite").resolve()
    if readonly:
        # security: enforce read-only access at the SQLite driver level
        raw_conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
    else:
        raw_conn = sqlite3.connect(str(db_path))
    return _SqliteConnection(raw_conn)


def resolve_tenant_db(tenant_id: str) -> str:
    # security: only allow pre-registered tenant IDs mapped to known DB names
    db_name = settings.tenant_db_map.get(tenant_id)
    if not db_name:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Unknown tenant",
        )
    return db_name


@contextmanager
def control_db_conn() -> Generator[Any, None, None]:
    if settings.db_engine == "sqlite":
        conn = _open_sqlite("control_db", readonly=False)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

    # security: connect to control_db using least-privilege erp_control user (never root)
    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=settings.control_db_user,
        password=settings.control_db_password or "",
        database="control_db",
        cursorclass=DictCursor,
        autocommit=False,
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def tenant_db_conn(
    tenant_id: str, readonly: bool = True
) -> Generator[Any, None, None]:
    db_name = resolve_tenant_db(tenant_id)

    if settings.db_engine == "sqlite":
        conn = _open_sqlite(db_name, readonly=readonly)
        try:
            yield conn
        finally:
            conn.close()
        return

    # security: per-tenant read-only MySQL user bound strictly to the JWT-verified tenant
    user = f"{settings.readonly_db_user_prefix}{tenant_id}"
    password = settings.readonly_db_password or ""
    conn = pymysql.connect(
        host=settings.mysql_host,
        port=settings.mysql_port,
        user=user,
        password=password,
        database=db_name,
        cursorclass=DictCursor,
        autocommit=True,
    )
    try:
        # security: cap read-only AI/query execution time at 3 seconds
        with conn.cursor() as cur:
            cur.execute("SET SESSION MAX_EXECUTION_TIME=3000")
        yield conn
    finally:
        conn.close()
