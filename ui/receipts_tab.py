"""Receipts list tab with spending chart, expandable items, and filtering."""

from collections import defaultdict
from datetime import datetime, timedelta

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from charts import create_monthly_chart
from config import get_discount_mode
from db import (
    get_items,
    get_monthly_totals,
    get_receipts,
    search_receipts,
)
from i18n import I18n
from utils import format_date

PAGE_SIZE = 50

_RANGE_KEYS = ["all", "5y", "2y", "1y"]
_GROUP_KEYS = ["month", "quarter", "year"]


class ReceiptCard(ctk.CTkFrame):
    """Single receipt row that expands to show items on click."""

    def __init__(self, parent, receipt: dict, lang: str):
        super().__init__(parent, cursor="hand2")
        self._receipt = receipt
        self._expanded = False
        self._lang = lang

        self.grid_columnconfigure(1, weight=1)

        date_str = format_date(receipt["date"], lang)
        total_str = f'{receipt["total"]:.2f} {receipt.get("currency", "EUR")}'

        self.date_label = ctk.CTkLabel(self, text=date_str, font=("", 13, "bold"), anchor="w")
        self.date_label.grid(row=0, column=0, padx=(10, 5), pady=5, sticky="w")

        store_text = receipt.get("store_code", "")
        if store_text:
            self.store_label = ctk.CTkLabel(self, text=store_text, font=("", 12), text_color="gray", anchor="w")
            self.store_label.grid(row=0, column=1, padx=5, pady=5, sticky="w")
            self.store_label.bind("<Button-1>", lambda e: self._toggle())

        items_count = receipt.get("items_count", 0)
        i18n = I18n()
        count_text = f"{items_count} {i18n.t('receipts.items')}"
        self.count_label = ctk.CTkLabel(self, text=count_text, font=("", 11), text_color="gray")
        self.count_label.grid(row=0, column=2, padx=5, pady=5)

        self.total_label = ctk.CTkLabel(self, text=total_str, font=("", 13, "bold"), anchor="e")
        self.total_label.grid(row=0, column=3, padx=(5, 10), pady=5, sticky="e")

        # Gespart badge (when discount mode is on)
        saved = receipt.get("saved_amount", 0) or 0
        if get_discount_mode() and saved > 0:
            i18n = I18n()
            saved_text = i18n.t("discounts.saved").replace("{amount}", f"{saved:.2f}€")
            self.saved_label = ctk.CTkLabel(
                self, text=saved_text, font=("", 11, "bold"),
                text_color="#2ea043", anchor="e",
            )
            self.saved_label.grid(row=0, column=4, padx=(0, 10), pady=5, sticky="e")
            self.saved_label.bind("<Button-1>", lambda e: self._toggle())

        self.items_frame = ctk.CTkFrame(self, fg_color=("gray90", "gray17"))
        self.items_frame.grid(row=1, column=0, columnspan=5, sticky="ew", padx=10, pady=(0, 5))
        self.items_frame.grid_remove()
        self.items_frame.grid_columnconfigure(0, weight=1)

        # Bind clicks
        for widget in [self, self.date_label, self.total_label, self.count_label]:
            widget.bind("<Button-1>", lambda e: self._toggle())

    def _toggle(self):
        if self._expanded:
            self.items_frame.grid_remove()
            self._expanded = False
        else:
            self._load_items()
            self.items_frame.grid()
            self._expanded = True

    def _load_items(self):
        for w in self.items_frame.winfo_children():
            w.destroy()

        discount_mode = get_discount_mode()
        items = get_items(self._receipt["id"])
        for i, item in enumerate(items):
            name = item["name"]
            qty = item["quantity"]
            price = item["price"]
            discount = item.get("discount_amount", 0) or 0

            qty_str = f"{qty:.1f}x " if qty != 1.0 else ""
            text = f"  {qty_str}{name}"
            price_str = f"{price:.2f} EUR"

            row = ctk.CTkFrame(self.items_frame, fg_color="transparent")
            row.grid(row=i, column=0, sticky="ew", padx=5, pady=1)
            row.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(row, text=text, font=("", 12), anchor="w").grid(
                row=0, column=0, sticky="w"
            )

            if discount_mode and discount > 0:
                disc_str = f"-{discount:.2f}"
                ctk.CTkLabel(
                    row, text=disc_str, font=("", 11),
                    text_color="#2ea043", anchor="e",
                ).grid(row=0, column=1, sticky="e", padx=(5, 0))

            ctk.CTkLabel(row, text=price_str, font=("", 12), anchor="e").grid(
                row=0, column=2, sticky="e", padx=(10, 5)
            )


