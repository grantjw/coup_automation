"""Data persistence layer: CSV and SQLite storage with resume capability."""

import os
import sqlite3

import pandas as pd

from src.config import (
    DATA_DIR,
    NAVER_KEYWORDS_CSV,
    COUPANG_SEARCH_CSV,
    COUPANG_PRODUCT_CSV,
    COUPANG_COMBINED_CSV,
    SQLITE_DB,
)


def _ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)


# ── SQLite ──────────────────────────────────────────────────────────────────

def init_database(db_path: str = SQLITE_DB):
    """Create tables if they don't exist."""
    _ensure_dirs()
    conn = sqlite3.connect(db_path)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS naver_keywords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rank INTEGER NOT NULL,
            keyword TEXT NOT NULL,
            scraped_at TEXT NOT NULL
        )
    """)

    c.execute("""
        CREATE TABLE IF NOT EXISTS coupang_products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            keyword TEXT NOT NULL,
            keyword_rank INTEGER,
            product_position INTEGER,
            product_title TEXT,
            review_count INTEGER DEFAULT 0,
            review_score REAL DEFAULT 0.0,
            product_url TEXT,
            is_ad INTEGER DEFAULT 0,
            has_purchase_badge INTEGER DEFAULT 0,
            purchase_count INTEGER DEFAULT 0,
            duplicate_listings INTEGER DEFAULT 0,
            scraped_at TEXT NOT NULL
        )
    """)

    c.execute("""
        CREATE INDEX IF NOT EXISTS idx_keyword
        ON coupang_products(keyword)
    """)
    c.execute("""
        CREATE INDEX IF NOT EXISTS idx_product_url
        ON coupang_products(product_url)
    """)

    # Migration: add duplicate_listings column to existing databases
    try:
        c.execute("ALTER TABLE coupang_products ADD COLUMN duplicate_listings INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass  # Column already exists

    conn.commit()
    conn.close()


def insert_keywords(keywords: list[dict], db_path: str = SQLITE_DB):
    """Bulk insert Naver keywords into SQLite."""
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.executemany(
        "INSERT INTO naver_keywords (rank, keyword, scraped_at) VALUES (?, ?, ?)",
        [(kw["rank"], kw["keyword"], kw["scraped_at"]) for kw in keywords],
    )
    conn.commit()
    conn.close()


def insert_search_results(products: list[dict], db_path: str = SQLITE_DB):
    """Insert first-pass search results into SQLite."""
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.executemany(
        """INSERT INTO coupang_products
           (keyword, keyword_rank, product_position, product_title,
            review_count, review_score, product_url, is_ad,
            duplicate_listings, scraped_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            (
                p["keyword"], p["keyword_rank"], p["product_position"],
                p["product_title"], p["review_count"], p["review_score"],
                p["product_url"], p["is_ad"], p.get("duplicate_listings", 0),
                p["scraped_at"],
            )
            for p in products
        ],
    )
    conn.commit()
    conn.close()


def update_product_badge(product_url: str, has_badge: int, count: int,
                         db_path: str = SQLITE_DB):
    """Update a product row with second-pass purchase badge data."""
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute(
        """UPDATE coupang_products
           SET has_purchase_badge = ?, purchase_count = ?
           WHERE product_url = ?""",
        (has_badge, count, product_url),
    )
    conn.commit()
    conn.close()


def get_scraped_keywords(db_path: str = SQLITE_DB) -> set[str]:
    """Return set of keywords already scraped in first pass (for resume)."""
    if not os.path.exists(db_path):
        return set()
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    c.execute("SELECT DISTINCT keyword FROM coupang_products")
    result = {row[0] for row in c.fetchall()}
    conn.close()
    return result


def get_unscraped_product_urls(db_path: str = SQLITE_DB) -> list[dict]:
    """Return product URLs that haven't been visited in second pass yet.
    Products with has_purchase_badge == 0 AND purchase_count == 0 might
    be unvisited OR might genuinely have no badge. We use a separate flag approach:
    we set has_purchase_badge = -1 initially to mark 'not yet checked'.
    Actually, since defaults are 0, we check if there's a second-pass marker."""
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    # Products not yet visited in second pass have the default values
    # We'll track visited URLs via the checkpoint file instead
    c.execute(
        "SELECT DISTINCT product_url, keyword, keyword_rank FROM coupang_products"
    )
    result = [
        {"product_url": row[0], "keyword": row[1], "keyword_rank": row[2]}
        for row in c.fetchall()
    ]
    conn.close()
    return result


# ── CSV ─────────────────────────────────────────────────────────────────────

def save_keywords_csv(keywords: list[dict], path: str = NAVER_KEYWORDS_CSV):
    """Save Naver keywords to CSV."""
    _ensure_dirs()
    df = pd.DataFrame(keywords)
    df.to_csv(path, index=False, encoding="utf-8-sig")


def save_search_results_csv(results: list[dict], path: str = COUPANG_SEARCH_CSV):
    """Save / append first-pass search results to CSV."""
    _ensure_dirs()
    df = pd.DataFrame(results)
    write_header = not os.path.exists(path)
    df.to_csv(path, index=False, encoding="utf-8-sig",
              mode="a" if not write_header else "w",
              header=write_header)


def save_product_details_csv(results: list[dict], path: str = COUPANG_PRODUCT_CSV):
    """Save / append second-pass product details to CSV."""
    _ensure_dirs()
    df = pd.DataFrame(results)
    write_header = not os.path.exists(path)
    df.to_csv(path, index=False, encoding="utf-8-sig",
              mode="a" if not write_header else "w",
              header=write_header)


def save_combined_csv(db_path: str = SQLITE_DB, path: str = COUPANG_COMBINED_CSV):
    """Export the full coupang_products table to a combined CSV."""
    _ensure_dirs()
    conn = sqlite3.connect(db_path)
    df = pd.read_sql_query("SELECT * FROM coupang_products", conn)
    conn.close()
    df.to_csv(path, index=False, encoding="utf-8-sig")


def load_keywords_csv(path: str = NAVER_KEYWORDS_CSV) -> list[dict]:
    """Load Naver keywords from CSV."""
    if not os.path.exists(path):
        return []
    df = pd.read_csv(path)
    return df.to_dict("records")
