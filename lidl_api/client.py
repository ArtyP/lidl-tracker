"""
Lidl Plus API client.

Uses the www.lidl.de web API (MRE = My Receipt Experience) which is accessible
with standard HTTP requests, unlike tickets.lidlplus.com which blocks non-browser clients.
"""

import base64
import logging
import re
from html import unescape
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

AUTH_BASE = "https://accounts.lidl.com"
TOKEN_URL = f"{AUTH_BASE}/connect/token"
API_BASE = "https://www.lidl.de/mre/api/v1"
CLIENT_ID = "LidlPlusNativeClient"
CLIENT_SECRET = "secret"
BASIC_AUTH = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()


class ApiError(Exception):
    pass


class TokenExpiredError(ApiError):
    pass


class LidlClient:
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )

    def __init__(self, refresh_token: str):
        self._refresh_token = refresh_token
        self._access_token: str | None = None
        self._session = requests.Session()
        self._session.headers["User-Agent"] = self.USER_AGENT
        # Auto-retry on transient errors
        retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
        self._session.mount("https://", HTTPAdapter(max_retries=retry))

    @property
    def refresh_token(self) -> str:
        return self._refresh_token

    def close(self):
        """Close the HTTP session."""
        self._session.close()

    def _ensure_token(self) -> None:
        if self._access_token:
            return
        self._do_refresh()

    def _do_refresh(self) -> None:
        """Exchange refresh_token for a new access_token."""
        resp = self._session.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": self._refresh_token,
            },
            headers={
                "Authorization": f"Basic {BASIC_AUTH}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            timeout=30,
        )
        if resp.status_code == 400:
            body = resp.json()
            if body.get("error") == "invalid_grant":
                raise TokenExpiredError("Refresh token expired. Please log in again.")
            raise ApiError(f"Token refresh failed: {body}")
        resp.raise_for_status()

        data = resp.json()
        self._access_token = data["access_token"]
        if "refresh_token" in data:
            self._refresh_token = data["refresh_token"]

    def _api_get(self, path: str, params: dict | None = None) -> Any:
        """Make an authenticated GET request to the Lidl web API."""
        self._ensure_token()

        url = f"{API_BASE}{path}"
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Accept": "application/json",
        }

        resp = self._session.get(url, params=params, headers=headers, timeout=30)

        if resp.status_code == 401:
            # Token expired, refresh and retry once
            self._access_token = None
            self._do_refresh()
            headers["Authorization"] = f"Bearer {self._access_token}"
            resp = self._session.get(url, params=params, headers=headers, timeout=30)

        if resp.status_code >= 400:
            raise ApiError(f"API error {resp.status_code}: {resp.text[:200]}")

        return resp.json()

    def get_tickets(self) -> list[dict]:
        """Fetch all ticket summaries (paginated)."""
        all_tickets = []
        page = 1

        while True:
            data = self._api_get("/tickets", params={"country": "DE", "page": str(page)})

            items = data.get("items", [])
            if not items:
                break

            all_tickets.extend(items)

            total_count = data.get("totalCount", 0)
            if len(all_tickets) >= total_count:
                break

            page += 1

        return all_tickets

    def get_ticket(self, ticket_id: str) -> dict:
        """Fetch full ticket detail."""
        data = self._api_get(
            f"/tickets/{ticket_id}",
            params={"country": "DE", "languageCode": "de-DE"},
        )
        return data

    @staticmethod
    def parse_ticket_html(ticket_data: dict) -> tuple[list[dict], float]:
        """Parse item data and discounts from the HTML receipt.

        Returns (items, saved_amount) where saved_amount is the total
        "gespart" value from the receipt footer.

        The HTML contains <span> elements with data attributes:
        - data-art-description: item name
        - data-art-id: article ID
        - data-unit-price: unit price before discount (comma decimal)
        - data-art-quantity: quantity (comma decimal, only for weight items)

        Discount lines follow the article they apply to and have class="discount".
        """
        html = ticket_data.get("ticket", {}).get("htmlPrintedReceipt", "")
        if not html:
            return [], 0.0

        items = []
        seen_ids = set()

        def _attr(span: str, name: str) -> str | None:
            m = re.search(rf'{name}="([^"]*)"', span)
            return m.group(1) if m else None

        # Find all article spans with data-art-id
        for match in re.finditer(r'<span[^>]*data-art-id="[^"]*"[^>]*>', html):
            span = match.group(0)
            art_id = _attr(span, "data-art-id")
            if not art_id or art_id in seen_ids:
                continue
            seen_ids.add(art_id)

            name = _attr(span, "data-art-description")
            price_str = _attr(span, "data-unit-price")
            qty_str = _attr(span, "data-art-quantity")

            if not name or not price_str:
                continue

            name = unescape(name)
            try:
                unit_price = float(price_str.replace(",", "."))
                quantity = float(qty_str.replace(",", ".")) if qty_str else 1.0
            except ValueError:
                continue

            is_weight = qty_str is not None and quantity != int(quantity)

            items.append({
                "name": name,
                "price": round(unit_price * quantity, 2),
                "quantity": quantity,
                "is_weight": is_weight,
                "original_amount": round(unit_price * quantity, 2),
                "unit_price": unit_price,
                "discount_amount": 0.0,
                "discount_type": None,
            })

        # --- Pass 2: extract discounts by purchase_list_line_N ordering ---
        # Build a map of line_num → {type, texts, art_id}
        line_info: dict[int, dict] = {}
        for m in re.finditer(
            r'<span[^>]*id="purchase_list_line_(\d+)"[^>]*class="([^"]*)"[^>]*>',
            html,
        ):
            n = int(m.group(1))
            cls = m.group(2)
            if n not in line_info:
                line_info[n] = {"is_article": False, "is_discount": False}
            if "article" in cls:
                line_info[n]["is_article"] = True
            if "discount" in cls:
                line_info[n]["is_discount"] = True

        # Map line_num → art_id for article lines
        for m in re.finditer(
            r'<span[^>]*id="purchase_list_line_(\d+)"[^>]*data-art-id="([^"]+)"[^>]*>',
            html,
        ):
            n = int(m.group(1))
            if n in line_info:
                line_info[n]["art_id"] = m.group(2)

        # Extract text content per line
        for n in line_info:
            pattern = rf'id="purchase_list_line_{n}"[^>]*>([^<]+)'
            line_info[n]["texts"] = [t.strip() for t in re.findall(pattern, html) if t.strip()]

        # Build art_id → item index (items list uses same order as seen_ids)
        item_idx_by_art_id: dict[str, int] = {}
        seen_order: list[str] = []
        for m in re.finditer(r'<span[^>]*data-art-id="([^"]+)"[^>]*>', html):
            aid = m.group(1)
            if aid not in item_idx_by_art_id:
                item_idx_by_art_id[aid] = len(seen_order)
                seen_order.append(aid)

        # Walk sorted line numbers: discount lines apply to most recent article
        current_item_idx: int | None = None
        for n in sorted(line_info.keys()):
            info = line_info[n]

            if info["is_article"] and "art_id" in info:
                idx = item_idx_by_art_id.get(info["art_id"])
                if idx is not None and idx < len(items):
                    current_item_idx = idx

            elif info["is_discount"] and current_item_idx is not None:
                amount = 0.0
                label = None
                for t in info.get("texts", []):
                    m = re.match(r'^-(\d+[,.]?\d*)$', t)
                    if m:
                        amount += float(m.group(1).replace(",", "."))
                    elif t not in ("EUR",) and not t.startswith("-"):
                        label = t

                if amount > 0:
                    qty = items[current_item_idx]["quantity"] or 1.0
                    new_disc = round(
                        items[current_item_idx]["discount_amount"] + amount / qty, 2
                    )
                    # Cap at unit_price so effective price never goes negative
                    items[current_item_idx]["discount_amount"] = min(
                        new_disc, items[current_item_idx]["unit_price"]
                    )
                    if label and not items[current_item_idx]["discount_type"]:
                        items[current_item_idx]["discount_type"] = label

        # Extract "X EUR gespart" from receipt footer
        saved_amount = 0.0
        m = re.search(r'([\d,]+)\s*EUR\s*gespart', html)
        if m:
            try:
                saved_amount = float(m.group(1).replace(",", "."))
            except ValueError:
                pass

        return items, saved_amount