class ReceiptsTab(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.i18n = I18n()
        self._all_receipts = []
        self._displayed = 0
        self._monthly_data: list[dict] = []
        self._range_key: str = "all"
        self._group_key: str = "month"
        self._spend_fig: Figure | None = None
        self._spend_canvas: FigureCanvasTkAgg | None = None
        self._search_after_id: str | None = None

        self.grid_columnconfigure(0, weight=1)
        # row 0: range/group selectors (right-aligned)
        # row 1: chart
        # row 2: search (left) + totals (right)
        # row 3: receipt list (expands)
        self.grid_rowconfigure(3, weight=1)

        # ── Chart filter bar (range + group on the right) ──
        filter_bar = ctk.CTkFrame(self, fg_color="transparent")
        filter_bar.grid(row=0, column=0, sticky="ew", padx=5, pady=(5, 0))
        filter_bar.grid_columnconfigure(0, weight=1)

        # Group selector (chart only) — packed first so it appears rightmost
        group_values = [self.i18n.t(f"spending.group_{k}") for k in _GROUP_KEYS]
        self._group_menu = ctk.CTkOptionMenu(
            filter_bar, values=group_values, width=120,
            command=self._on_group_change,
        )
        self._group_menu.set(self.i18n.t(f"spending.group_{self._group_key}"))
        self._group_menu.pack(side="right")

        # Range selector (filters both chart and receipt list)
        range_values = [self.i18n.t(f"spending.range_{k}") for k in _RANGE_KEYS]
        self._range_menu = ctk.CTkOptionMenu(
            filter_bar, values=range_values, width=120,
            command=self._on_range_change,
        )
        self._range_menu.set(self.i18n.t(f"spending.range_{self._range_key}"))
        self._range_menu.pack(side="right", padx=(0, 5))

        # ── Chart canvas ──
        self._chart_frame = ctk.CTkFrame(self, fg_color="transparent", height=400)
        self._chart_frame.grid(row=1, column=0, sticky="ew", padx=5, pady=(5, 0))
        self._chart_frame.grid_propagate(False)
        self._chart_frame.grid_columnconfigure(0, weight=1)
        self._chart_frame.grid_rowconfigure(0, weight=1)

        # ── Search + summary bar ──
        mid_bar = ctk.CTkFrame(self, fg_color="transparent")
        mid_bar.grid(row=2, column=0, sticky="ew", padx=5, pady=(3, 3))
        mid_bar.grid_columnconfigure(0, weight=1)

        self._search_var = ctk.StringVar()
        self._search_var.trace_add("write", self._on_search_typing)
        self.search_entry = ctk.CTkEntry(
            mid_bar,
            placeholder_text=self.i18n.t("receipts.search_placeholder"),
            textvariable=self._search_var,
            width=200,
        )
        self.search_entry.pack(side="left")

        self._saved_label = ctk.CTkLabel(
            mid_bar, text="", font=("", 12, "bold"), text_color="#2ea043",
        )
        self._saved_label.pack(side="right")

        self._spent_label = ctk.CTkLabel(
            mid_bar, text="", font=("", 12, "bold"),
        )
        self._spent_label.pack(side="right", padx=(0, 20))

        # ── Scrollable receipt list ──
        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.grid(row=3, column=0, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        self.i18n.on_language_change(self._update_texts)
        self.refresh()

    # ── Range/date helpers ──

    def _get_date_cutoff(self) -> str | None:
        """Return ISO date string for the selected range, or None for 'all'."""
        if self._range_key == "all":
            return None
        years = {"5y": 5, "2y": 2, "1y": 1}[self._range_key]
        return (datetime.now() - timedelta(days=years * 365)).isoformat()

    # ── Chart logic ──

    def _filter_and_group(self, data: list[dict]) -> list[dict]:
        """Filter by range and aggregate by group."""
        if self._range_key != "all":
            years = {"5y": 5, "2y": 2, "1y": 1}[self._range_key]
            cutoff = (datetime.now() - timedelta(days=years * 365)).strftime("%Y-%m")
            data = [d for d in data if d["month"] >= cutoff]

        if self._group_key == "month":
            return data

        grouped: dict[str, dict] = defaultdict(lambda: {"total": 0.0, "saved": 0.0})
        for d in data:
            m = d["month"]
            if self._group_key == "quarter":
                month_num = int(m[5:7])
                q = (month_num - 1) // 3 + 1
                key = f"{m[:4]}-Q{q}"
            else:  # year
                key = m[:4]
            grouped[key]["total"] += d["total"]
            grouped[key]["saved"] += d.get("saved", 0) or 0

        return [{"month": k, "total": v["total"], "saved": v["saved"]}
                for k, v in sorted(grouped.items())]

    def _on_range_change(self, _value: str):
        for key in _RANGE_KEYS:
            if self.i18n.t(f"spending.range_{key}") == _value:
                self._range_key = key
                break
        self.refresh()

    def _on_group_change(self, _value: str):
        for key in _GROUP_KEYS:
            if self.i18n.t(f"spending.group_{key}") == _value:
                self._group_key = key
                break
        self._update_spend_chart()

    def _update_spend_chart(self):
        if not self._spend_fig or not self._spend_canvas:
            return
        chart_data = self._filter_and_group(self._monthly_data)
        create_monthly_chart(chart_data, self._spend_fig, show_discounts=get_discount_mode())
        self._spend_canvas.draw()

    def _build_chart(self):
        """Build or rebuild the spending chart."""
        for w in self._chart_frame.winfo_children():
            w.destroy()

        self._monthly_data = get_monthly_totals()
        chart_data = self._filter_and_group(self._monthly_data)

        if not chart_data:
            ctk.CTkLabel(
                self._chart_frame, text=self.i18n.t("spending.no_data"),
                font=("", 13), text_color="gray",
            ).grid(row=0, column=0, padx=10, pady=20)
            self._spend_fig = None
            self._spend_canvas = None
            return

        self._spend_fig = Figure(figsize=(8, 4), dpi=100)
        create_monthly_chart(chart_data, self._spend_fig, show_discounts=get_discount_mode())
        self._spend_canvas = FigureCanvasTkAgg(self._spend_fig, master=self._chart_frame)
        self._spend_canvas.draw()
        self._spend_canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")

    # ── Receipts logic ──

    def _on_search_typing(self, *_args):
        """Debounced search: wait 300ms after last keystroke."""
        if self._search_after_id:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(300, self._apply_search)

    def _apply_search(self):
        self._search_after_id = None
        self._refresh_list()

    def _update_texts(self):
        self.search_entry.configure(placeholder_text=self.i18n.t("receipts.search_placeholder"))
        # Update range combo
        range_values = [self.i18n.t(f"spending.range_{k}") for k in _RANGE_KEYS]
        self._range_menu.configure(values=range_values)
        self._range_menu.set(self.i18n.t(f"spending.range_{self._range_key}"))
        # Update group combo
        group_values = [self.i18n.t(f"spending.group_{k}") for k in _GROUP_KEYS]
        self._group_menu.configure(values=group_values)
        self._group_menu.set(self.i18n.t(f"spending.group_{self._group_key}"))
        # Refresh chart & list to update summary labels
        self.refresh()

    def _refresh_list(self):
        """Refresh only the receipt list (not the chart)."""
        for w in self.scroll.winfo_children():
            w.destroy()

        search = self._search_var.get().strip()

        if search:
            self._all_receipts = search_receipts(search)
        else:
            self._all_receipts = get_receipts(date_from=self._get_date_cutoff())

        if not self._all_receipts:
            ctk.CTkLabel(
                self.scroll, text=self.i18n.t("receipts.empty"),
                font=("", 14), text_color="gray"
            ).grid(row=0, column=0, pady=50)
            return

        self._displayed = 0
        self._show_more()

    def refresh(self, *_):
        # Clear list
        for w in self.scroll.winfo_children():
            w.destroy()

        search = self._search_var.get().strip()

        # Build chart
        self._build_chart()

        # Fetch receipts (filtered by same range as chart)
        if search:
            self._all_receipts = search_receipts(search)
        else:
            self._all_receipts = get_receipts(date_from=self._get_date_cutoff())

        # Summary: total spent (+ total saved when discount mode on)
        # Compute from filtered monthly data (same range as chart)
        filtered = self._filter_and_group(self._monthly_data)
        total_spent = sum(d["total"] for d in filtered)
        total_saved = sum(d.get("saved", 0) or 0 for d in filtered)

        t = self.i18n.t
        self._spent_label.configure(
            text=t("spending.total_spent").replace("{amount}", f"{total_spent:.2f}€")
        )

        if get_discount_mode() and total_saved > 0:
            self._saved_label.configure(
                text=t("discounts.total_saved").replace("{amount}", f"{total_saved:.2f}€")
            )
            self._saved_label.pack(side="right")
        else:
            self._saved_label.pack_forget()

        if not self._all_receipts:
            ctk.CTkLabel(
                self.scroll, text=self.i18n.t("receipts.empty"),
                font=("", 14), text_color="gray"
            ).grid(row=0, column=0, pady=50)
            return

        # Show first page
        self._displayed = 0
        self._show_more()

    def _show_more(self):
        start = self._displayed
        end = min(start + PAGE_SIZE, len(self._all_receipts))

        for i in range(start, end):
            receipt = self._all_receipts[i]
            card = ReceiptCard(self.scroll, receipt, self.i18n.lang)
            card.grid(row=i, column=0, sticky="ew", pady=2)

        self._displayed = end

        # Remove old "show more" button if any
        if hasattr(self, "_more_btn") and self._more_btn and self._more_btn.winfo_exists():
            self._more_btn.destroy()

        # Add "show more" button if there are more receipts
        if self._displayed < len(self._all_receipts):
            remaining = len(self._all_receipts) - self._displayed
            self._more_btn = ctk.CTkButton(
                self.scroll,
                text=f"Show more ({remaining} remaining)",
                command=self._show_more,
            )
            self._more_btn.grid(row=self._displayed, column=0, pady=10)

    def destroy(self):
        self.i18n.remove_observer(self._update_texts)
        super().destroy()
