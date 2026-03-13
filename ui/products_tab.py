"""Products tab with price trends chart and product table."""

from datetime import datetime, timedelta

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from charts import LINE_COLORS, create_price_trend_chart, setup_price_hover
from db import get_inflation_data, get_price_history, get_products_table
from i18n import I18n

_RANGE_KEYS = ["all", "5y", "2y", "1y"]
_GROUP_KEYS = ["day", "week", "month"]

# Column definitions: (sort_col, i18n_key, default_ascending)
_COLUMNS = [
    ("name", "col_item", True),
    ("purchase_count", "col_purchases", False),
    ("first_price", "col_first_price", False),
    ("last_price", "col_last_price", False),
    ("change_pct", "col_change", False),
    ("total_spent", "col_total_spent", False),
    ("last_date", "col_last_bought", False),
]
_NUM_COLS = len(_COLUMNS)

_TABLE_PAGE_SIZE = 50
_ROW_EVEN = "transparent"
_ROW_ODD = "#2A2D2E"
_ROW_HOVER = "#383B3D"


class ProductsTab(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.i18n = I18n()
        self._canvases: list[FigureCanvasTkAgg] = []
        self._slots: dict[str, int] = {}  # name -> color slot (0-9)
        self._trend_fig: Figure | None = None
        self._trend_canvas: FigureCanvasTkAgg | None = None
        self._row_labels: dict[str, list[ctk.CTkLabel]] = {}
        self._range_key: str = "all"
        self._group_key: str = "month"
        self._sort_col: str = "purchase_count"
        self._sort_asc: bool = False
        self._search_text: str = ""
        self._search_after_id: str | None = None
        self._table_offset: int = 0
        self._table_total: int = 0
        self._table_frame: ctk.CTkFrame | None = None
        self._table_row_idx: int = 0  # next grid row inside the table
        self._header_labels: list[ctk.CTkLabel] = []
        self._more_btn = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.scroll = ctk.CTkScrollableFrame(self)
        self.scroll.grid(row=0, column=0, sticky="nsew")
        self.scroll.grid_columnconfigure(0, weight=1)

        self.i18n.on_language_change(self._update_texts)
        self.after(100, self.refresh)

    def _update_texts(self):
        self.refresh()

    def _get_date_from(self) -> str | None:
        """Return ISO date cutoff based on current range selection."""
        if self._range_key == "all":
            return None
        years = {"5y": 5, "2y": 2, "1y": 1}[self._range_key]
        cutoff = (datetime.now() - timedelta(days=years * 365)).strftime("%Y-%m-%d")
        return cutoff

    def _on_range_change(self, _value: str):
        for key in _RANGE_KEYS:
            if self.i18n.t(f"products.range_{key}") == _value:
                self._range_key = key
                break
        self._rebuild_table()
        self._update_trend_chart()

    def _on_group_change(self, _value: str):
        for key in _GROUP_KEYS:
            if self.i18n.t(f"products.group_{key}") == _value:
                self._group_key = key
                break
        self._update_trend_chart()

    def _on_header_click(self, col_key: str, default_asc: bool):
        """Handle click on a column header to sort."""
        if self._sort_col == col_key:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col_key
            self._sort_asc = default_asc
        self._update_header_indicators()
        self._rebuild_table()

    def _update_header_indicators(self):
        """Update ▲/▼ indicators on column headers."""
        for i, (col_key, i18n_key, _) in enumerate(_COLUMNS):
            if i >= len(self._header_labels):
                break
            lbl = self._header_labels[i]
            base_text = self.i18n.t(f"products.{i18n_key}")
            if col_key == self._sort_col:
                arrow = " ▲" if self._sort_asc else " ▼"
                lbl.configure(text=base_text + arrow, text_color="#1F6AA5")
            else:
                lbl.configure(text=base_text, text_color="#DCE4EE")

    def _on_search_typing(self, *_args):
        """Debounced search: wait 300ms after last keystroke."""
        if self._search_after_id:
            self.after_cancel(self._search_after_id)
        self._search_after_id = self.after(300, self._apply_search)

    def _apply_search(self):
        self._search_after_id = None
        text = self._search_var.get().strip()
        if text != self._search_text:
            self._search_text = text
            self._rebuild_table()

    def _rebuild_table(self):
        """Clear and reload the product table from scratch."""
        if not self._table_frame:
            return
        # Remove all data rows + show-more button (keep header row 0)
        for w in self._table_frame.winfo_children():
            info = w.grid_info()
            if info and int(info.get("row", 0)) > 0:
                w.destroy()
        # Also remove show-more button if it exists
        if self._more_btn and self._more_btn.winfo_exists():
            self._more_btn.destroy()
            self._more_btn = None
        self._table_offset = 0
        self._table_row_idx = 1  # after header
        self._row_labels.clear()
        self._load_table_page()
        self._update_row_highlights()

    MAX_TRACES = 10

    def _next_free_slot(self) -> int:
        used = set(self._slots.values())
        for i in range(self.MAX_TRACES):
            if i not in used:
                return i
        return 0

    def _toggle_item(self, name: str):
        """Toggle an item's visibility on the price trend chart."""
        if name in self._slots:
            del self._slots[name]
        elif len(self._slots) >= self.MAX_TRACES:
            return
        else:
            self._slots[name] = self._next_free_slot()
        self._update_trend_chart()
        self._update_row_highlights()

    def _clear_all_traces(self):
        """Remove all traces from the chart."""
        self._slots.clear()
        self._update_trend_chart()
        self._update_row_highlights()

    def _get_color_map(self) -> dict[str, str]:
        """Return name->color based on fixed slot assignments."""
        return {
            name: LINE_COLORS[slot % len(LINE_COLORS)]
            for name, slot in self._slots.items()
        }

    def _update_row_highlights(self):
        """Update visual highlight on table rows."""
        cmap = self._get_color_map()
        for name, labels in self._row_labels.items():
            lbl_name = labels[0]
            if name in cmap:
                lbl_name.configure(text=f"\u25cf {name}", text_color=cmap[name])
            else:
                lbl_name.configure(text=f"  {name}", text_color="#DCE4EE")

    def _group_history(self, history: list[dict]) -> list[dict]:
        """Aggregate daily price history by group interval (day/week/month).

        Input: [{date: "2024-01-15T...", price: 1.23}, ...]
        Output: [{month: "2024-01-15", price: 1.23}, ...]  (key is "month" for compat)
        """
        from collections import defaultdict

        if self._group_key == "day":
            # Average per calendar day
            grouped: dict[str, list[float]] = defaultdict(list)
            for d in history:
                key = d["date"][:10]  # "2024-01-15"
                grouped[key].append(d["price"])
            return [
                {"month": k, "price": sum(v) / len(v)}
                for k, v in sorted(grouped.items())
            ]

        if self._group_key == "week":
            grouped = defaultdict(list)
            for d in history:
                dt = datetime.strptime(d["date"][:10], "%Y-%m-%d")
                # ISO week: Monday-start, key = "2024-W03"
                iso = dt.isocalendar()
                key = f"{iso[0]}-W{iso[1]:02d}"
                grouped[key].append(d["price"])
            return [
                {"month": k, "price": sum(v) / len(v)}
                for k, v in sorted(grouped.items())
            ]

        # month
        grouped = defaultdict(list)
        for d in history:
            key = d["date"][:7]  # "2024-01"
            grouped[key].append(d["price"])
        return [
            {"month": k, "price": sum(v) / len(v)}
            for k, v in sorted(grouped.items())
        ]

    def _update_trend_chart(self):
        """Redraw the price trend chart with currently selected items."""
        if not self._trend_fig or not self._trend_canvas:
            return

        date_from = self._get_date_from()
        trend_data = {}
        for name in self._slots:
            history = get_price_history(name, date_from=date_from)
            if history:
                trend_data[name] = self._group_history(history)

        create_price_trend_chart(trend_data, self._trend_fig, self._get_color_map())
        self._trend_canvas.draw()
        setup_price_hover(self._trend_fig, self._trend_canvas)

    def refresh(self):
        for w in self.scroll.winfo_children():
            w.destroy()
        self._canvases.clear()
        self._row_labels.clear()
        self._header_labels.clear()
        self._trend_fig = None
        self._trend_canvas = None

        row = 0

        # Section 1: Price trends header with range/group selectors
        trend_header = ctk.CTkFrame(self.scroll, fg_color="transparent")
        trend_header.grid(row=row, column=0, sticky="ew", padx=10, pady=(10, 5))
        trend_header.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            trend_header, text=self.i18n.t("products.price_trends"),
            font=("", 18, "bold"),
        ).grid(row=0, column=0, sticky="w")

        # Group selector
        group_values = [self.i18n.t(f"products.group_{k}") for k in _GROUP_KEYS]
        current_group = self.i18n.t(f"products.group_{self._group_key}")
        group_menu = ctk.CTkOptionMenu(
            trend_header, values=group_values, width=130,
            command=self._on_group_change,
        )
        group_menu.set(current_group)
        group_menu.grid(row=0, column=4, padx=(5, 0))

        # Range selector
        range_values = [self.i18n.t(f"products.range_{k}") for k in _RANGE_KEYS]
        current_range = self.i18n.t(f"products.range_{self._range_key}")
        range_menu = ctk.CTkOptionMenu(
            trend_header, values=range_values, width=130,
            command=self._on_range_change,
        )
        range_menu.set(current_range)
        range_menu.grid(row=0, column=3, padx=(5, 0))

        # Clear all button
        ctk.CTkButton(
            trend_header,
            text=self.i18n.t("products.clear_traces"),
            command=self._clear_all_traces,
            width=100, height=28,
            fg_color="transparent", hover_color="#333333",
            text_color="gray", font=("", 11),
        ).grid(row=0, column=2, padx=(5, 0))

        row += 1

        # Initialize from inflation table if no selection yet
        date_from = self._get_date_from()
        inflation = get_inflation_data()
        if not self._slots and inflation:
            self._slots[inflation[0]["name"]] = 0

        trend_data = {}
        for name in self._slots:
            history = get_price_history(name, date_from=date_from)
            if history:
                trend_data[name] = self._group_history(history)

        self._trend_fig = Figure(figsize=(8, 4), dpi=100)
        create_price_trend_chart(trend_data, self._trend_fig, self._get_color_map())
        self._trend_canvas = FigureCanvasTkAgg(self._trend_fig, master=self.scroll)
        self._trend_canvas.draw()
        setup_price_hover(self._trend_fig, self._trend_canvas)
        self._trend_canvas.get_tk_widget().grid(row=row, column=0, sticky="ew", padx=10, pady=(0, 15))
        self._canvases.append(self._trend_canvas)
        row += 1

        # Section 2: Products table header with search
        table_header = ctk.CTkFrame(self.scroll, fg_color="transparent")
        table_header.grid(row=row, column=0, sticky="ew", padx=10, pady=(10, 5))

        ctk.CTkLabel(
            table_header, text=self.i18n.t("products.inflation"),
            font=("", 18, "bold"),
        ).pack(side="left")

        # Search entry
        self._search_var = ctk.StringVar(value=self._search_text)
        self._search_var.trace_add("write", self._on_search_typing)
        search_entry = ctk.CTkEntry(
            table_header,
            textvariable=self._search_var,
            placeholder_text=self.i18n.t("products.search_placeholder"),
            width=200,
        )
        search_entry.pack(side="right")

        row += 1

        hint_text = self.i18n.t("products.click_hint")
        ctk.CTkLabel(
            self.scroll, text=hint_text,
            font=("", 11), text_color="gray",
        ).grid(row=row, column=0, sticky="w", padx=10, pady=(0, 5))
        row += 1

        # Table frame
        table = ctk.CTkFrame(self.scroll)
        table.grid(row=row, column=0, sticky="ew", padx=10, pady=(0, 10))
        table.grid_columnconfigure(0, weight=3)  # Item name
        table.grid_columnconfigure((1, 2, 3, 4, 5, 6), weight=1)
        self._table_frame = table
        self._more_btn = None

        # Clickable column headers
        self._header_labels = []
        for col, (col_key, i18n_key, default_asc) in enumerate(_COLUMNS):
            base_text = self.i18n.t(f"products.{i18n_key}")
            if col_key == self._sort_col:
                arrow = " ▲" if self._sort_asc else " ▼"
                text = base_text + arrow
                text_color = "#1F6AA5"
            else:
                text = base_text
                text_color = "#DCE4EE"

            lbl = ctk.CTkLabel(
                table, text=text, font=("", 12, "bold"),
                anchor="w", cursor="hand2", text_color=text_color,
            )
            lbl.grid(row=0, column=col, padx=0, pady=0, sticky="nsew")
            lbl.configure(padx=8, pady=5)
            lbl.bind("<Button-1>", lambda e, k=col_key, d=default_asc: self._on_header_click(k, d))
            self._header_labels.append(lbl)

        self._table_offset = 0
        self._table_row_idx = 1
        self._load_table_page()
        self._update_row_highlights()

    def _load_table_page(self):
        """Load the next page of products into the table."""
        table = self._table_frame
        if not table:
            return

        # Remove old "show more" button
        if self._more_btn and self._more_btn.winfo_exists():
            self._more_btn.destroy()
            self._more_btn = None

        products, self._table_total = get_products_table(
            sort_col=self._sort_col,
            sort_asc=self._sort_asc,
            limit=_TABLE_PAGE_SIZE,
            offset=self._table_offset,
            date_from=self._get_date_from(),
            search=self._search_text or None,
        )

        if not products and self._table_offset == 0:
            ctk.CTkLabel(
                table, text=self.i18n.t("products.no_data"),
                font=("", 13), text_color="gray",
            ).grid(row=1, column=0, columnspan=_NUM_COLS, padx=10, pady=10)
            return

        for item in products:
            name = item["name"]
            count_str = str(item["purchase_count"])
            first_p = f'{item["first_price"]:.2f} \u20ac'
            last_p = f'{item["last_price"]:.2f} \u20ac'
            change = item["change_pct"]
            total_spent = f'{item["total_spent"]:.2f} \u20ac'
            last_date = item["last_date"][:10] if item["last_date"] else ""

            if change > 0:
                change_str = f"+{change:.1f}%"
                change_color = "#FF6B6B"
            elif change < 0:
                change_str = f"{change:.1f}%"
                change_color = "#6BCB77"
            else:
                change_str = "0.0%"
                change_color = "gray"

            r = self._table_row_idx
            # Alternating row background
            base_bg = _ROW_ODD if r % 2 == 0 else _ROW_EVEN

            lbl_name = ctk.CTkLabel(table, text=name, font=("", 11), anchor="w", cursor="hand2", fg_color=base_bg)
            lbl_name.grid(row=r, column=0, padx=0, pady=0, sticky="nsew")
            lbl_count = ctk.CTkLabel(table, text=count_str, font=("", 11), anchor="w", text_color="gray", cursor="hand2", fg_color=base_bg)
            lbl_count.grid(row=r, column=1, padx=0, pady=0, sticky="nsew")
            lbl_first = ctk.CTkLabel(table, text=first_p, font=("", 11), anchor="w", cursor="hand2", fg_color=base_bg)
            lbl_first.grid(row=r, column=2, padx=0, pady=0, sticky="nsew")
            lbl_last = ctk.CTkLabel(table, text=last_p, font=("", 11), anchor="w", cursor="hand2", fg_color=base_bg)
            lbl_last.grid(row=r, column=3, padx=0, pady=0, sticky="nsew")
            lbl_change = ctk.CTkLabel(table, text=change_str, font=("", 11, "bold"), anchor="w", text_color=change_color, cursor="hand2", fg_color=base_bg)
            lbl_change.grid(row=r, column=4, padx=0, pady=0, sticky="nsew")
            lbl_spent = ctk.CTkLabel(table, text=total_spent, font=("", 11), anchor="w", cursor="hand2", fg_color=base_bg)
            lbl_spent.grid(row=r, column=5, padx=0, pady=0, sticky="nsew")
            lbl_date = ctk.CTkLabel(table, text=last_date, font=("", 11), anchor="w", text_color="gray", cursor="hand2", fg_color=base_bg)
            lbl_date.grid(row=r, column=6, padx=0, pady=0, sticky="nsew")

            row_labels = [lbl_name, lbl_count, lbl_first, lbl_last, lbl_change, lbl_spent, lbl_date]
            for lbl in row_labels:
                lbl.configure(padx=8, pady=4)
                lbl.bind("<Button-1>", lambda e, n=name: self._toggle_item(n))
                lbl.bind("<Enter>", lambda e, lbls=row_labels: self._on_row_enter(lbls))
                lbl.bind("<Leave>", lambda e, lbls=row_labels, bg=base_bg: self._on_row_leave(lbls, bg))

            self._row_labels[name] = row_labels
            self._table_row_idx += 1

        self._table_offset += len(products)

        # "Show more" button
        remaining = self._table_total - self._table_offset
        if remaining > 0:
            btn_text = self.i18n.t("products.show_more").replace("{remaining}", str(remaining))
            self._more_btn = ctk.CTkButton(
                table, text=btn_text,
                command=self._on_show_more,
                fg_color="transparent", hover_color="#333333",
                text_color="#1F6AA5", font=("", 12),
            )
            self._more_btn.grid(
                row=self._table_row_idx, column=0, columnspan=_NUM_COLS, pady=10,
            )

    def _on_row_enter(self, labels: list[ctk.CTkLabel]):
        for lbl in labels:
            lbl.configure(fg_color=_ROW_HOVER)

    def _on_row_leave(self, labels: list[ctk.CTkLabel], base_bg: str):
        for lbl in labels:
            lbl.configure(fg_color=base_bg)

    def _on_show_more(self):
        self._load_table_page()
        self._update_row_highlights()

    def destroy(self):
        self.i18n.remove_observer(self._update_texts)
        super().destroy()
