import sqlite3
from datetime import datetime
from pathlib import Path
from backend.config import SQLITE_DB, DATA_DIR


def _get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(SQLITE_DB))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = _get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS coupon_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'running',
            coupon_type TEXT,
            brand_name TEXT,
            event_name TEXT,
            valid_from TEXT,
            valid_to TEXT,
            discount_type TEXT,
            discount_percent INTEGER,
            min_purchase INTEGER,
            max_discount INTEGER,
            max_issue INTEGER,
            option_ids TEXT,
            error_message TEXT,
            requested_id TEXT,
            coupon_id TEXT
        );

        CREATE TABLE IF NOT EXISTS option_id_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            option_id TEXT NOT NULL UNIQUE,
            product_name TEXT DEFAULT '',
            first_used_at TEXT NOT NULL,
            last_used_at TEXT NOT NULL,
            use_count INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS schedules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            title TEXT NOT NULL,
            brand_name TEXT NOT NULL,
            discount_type TEXT NOT NULL DEFAULT '정률',
            discount_percent INTEGER NOT NULL DEFAULT 30,
            min_purchase INTEGER NOT NULL DEFAULT 5000,
            max_discount INTEGER NOT NULL DEFAULT 3000,
            max_issue INTEGER NOT NULL DEFAULT 100,
            option_ids TEXT NOT NULL,
            contract_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS schedule_coupons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            schedule_id INTEGER NOT NULL,
            coupon_id TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            created_at TEXT,
            error_message TEXT,
            FOREIGN KEY (schedule_id) REFERENCES schedules(id)
        );
    """)
    # Migrate: add new columns if missing (for existing DBs)
    _migrate_add_column(conn, "coupon_runs", "requested_id", "TEXT")
    _migrate_add_column(conn, "coupon_runs", "coupon_id", "TEXT")
    conn.commit()
    conn.close()


def _migrate_add_column(conn, table, column, col_type):
    try:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
    except sqlite3.OperationalError:
        pass  # column already exists


def log_run(
    coupon_type: str,
    brand_name: str,
    event_name: str,
    valid_from: str,
    valid_to: str,
    discount_type: str,
    discount_percent: int,
    min_purchase: int,
    max_discount: int,
    max_issue: int,
    option_ids: str,
) -> int:
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO coupon_runs
           (run_at, status, coupon_type, brand_name, event_name,
            valid_from, valid_to, discount_type, discount_percent,
            min_purchase, max_discount, max_issue, option_ids)
           VALUES (?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            datetime.now().isoformat(),
            coupon_type, brand_name, event_name,
            valid_from, valid_to,
            discount_type, discount_percent,
            min_purchase, max_discount, max_issue,
            option_ids,
        ),
    )
    run_id = cur.lastrowid
    conn.commit()
    conn.close()
    return run_id


def update_run_status(run_id: int, status: str, error_message: str | None = None,
                      requested_id: str | None = None, coupon_id: str | None = None):
    conn = _get_conn()
    conn.execute(
        "UPDATE coupon_runs SET status=?, error_message=?, requested_id=?, coupon_id=? WHERE id=?",
        (status, error_message, requested_id, coupon_id, run_id),
    )
    conn.commit()
    conn.close()


def get_recent_runs(limit: int = 30) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM coupon_runs ORDER BY id DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_last_coupon_end_time() -> datetime | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT valid_to FROM coupon_runs WHERE status='success' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    conn.close()
    if row and row["valid_to"]:
        return datetime.fromisoformat(row["valid_to"])
    return None


def upsert_option_ids(option_ids: list[str]):
    now = datetime.now().isoformat()
    conn = _get_conn()
    for oid in option_ids:
        oid = oid.strip()
        if not oid:
            continue
        existing = conn.execute(
            "SELECT id FROM option_id_history WHERE option_id=?", (oid,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE option_id_history SET last_used_at=?, use_count=use_count+1 WHERE option_id=?",
                (now, oid),
            )
        else:
            conn.execute(
                "INSERT INTO option_id_history (option_id, first_used_at, last_used_at) VALUES (?, ?, ?)",
                (oid, now, now),
            )
    conn.commit()
    conn.close()


def get_option_id_history() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM option_id_history ORDER BY last_used_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_option_id_product_name(option_id: str, product_name: str):
    conn = _get_conn()
    conn.execute(
        "UPDATE option_id_history SET product_name=? WHERE option_id=?",
        (product_name, option_id),
    )
    conn.commit()
    conn.close()


# --- Schedule CRUD ---

def create_schedule(
    name: str, start_date: str, end_date: str, title: str,
    brand_name: str, discount_type: str, discount_percent: int,
    min_purchase: int, max_discount: int, max_issue: int,
    option_ids: str, contract_id: str,
) -> int:
    now = datetime.now().isoformat()
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO schedules
           (name, status, start_date, end_date, title, brand_name,
            discount_type, discount_percent, min_purchase, max_discount,
            max_issue, option_ids, contract_id, created_at, updated_at)
           VALUES (?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, start_date, end_date, title, brand_name,
         discount_type, discount_percent, min_purchase, max_discount,
         max_issue, option_ids, contract_id, now, now),
    )
    schedule_id = cur.lastrowid
    conn.commit()
    conn.close()
    return schedule_id


def get_all_schedules() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM schedules ORDER BY id DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_schedule(schedule_id: int) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM schedules WHERE id=?", (schedule_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_schedule_status(schedule_id: int, status: str):
    conn = _get_conn()
    conn.execute(
        "UPDATE schedules SET status=?, updated_at=? WHERE id=?",
        (status, datetime.now().isoformat(), schedule_id),
    )
    conn.commit()
    conn.close()


def update_schedule(schedule_id: int, **kwargs):
    conn = _get_conn()
    kwargs["updated_at"] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [schedule_id]
    conn.execute(f"UPDATE schedules SET {sets} WHERE id=?", vals)
    conn.commit()
    conn.close()


def delete_schedule(schedule_id: int):
    conn = _get_conn()
    conn.execute("DELETE FROM schedule_coupons WHERE schedule_id=?", (schedule_id,))
    conn.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))
    conn.commit()
    conn.close()


def get_active_schedules() -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM schedules WHERE status='active'"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# --- Schedule Coupons ---

def add_schedule_coupon(
    schedule_id: int, coupon_id: str, status: str,
    period_start: str, period_end: str, error_message: str | None = None,
) -> int:
    conn = _get_conn()
    cur = conn.execute(
        """INSERT INTO schedule_coupons
           (schedule_id, coupon_id, status, period_start, period_end, created_at, error_message)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (schedule_id, coupon_id, status, period_start, period_end,
         datetime.now().isoformat(), error_message),
    )
    row_id = cur.lastrowid
    conn.commit()
    conn.close()
    return row_id


