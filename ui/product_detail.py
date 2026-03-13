"""Product detail dialog — shows purchases, chart, split & merge controls."""

from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from charts import ACCENT_COLOR, BG_COLOR, FG_COLOR, GRID_COLOR, apply_dark_theme
from config import get_discount_mode
from db import (
    get_all_normalized_names,
    get_merge_sources,
    get_product_purchases,
    get_product_stats,
    merge_products,
    split_product,
)
from i18n import I18n

_ROW_EVEN = "transparent"
_ROW_ODD = "#2A2D2E"
_ROW_HOVER = "#383B3D"


class ProductDetailDialog(ctk.CTkToplevel):
    """Modal dialog showing all purchases for a single product."""

    def __init__(self, parent, product_name: str, on_change=None):
        super().__init__(parent)
        self.i18n = I18n()
        self._product_name = product_name
        self._on_change = on_change
        self._changed = False
        self._checkboxes: dict[int, ctk.BooleanVar] = {}  # item_id -> var

        self.title(f"{self.i18n.t('products.detail_title')} — {product_name}")
        self.geometry("850x650")
        self.minsize(700, 500)
        self.grab_set()
        self.focus_force()

        # Main layout
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)  # scrollable content area

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self):
        """Build the full dialog UI."""
        purchases = get_product_purchases(self._product_name)
        stats = get_product_stats(self._product_name)

        # ── Header: name + stats ──
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=15, pady=(15, 5))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header, text=self._product_name,
            font=("", 20, "bold"),
        ).grid(row=0, column=0, sticky="w")

        if stats and stats.get("purchase_count"):
            t = self.i18n.t
            stats_parts = [
                f'{stats["purchase_count"]} {t("products.detail_purchases")}',
                f'{t("products.detail_total_spent")}: {stats["total_spent"]:.2f} \u20ac',
                f'{t("products.detail_avg_price")}: {stats["avg_price"]:.2f} \u20ac',
                f'{t("products.detail_min_price")}: {stats["min_price"]:.2f} \u20ac',
                f'{t("products.detail_max_price")}: {stats["max_price"]:.2f} \u20ac',
            ]
            ctk.CTkLabel(
                header, text="   \u2022   ".join(stats_parts),
                font=("", 11), text_color="gray",
            ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        # ── Scrollable content ──
        scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        scroll.grid_columnconfigure(0, weight=1)

        content_row = 0

        # ── Chart: price scatter ──
        if purchases:
            chart_label = ctk.CTkLabel(
                scroll, text=self.i18n.t("products.detail_chart_title"),
                font=("", 14, "bold"),
            )
            chart_label.grid(row=content_row, column=0, sticky="w", padx=10, pady=(5, 2))
            content_row += 1

            fig = Figure(figsize=(7.5, 2.5), dpi=100)
            ax = fig.add_subplot(111)
            apply_dark_theme(fig, ax)

            dates = []
            prices = []
            for p in purchases:
                try:
                    dt = datetime.fromisoformat(p["date"])
                    dates.append(dt)
                    prices.append(p["unit_price"])
                except (ValueError, KeyError):
                    continue

            if dates:
                ax.scatter(dates, prices, color=ACCENT_COLOR, s=25, alpha=0.8, zorder=5)
                ax.plot(dates, prices, color=ACCENT_COLOR, alpha=0.3, linewidth=1, zorder=4)
                ax.set_ylabel("EUR", fontsize=9)
                import matplotlib.dates as mdates
                ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
                fig.autofmt_xdate(rotation=30, ha="right")
            else:
                ax.text(0.5, 0.5, "No data", ha="center", va="center",
                        color=FG_COLOR, fontsize=14)

            fig.tight_layout()
            canvas = FigureCanvasTkAgg(fig, master=scroll)
            canvas.draw()
            canvas.get_tk_widget().grid(row=content_row, column=0, sticky="ew", padx=10, pady=(0, 10))
            content_row += 1

        # ── Select all / none buttons ──
        sel_frame = ctk.CTkFrame(scroll, fg_color="transparent")
        sel_frame.grid(row=content_row, column=0, sticky="ew", padx=10, pady=(5, 2))

        ctk.CTkButton(
            sel_frame, text=self.i18n.t("products.detail_select_all"),
            command=self._select_all, width=120, height=26,
            fg_color="transparent", hover_color="#333333",
            text_color="#1F6AA5", font=("", 11),
        ).pack(side="left")

        ctk.CTkButton(
            sel_frame, text=self.i18n.t("products.detail_select_none"),
            command=self._select_none, width=120, height=26,
            fg_color="transparent", hover_color="#333333",
            text_color="gray", font=("", 11),
        ).pack(side="left", padx=(5, 0))

        self._selection_label = ctk.CTkLabel(
            sel_frame, text="", font=("", 11), text_color="gray",
        )
        self._selection_label.pack(side="right")

        content_row += 1

        # ── Purchases table ──
        discount_mode = get_discount_mode()
        table = ctk.CTkFrame(scroll)
        table.grid(row=content_row, column=0, sticky="ew", padx=10, pady=(2, 10))
        table.grid_columnconfigure(0, weight=0)  # checkbox
        table.grid_columnconfigure(1, weight=0)  # date
        table.grid_columnconfigure(2, weight=3)  # original name
        table.grid_columnconfigure(3, weight=0)  # qty
        table.grid_columnconfigure(4, weight=0)  # unit price
        table.grid_columnconfigure(5, weight=0)  # discount (optional)
        table.grid_columnconfigure(6, weight=0)  # total

        t = self.i18n.t
        headers = [
            "", t("products.detail_col_date"), t("products.detail_col_orig_name"),
            t("products.detail_col_qty"), t("products.detail_col_unit_price"),
        ]
        if discount_mode:
            headers.append(t("discounts.discount_label"))
        headers.append(t("products.detail_col_total"))

        for col, text in enumerate(headers):
            lbl = ctk.CTkLabel(
                table, text=text, font=("", 11, "bold"), anchor="w",
            )
            lbl.grid(row=0, column=col, padx=0, pady=0, sticky="nsew")
            lbl.configure(padx=8, pady=4)

        self._checkboxes.clear()
        for i, p in enumerate(purchases):
            r = i + 1
            base_bg = _ROW_ODD if r % 2 == 0 else _ROW_EVEN

            var = ctk.BooleanVar(value=False)
            self._checkboxes[p["item_id"]] = var

            cb = ctk.CTkCheckBox(
                table, text="", variable=var, width=20,
                fg_color=ACCENT_COLOR, hover_color="#333333",
                command=self._on_selection_changed,
            )
            cb.grid(row=r, column=0, padx=(8, 0), pady=2, sticky="w")

            date_str = p["date"][:10] if p["date"] else ""
            values = [
                (date_str, None),
                (p["name"], None),
                (f'{p["quantity"]:.0f}' if p["quantity"] == int(p["quantity"]) else f'{p["quantity"]:.1f}', None),
                (f'{p["unit_price"]:.2f} \u20ac', None),
            ]
            if discount_mode:
                disc = p.get("discount_amount", 0) or 0
                disc_text = f'-{disc:.2f} \u20ac' if disc > 0 else ""
                disc_color = "#2ea043" if disc > 0 else None
                values.append((disc_text, disc_color))
            values.append((f'{p["price"]:.2f} \u20ac', None))

            row_labels = []
            for col, (val, color) in enumerate(values):
                lbl = ctk.CTkLabel(
                    table, text=val, font=("", 11), anchor="w",
                    fg_color=base_bg,
                    text_color=color if color else ("gray90", "gray90"),
                )
                lbl.grid(row=r, column=col + 1, padx=0, pady=0, sticky="nsew")
                lbl.configure(padx=8, pady=4)
                row_labels.append(lbl)

            # Hover
            for w in row_labels:
                w.bind("<Enter>", lambda e, ws=row_labels: self._on_row_enter(ws))
                w.bind("<Leave>", lambda e, ws=row_labels, bg=base_bg: self._on_row_leave(ws, bg))

        content_row += 1

        # ── Action buttons ──
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=2, column=0, sticky="ew", padx=15, pady=(5, 15))

        self._split_btn = ctk.CTkButton(
            actions, text=self.i18n.t("products.detail_split"),
            command=self._on_split, width=180, state="disabled",
        )
        self._split_btn.pack(side="left")

        ctk.CTkButton(
            actions, text=self.i18n.t("products.detail_merge"),
            command=self._on_merge, width=180,
        ).pack(side="left", padx=(10, 0))

    def _on_selection_changed(self):
        """Update split button state and selection count."""
        count = sum(1 for v in self._checkboxes.values() if v.get())
        total = len(self._checkboxes)
        self._split_btn.configure(state="normal" if count > 0 and count < total else "disabled")
        if count > 0:
            self._selection_label.configure(text=f"{count}/{total}")
        else:
            self._selection_label.configure(text="")

    def _select_all(self):
        for v in self._checkboxes.values():
            v.set(True)
        self._on_selection_changed()

    def _select_none(self):
        for v in self._checkboxes.values():
            v.set(False)
        self._on_selection_changed()

    def _on_row_enter(self, labels):
        for lbl in labels:
            lbl.configure(fg_color=_ROW_HOVER)

    def _on_row_leave(self, labels, base_bg):
        for lbl in labels:
            lbl.configure(fg_color=base_bg)

    def _on_split(self):
        """Split selected items into a new product."""
        selected = [iid for iid, v in self._checkboxes.items() if v.get()]
        if not selected:
            return

        dialog = ctk.CTkInputDialog(
            text=self.i18n.t("products.detail_split_prompt"),
            title=self.i18n.t("products.detail_split"),
        )
        new_name = dialog.get_input()
        if not new_name or not new_name.strip():
            return

        new_name = new_name.strip()
        split_product(selected, new_name)
        self._changed = True
        self._rebuild()

    def _on_merge(self):
        """Open merge dialog to pick products to merge into this one."""
        MergeDialog(self, self._product_name, on_done=self._after_merge)

    def _after_merge(self, merged: bool):
        if merged:
            self._changed = True
            self._rebuild()

    def _rebuild(self):
        """Rebuild the entire dialog content after data changes."""
        for w in self.winfo_children():
            w.destroy()
        self._checkboxes.clear()
        # Re-read product name (might have changed if all items were split away)
        purchases = get_product_purchases(self._product_name)
        if not purchases:
            # All items were split away — close dialog
            self._on_close()
            return
        self._build_ui()

    def _on_close(self):
        if self._changed and self._on_change:
            self._on_change()
        self.grab_release()
        self.destroy()


