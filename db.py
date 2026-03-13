"""SQLite database layer for receipts and items."""

import csv
import sqlite3
from datetime import datetime, timezone
from typing import Any

from config import db_path, get_discount_mode

_SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY,
    store_code TEXT,
    date TEXT NOT NULL,
    total REAL NOT NULL,
    currency TEXT DEFAULT 'EUR',
    items_count INTEGER,
    imported_at TEXT NOT NULL,
    saved_amount REAL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id TEXT NOT NULL REFERENCES receipts(id),
    name TEXT NOT NULL,
    norm_name TEXT NOT NULL DEFAULT '',
    price REAL NOT NULL,
    quantity REAL DEFAULT 1.0,
    is_weight INTEGER DEFAULT 0,
    original_amount REAL,
    unit_price REAL,
    discount_amount REAL DEFAULT 0,
    discount_type TEXT
);

CREATE INDEX IF NOT EXISTS idx_items_receipt ON items(receipt_id);
CREATE INDEX IF NOT EXISTS idx_items_name ON items(name);
CREATE INDEX IF NOT EXISTS idx_receipts_date ON receipts(date);

CREATE TABLE IF NOT EXISTS product_merges (
    source_name TEXT PRIMARY KEY,
    target_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_renames (
    item_id INTEGER PRIMARY KEY REFERENCES items(id),
    custom_name TEXT NOT NULL
);
"""


_merges_cache: dict[str, str] = {}


def _price_col() -> str:
    """Return SQL expression for the effective price based on discount mode."""
    if get_discount_mode():
        return "(i.unit_price - COALESCE(i.discount_amount, 0))"
    return "i.unit_price"


def normalize_item_name(name: str) -> str:
    """Normalize item name: apply user-defined merges only."""
    return _merges_cache.get(name, name)


def reload_merges() -> None:
    """Reload the merges cache from the database."""
    global _merges_cache
    try:
        conn = sqlite3.connect(db_path())
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT source_name, target_name FROM product_merges").fetchall()
        _merges_cache = {r["source_name"]: r["target_name"] for r in rows}
        conn.close()
    except sqlite3.OperationalError:
        _merges_cache = {}


def _refresh_all_norm_names() -> None:
    """Recompute norm_name for all items (after merge/rename changes).

    Respects product_renames: if an item has a custom_name override,
    that value is used instead of normalize_item_name(name).
    """
    with get_connection() as conn:
        renames = {
            r["item_id"]: r["custom_name"]
            for r in conn.execute("SELECT item_id, custom_name FROM product_renames").fetchall()
        }
        rows = conn.execute("SELECT id, name FROM items").fetchall()
        conn.executemany(
            "UPDATE items SET norm_name = ? WHERE id = ?",
            [
                (renames[r["id"]] if r["id"] in renames else normalize_item_name(r["name"]), r["id"])
                for r in rows
            ],
        )


def merge_products(source: str, target: str) -> None:
    """Merge source product name into target."""
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO product_merges (source_name, target_name) VALUES (?, ?)",
            (source, target),
        )
    reload_merges()
    _refresh_all_norm_names()


def get_merge_sources(target: str) -> list[str]:
    """Get all source names merged into a target."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT source_name FROM product_merges WHERE target_name = ?", (target,)
        ).fetchall()
        return [r["source_name"] for r in rows]


def get_all_normalized_names() -> list[str]:
    """Get all distinct normalized product names (after merges)."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT DISTINCT norm_name AS norm
               FROM items
               ORDER BY norm"""
        ).fetchall()
        return [r["norm"] for r in rows]


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(_SCHEMA)
        # Migration: add norm_name column if missing, backfill existing rows
        cols = [r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()]
        if "norm_name" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN norm_name TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_items_norm_name ON items(norm_name)"
            )
        else:
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_items_norm_name ON items(norm_name)"
            )
        # Migration: add discount columns if missing
        if "discount_amount" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN discount_amount REAL DEFAULT 0")
        if "discount_type" not in cols:
            conn.execute("ALTER TABLE items ADD COLUMN discount_type TEXT")

        rcols = [r[1] for r in conn.execute("PRAGMA table_info(receipts)").fetchall()]
        if "saved_amount" not in rcols:
            conn.execute("ALTER TABLE receipts ADD COLUMN saved_amount REAL DEFAULT 0")

        # Backfill empty norm_names or detect stale normalization
        empty = conn.execute("SELECT COUNT(*) FROM items WHERE norm_name = ''").fetchone()[0]
        if empty > 0:
            stale = True
        else:
            # Check if normalization logic changed (sample a non-renamed row)
            sample = conn.execute(
                "SELECT i.id, i.name, i.norm_name FROM items i "
                "LEFT JOIN product_renames pr ON pr.item_id = i.id "
                "WHERE pr.item_id IS NULL LIMIT 1"
            ).fetchone()
            stale = sample and normalize_item_name(sample["name"]) != sample["norm_name"]
        if stale:
            _refresh_all_norm_names()
    reload_merges()


