"""Sync engine: fetch Lidl tickets, parse, and store in DB."""

import json
import logging
import os
from typing import Callable

from config import get_data_dir
from db import get_connection, get_existing_ids, insert_receipt
from lidl_api.client import LidlClient

logger = logging.getLogger(__name__)

RAW_DIR = os.path.join(get_data_dir(), "raw_tickets")


def _save_raw(ticket_id: str, summary: dict, detail: dict) -> None:
    """Save raw API responses for later analysis."""
    try:
        os.makedirs(RAW_DIR, exist_ok=True)
        path = os.path.join(RAW_DIR, f"{ticket_id}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "detail": detail}, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning("Failed to save raw ticket %s: %s", ticket_id, e)


def sync_receipts(
    client: LidlClient,
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    """
    Sync all receipts from Lidl API to local DB.

    Returns number of new receipts added.
    """
    # Get ticket summaries (from web API)
    ticket_summaries = client.get_tickets()
    existing_ids = get_existing_ids()

    # Filter to new tickets only
    new_tickets = [t for t in ticket_summaries if t.get("id") not in existing_ids]
    total = len(new_tickets)

    if total == 0:
        if progress_callback:
            progress_callback(0, 0)
        return 0

    added = 0
    for i, summary in enumerate(new_tickets):
        ticket_id = summary["id"]
        try:
            # Build receipt from summary data
            receipt = {
                "id": ticket_id,
                "store_code": summary.get("store", ""),
                "date": summary.get("date", ""),
                "total": summary.get("totalAmount", 0),
                "currency": "EUR",
            }

            # Get ticket detail and save raw response
            detail = client.get_ticket(ticket_id)
            _save_raw(ticket_id, summary, detail)
            items, saved_amount = client.parse_ticket_html(detail)
            receipt["saved_amount"] = saved_amount

            insert_receipt(receipt, items)
            added += 1
        except Exception as e:
            logger.warning("Failed to sync ticket %s: %s", ticket_id, e)

        if progress_callback:
            progress_callback(i + 1, total)

    return added


def download_all_raw(
    client: LidlClient,
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    """Download and save raw JSON for ALL tickets (including already synced)."""
    ticket_summaries = client.get_tickets()
    total = len(ticket_summaries)
    saved = 0

    for i, summary in enumerate(ticket_summaries):
        ticket_id = summary["id"]
        raw_path = os.path.join(RAW_DIR, f"{ticket_id}.json")
        if os.path.exists(raw_path):
            if progress_callback:
                progress_callback(i + 1, total)
            continue
        try:
            detail = client.get_ticket(ticket_id)
            _save_raw(ticket_id, summary, detail)
            saved += 1
        except Exception as e:
            logger.warning("Failed to download raw ticket %s: %s", ticket_id, e)

        if progress_callback:
            progress_callback(i + 1, total)

    return saved


def reparse_discounts(
    progress_callback: Callable[[int, int], None] | None = None,
) -> int:
    """Re-parse all raw tickets to populate discount columns.

    Matches items by receipt_id + name + unit_price to update discount_amount
    and discount_type. Also sets saved_amount on receipts.

    Returns number of receipts updated.
    """
    if not os.path.isdir(RAW_DIR):
        return 0

    files = [f for f in os.listdir(RAW_DIR) if f.endswith(".json")]
    total = len(files)
    updated = 0

    conn = get_connection()
    try:
        for i, fname in enumerate(files):
            try:
                with open(os.path.join(RAW_DIR, fname), encoding="utf-8") as fh:
                    data = json.load(fh)

                detail = data.get("detail", {})
                items, saved_amount = LidlClient.parse_ticket_html(detail)

                ticket_id = data.get("summary", {}).get("id", fname.replace(".json", ""))

                # Update saved_amount on receipt
                conn.execute(
                    "UPDATE receipts SET saved_amount = ? WHERE id = ?",
                    (saved_amount, ticket_id),
                )

                # Update discount columns on items
                for item in items:
                    if item.get("discount_amount", 0) > 0:
                        conn.execute(
                            """UPDATE items SET discount_amount = ?, discount_type = ?
                               WHERE receipt_id = ? AND name = ? AND unit_price = ?
                               AND (discount_amount IS NULL OR discount_amount = 0)""",
                            (
                                item["discount_amount"],
                                item.get("discount_type"),
                                ticket_id,
                                item["name"],
                                item["unit_price"],
                            ),
                        )

                updated += 1
            except Exception as e:
                logger.warning("Failed to reparse %s: %s", fname, e)

            if progress_callback:
                progress_callback(i + 1, total)

        conn.commit()
    finally:
        conn.close()

    return updated