def get_schedule_coupons(schedule_id: int, limit: int = 50) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM schedule_coupons WHERE schedule_id=? ORDER BY id DESC LIMIT ?",
        (schedule_id, limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_latest_schedule_coupon(schedule_id: int) -> dict | None:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM schedule_coupons WHERE schedule_id=? ORDER BY id DESC LIMIT 1",
        (schedule_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def import_option_ids_from_csv(rows: list[dict]):
    """Import option IDs from CSV. Each row should have 'option_id' and optionally 'product_name'."""
    now = datetime.now().isoformat()
    conn = _get_conn()
    for row in rows:
        oid = str(row.get("option_id", "")).strip()
        pname = str(row.get("product_name", "")).strip()
        if not oid:
            continue
        existing = conn.execute(
            "SELECT id FROM option_id_history WHERE option_id=?", (oid,)
        ).fetchone()
        if existing:
            if pname:
                conn.execute(
                    "UPDATE option_id_history SET product_name=?, last_used_at=? WHERE option_id=?",
                    (pname, now, oid),
                )
        else:
            conn.execute(
                "INSERT INTO option_id_history (option_id, product_name, first_used_at, last_used_at) VALUES (?, ?, ?, ?)",
                (oid, pname, now, now),
            )
    conn.commit()
    conn.close()