def get_existing_ids() -> set[str]:
    with get_connection() as conn:
        rows = conn.execute("SELECT id FROM receipts").fetchall()
        return {r["id"] for r in rows}


def insert_receipt(receipt: dict, items: list[dict]) -> None:
    """Insert a receipt with its items. Skips if receipt ID already exists."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        try:
            conn.execute(
                """INSERT INTO receipts (id, store_code, date, total, currency, items_count, imported_at, saved_amount)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    receipt["id"],
                    receipt.get("store_code", ""),
                    receipt["date"],
                    receipt["total"],
                    receipt.get("currency", "EUR"),
                    len(items),
                    now,
                    receipt.get("saved_amount", 0),
                ),
            )
            for item in items:
                conn.execute(
                    """INSERT INTO items (receipt_id, name, norm_name, price, quantity, is_weight, original_amount, unit_price, discount_amount, discount_type)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        receipt["id"],
                        item["name"],
                        normalize_item_name(item["name"]),
                        item["price"],
                        item.get("quantity", 1.0),
                        int(item.get("is_weight", False)),
                        item.get("original_amount"),
                        item.get("unit_price"),
                        item.get("discount_amount", 0),
                        item.get("discount_type"),
                    ),
                )
        except sqlite3.IntegrityError:
            pass  # Duplicate receipt, skip


def get_receipts(
    year: int | None = None,
    month: int | None = None,
    date_from: str | None = None,
) -> list[dict]:
    query = "SELECT * FROM receipts"
    params: list[Any] = []
    conditions = []

    if year is not None:
        conditions.append("CAST(strftime('%Y', date) AS INTEGER) = ?")
        params.append(year)
    if month is not None:
        conditions.append("CAST(strftime('%m', date) AS INTEGER) = ?")
        params.append(month)
    if date_from is not None:
        conditions.append("date >= ?")
        params.append(date_from)

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY date DESC"

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_items(receipt_id: str) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM items WHERE receipt_id = ? ORDER BY id", (receipt_id,)
        ).fetchall()
        return [dict(r) for r in rows]


def search_receipts(query: str) -> list[dict]:
    """Find receipts containing items matching the search query."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT DISTINCT r.* FROM receipts r
               JOIN items i ON i.receipt_id = r.id
               WHERE i.name LIKE ?
               ORDER BY r.date DESC""",
            (f"%{query}%",),
        ).fetchall()
        return [dict(r) for r in rows]


def get_monthly_totals() -> list[dict]:
    """Return monthly spending aggregates with discount savings from items."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT strftime('%Y-%m', r.date) AS month,
                      SUM(r.total) AS total,
                      COALESCE(SUM(disc.saved), 0) AS saved,
                      COUNT(DISTINCT r.id) AS receipt_count
               FROM receipts r
               LEFT JOIN (
                   SELECT receipt_id,
                          SUM(discount_amount * quantity) AS saved
                   FROM items
                   WHERE discount_amount > 0
                   GROUP BY receipt_id
               ) disc ON disc.receipt_id = r.id
               GROUP BY month
               ORDER BY month"""
        ).fetchall()
        return [dict(r) for r in rows]


def get_price_history(item_name: str, date_from: str | None = None) -> list[dict]:
    """Return individual purchase prices (date, price) for a normalized item.

    Returns daily-granularity data: [{date: "2024-01-15", price: 1.23}, ...]
    Grouping into week/month is done in the UI layer.
    """
    date_filter = "AND r.date >= ?" if date_from else ""
    params: list[Any] = [item_name]
    if date_from:
        params.append(date_from)

    p = _price_col()
    with get_connection() as conn:
        rows = conn.execute(
            f"""SELECT r.date, {p} AS price
               FROM items i JOIN receipts r ON r.id = i.receipt_id
               WHERE i.norm_name = ? AND {p} > 0
               {date_filter}
               ORDER BY r.date""",
            params,
        ).fetchall()
        return [dict(r) for r in rows]


def get_last_receipt_date() -> str | None:
    """Return the date of the most recent receipt, or None."""
    with get_connection() as conn:
        row = conn.execute("SELECT MAX(date) AS d FROM receipts").fetchone()
        return row["d"] if row and row["d"] else None


def get_receipt_count() -> int:
    """Return total number of receipts."""
    with get_connection() as conn:
        row = conn.execute("SELECT COUNT(*) AS c FROM receipts").fetchone()
        return row["c"] if row else 0


_SORT_COLUMNS = {
    "name": "ps.name",
    "purchase_count": "ps.purchase_count",
    "first_price": "e.price",
    "last_price": "l.price",
    "change_pct": "change_pct",
    "total_spent": "ps.total_spent",
    "last_date": "ps.last_date",
}


def get_products_table(
    sort_col: str = "purchase_count",
    sort_asc: bool = False,
    limit: int = 50,
    offset: int = 0,
    date_from: str | None = None,
    search: str | None = None,
) -> tuple[list[dict], int]:
    """Return product table rows with first/last price, change %, purchase count.

    Args:
        sort_col: Column to sort by (name, purchase_count, first_price, etc.).
        sort_asc: True for ascending, False for descending.
        date_from: Optional ISO date cutoff (e.g. "2024-03"). Only data from
                   this month onward is considered.
        search: Optional text filter on normalized product name.

    Returns (rows, total_count).
    """
    col = _SORT_COLUMNS.get(sort_col, "ps.purchase_count")
    direction = "ASC" if sort_asc else "DESC"
    order = f"{col} {direction}, ps.name ASC"
    date_filter = "AND r.date >= ?" if date_from else ""
    name_filter = "WHERE ps.name LIKE ?" if search else ""
    params: list[Any] = [date_from] if date_from else []

    p = _price_col()
    with get_connection() as conn:
        rows = conn.execute(
            f"""WITH norm AS (
                  SELECT i.norm_name,
                         {p} AS eff_price,
                         r.date,
                         strftime('%Y-%m', r.date) AS month
                  FROM items i
                  JOIN receipts r ON r.id = i.receipt_id
                  WHERE {p} IS NOT NULL AND {p} > 0
                  {date_filter}
                ),
                product_stats AS (
                  SELECT norm_name AS name,
                         COUNT(*) AS purchase_count,
                         MAX(date) AS last_date,
                         SUM(eff_price) AS total_spent
                  FROM norm
                  GROUP BY norm_name
                ),
                monthly AS (
                  SELECT norm_name AS name, month,
                         AVG(eff_price) AS avg_price
                  FROM norm
                  GROUP BY norm_name, month
                ),
                ranked AS (
                  SELECT name, month, avg_price,
                         ROW_NUMBER() OVER (PARTITION BY name ORDER BY month ASC) AS rn_asc,
                         ROW_NUMBER() OVER (PARTITION BY name ORDER BY month DESC) AS rn_desc,
                         COUNT(*) OVER (PARTITION BY name) AS month_cnt
                  FROM monthly
                ),
                early AS (
                  SELECT name, ROUND(AVG(avg_price), 2) AS price
                  FROM ranked WHERE rn_asc <= 3
                  GROUP BY name
                ),
                late AS (
                  SELECT name, ROUND(AVG(avg_price), 2) AS price
                  FROM ranked WHERE rn_desc <= 3
                  GROUP BY name
                )
                SELECT
                  ps.name,
                  e.price AS first_price,
                  l.price AS last_price,
                  CASE WHEN e.price > 0 AND r_info.month_cnt >= 2
                       THEN ROUND((l.price - e.price) / e.price * 100, 1)
                       ELSE 0.0
                  END AS change_pct,
                  ps.purchase_count,
                  ROUND(ps.total_spent, 2) AS total_spent,
                  ps.last_date
                FROM product_stats ps
                JOIN early e ON e.name = ps.name
                JOIN late l ON l.name = ps.name
                JOIN (SELECT DISTINCT name, month_cnt FROM ranked) r_info
                  ON r_info.name = ps.name
                {name_filter}
                ORDER BY {order}
                LIMIT ? OFFSET ?""",
            (*params, *(f"%{search}%" for _ in [1] if search), limit, offset),
        ).fetchall()

        search_filter = "AND i.norm_name LIKE ?" if search else ""
        total_row = conn.execute(
            f"""SELECT COUNT(DISTINCT i.norm_name) AS cnt
               FROM items i JOIN receipts r ON r.id = i.receipt_id
               WHERE {p} IS NOT NULL AND {p} > 0
               {date_filter} {search_filter}""",
            (*params, *(f"%{search}%" for _ in [1] if search)),
        ).fetchone()
        total = total_row["cnt"] if total_row else 0

        return [dict(r) for r in rows], total


def get_all_product_counts() -> dict[str, int]:
    """Return purchase counts for all normalized product names in a single query."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT norm_name, COUNT(*) AS cnt
               FROM items
               GROUP BY norm_name
               ORDER BY norm_name"""
        ).fetchall()
        return {r["norm_name"]: r["cnt"] for r in rows}


def get_product_purchases(norm_name: str) -> list[dict]:
    """Return all individual purchases for a normalized product name."""
    p = _price_col()
    with get_connection() as conn:
        rows = conn.execute(
            f"""SELECT i.id AS item_id, i.name, r.date, i.quantity,
                      {p} AS unit_price, i.price,
                      i.discount_amount, i.discount_type
               FROM items i
               JOIN receipts r ON r.id = i.receipt_id
               WHERE i.norm_name = ? AND {p} > 0
               ORDER BY r.date DESC""",
            (norm_name,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_product_stats(norm_name: str) -> dict:
    """Return aggregate stats for a product."""
    p = _price_col()
    with get_connection() as conn:
        row = conn.execute(
            f"""SELECT COUNT(*) AS purchase_count,
                      ROUND(AVG({p}), 2) AS avg_price,
                      ROUND(MIN({p}), 2) AS min_price,
                      ROUND(MAX({p}), 2) AS max_price,
                      ROUND(SUM({p}), 2) AS total_spent,
                      MIN(r.date) AS first_date,
                      MAX(r.date) AS last_date
               FROM items i
               JOIN receipts r ON r.id = i.receipt_id
               WHERE i.norm_name = ? AND {p} > 0""",
            (norm_name,),
        ).fetchone()
        return dict(row) if row else {}


def split_product(item_ids: list[int], new_norm_name: str) -> None:
    """Split selected items into a new product by setting custom norm_name."""
    with get_connection() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO product_renames (item_id, custom_name) VALUES (?, ?)",
            [(iid, new_norm_name) for iid in item_ids],
        )
        placeholders = ",".join("?" for _ in item_ids)
        conn.execute(
            f"UPDATE items SET norm_name = ? WHERE id IN ({placeholders})",
            [new_norm_name, *item_ids],
        )


def unsplit_product(item_ids: list[int]) -> None:
    """Remove custom renames and recompute norm_name from original name."""
    with get_connection() as conn:
        placeholders = ",".join("?" for _ in item_ids)
        conn.execute(
            f"DELETE FROM product_renames WHERE item_id IN ({placeholders})",
            item_ids,
        )
        rows = conn.execute(
            f"SELECT id, name FROM items WHERE id IN ({placeholders})",
            item_ids,
        ).fetchall()
        conn.executemany(
            "UPDATE items SET norm_name = ? WHERE id = ?",
            [(normalize_item_name(r["name"]), r["id"]) for r in rows],
        )


def get_savings_stats() -> dict:
    """Return total savings statistics from discounts."""
    with get_connection() as conn:
        row = conn.execute(
            """SELECT COALESCE(SUM(discount_amount), 0) AS total_saved,
                      COUNT(CASE WHEN discount_amount > 0 THEN 1 END) AS discounted_items,
                      COUNT(DISTINCT CASE WHEN r.saved_amount > 0 THEN r.id END) AS receipts_with_discount
               FROM items i
               JOIN receipts r ON r.id = i.receipt_id"""
        ).fetchone()
        return dict(row) if row else {"total_saved": 0, "discounted_items": 0, "receipts_with_discount": 0}


def get_inflation_data() -> list[dict]:
    """Return top inflation items (used for default chart selection)."""
    rows, _ = get_products_table(sort_col="change_pct", sort_asc=False, limit=30, offset=0)
    # Filter to items with meaningful inflation (at least some change)
    return [r for r in rows if r["change_pct"] != 0.0]


def get_available_years() -> list[int]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT CAST(strftime('%Y', date) AS INTEGER) AS year FROM receipts ORDER BY year DESC"
        ).fetchall()
        return [r["year"] for r in rows]


def get_available_months(year: int) -> list[int]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT DISTINCT CAST(strftime('%m', date) AS INTEGER) AS month FROM receipts WHERE CAST(strftime('%Y', date) AS INTEGER) = ? ORDER BY month",
            (year,),
        ).fetchall()
        return [r["month"] for r in rows]


def export_csv(filepath: str) -> int:
    """Export all receipts+items to CSV. Returns row count."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT r.date, r.store_code, r.total AS receipt_total, r.currency,
                      i.name, i.price, i.quantity, i.is_weight, i.unit_price
               FROM receipts r
               JOIN items i ON i.receipt_id = r.id
               ORDER BY r.date DESC, i.id"""
        ).fetchall()

    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["Date", "Store", "Receipt Total", "Currency", "Item", "Price", "Quantity", "By Weight", "Unit Price"]
        )
        for r in rows:
            writer.writerow(
                [r["date"], r["store_code"], r["receipt_total"], r["currency"],
                 r["name"], r["price"], r["quantity"], bool(r["is_weight"]), r["unit_price"]]
            )

    return len(rows)