class MergeDialog(ctk.CTkToplevel):
    """Dialog for selecting products to merge into the target."""

    def __init__(self, parent, target_name: str, on_done=None):
        super().__init__(parent)
        self.i18n = I18n()
        self._target = target_name
        self._on_done = on_done
        self._merged = False
        self._product_vars: dict[str, ctk.BooleanVar] = {}

        self.title(self.i18n.t("products.detail_merge"))
        self.geometry("450x500")
        self.minsize(350, 400)
        self.grab_set()
        self.focus_force()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Search
        self._search_var = ctk.StringVar()
        self._search_var.trace_add("write", self._on_search)
        search = ctk.CTkEntry(
            self, textvariable=self._search_var,
            placeholder_text=self.i18n.t("products.detail_merge_search"),
        )
        search.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 5))

        # Scrollable list
        self._list_frame = ctk.CTkScrollableFrame(self)
        self._list_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=5)
        self._list_frame.grid_columnconfigure(0, weight=1)

        # Already merged sources
        self._already_merged = set(get_merge_sources(target_name))

        # Load all product names
        all_names = get_all_normalized_names()
        self._all_names = [n for n in all_names if n != target_name]

        self._populate_list(self._all_names)

        # Merge button
        self._merge_btn = ctk.CTkButton(
            self, text=self.i18n.t("products.detail_merge"),
            command=self._do_merge, state="disabled",
        )
        self._merge_btn.grid(row=2, column=0, sticky="ew", padx=10, pady=(5, 10))

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _populate_list(self, names: list[str]):
        for w in self._list_frame.winfo_children():
            w.destroy()
        self._product_vars.clear()

        for i, name in enumerate(names):
            var = ctk.BooleanVar(value=False)
            self._product_vars[name] = var

            cb = ctk.CTkCheckBox(
                self._list_frame, text=name, variable=var,
                font=("", 12), command=self._on_check,
                fg_color=ACCENT_COLOR,
            )
            cb.grid(row=i, column=0, sticky="w", padx=5, pady=2)

    def _on_search(self, *_args):
        query = self._search_var.get().strip().lower()
        if query:
            filtered = [n for n in self._all_names if query in n.lower()]
        else:
            filtered = self._all_names
        self._populate_list(filtered)

    def _on_check(self):
        count = sum(1 for v in self._product_vars.values() if v.get())
        self._merge_btn.configure(state="normal" if count > 0 else "disabled")

    def _do_merge(self):
        selected = [name for name, v in self._product_vars.items() if v.get()]
        if not selected:
            return

        confirm_text = (
            self.i18n.t("products.detail_merge_confirm")
            .replace("{count}", str(len(selected)))
            .replace("{target}", self._target)
        )
        if not messagebox.askyesno(self.i18n.t("products.detail_merge"), confirm_text):
            return

        for source in selected:
            merge_products(source, self._target)

        self._merged = True
        self._on_close()

    def _on_close(self):
        if self._on_done:
            self._on_done(self._merged)
        self.grab_release()
        self.destroy()
