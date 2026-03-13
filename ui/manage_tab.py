"""Manage tab — split & merge products using two-panel workspace."""

import customtkinter as ctk

from db import (
    get_all_normalized_names,
    get_all_product_counts,
    get_product_purchases,
    split_product,
    unsplit_product,
)
from i18n import I18n

_ROW_EVEN = "transparent"
_ROW_ODD = "#2A2D2E"
_ROW_HOVER = "#383B3D"
_ACCENT = "#1F6AA5"


class ManageTab(ctk.CTkFrame):
    """Two-panel workspace: product list (left) + purchase details (right)."""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.i18n = I18n()

        # State: which products are loaded into the workspace
        self._workspace: list[str] = []  # ordered list of norm_names
        self._checkboxes: dict[int, ctk.BooleanVar] = {}  # item_id -> var
        self._group_vars: dict[str, ctk.BooleanVar] = {}  # norm_name -> group var
        self._left_search_text: str = ""
        self._left_search_after: str | None = None

        self.grid_columnconfigure(0, weight=0)  # left panel
        self.grid_columnconfigure(1, weight=1)  # right panel
        self.grid_rowconfigure(0, weight=1)

        self._build_left_panel()
        self._build_right_panel()

        self.i18n.on_language_change(self._update_texts)

    # ── Left panel: product list ──

    def _build_left_panel(self):
        left = ctk.CTkFrame(self, width=280)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)
        left.grid_propagate(False)
        self._left_panel = left

        # Search
        self._left_search_var = ctk.StringVar()
        self._left_search_var.trace_add("write", self._on_left_search)
        self._left_search = ctk.CTkEntry(
            left, textvariable=self._left_search_var,
            placeholder_text=self.i18n.t("manage.search_products"),
        )
        self._left_search.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))

        # Scrollable product list
        self._left_list = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self._left_list.grid(row=1, column=0, sticky="nsew", padx=4, pady=(0, 4))
        self._left_list.grid_columnconfigure(0, weight=1)

        # Hint
        self._left_hint = ctk.CTkLabel(
            left, text=self.i18n.t("manage.dblclick_add"),
            font=("", 10), text_color="gray",
        )
        self._left_hint.grid(row=2, column=0, sticky="w", padx=8, pady=(0, 6))

        self._show_left_hint()

    def _on_left_search(self, *_args):
        if self._left_search_after:
            self.after_cancel(self._left_search_after)
        self._left_search_after = self.after(300, self._apply_left_search)

    def _apply_left_search(self):
        self._left_search_after = None
        text = self._left_search_var.get().strip()
        if text != self._left_search_text:
            self._left_search_text = text
            self._populate_left_list()

    def _show_left_hint(self):
        """Show hint when search is empty or too short."""
        for w in self._left_list.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self._left_list,
            text=self.i18n.t("manage.search_hint"),
            font=("", 11), text_color="gray",
        ).grid(row=0, column=0, padx=12, pady=20)

    def _populate_left_list(self):
        for w in self._left_list.winfo_children():
            w.destroy()

        search = self._left_search_text.lower()
        if len(search) < 3:
            self._show_left_hint()
            return

        all_names = get_all_normalized_names()
        counts = get_all_product_counts()
        all_names = [n for n in all_names if search in n.lower()]

        if not all_names:
            ctk.CTkLabel(
                self._left_list,
                text=self.i18n.t("manage.no_results"),
                font=("", 11), text_color="gray",
            ).grid(row=0, column=0, padx=12, pady=20)
            return

        for i, name in enumerate(all_names):
            count = counts.get(name, 0)

            in_workspace = name in self._workspace
            text_color = _ACCENT if in_workspace else "#DCE4EE"

            row = ctk.CTkFrame(self._left_list, fg_color="transparent", cursor="hand2")
            row.grid(row=i, column=0, sticky="ew", pady=1)
            row.grid_columnconfigure(0, weight=1)

            lbl_name = ctk.CTkLabel(
                row, text=name, font=("", 12), anchor="w",
                text_color=text_color, cursor="hand2",
            )
            lbl_name.grid(row=0, column=0, sticky="w", padx=(8, 4))

            lbl_count = ctk.CTkLabel(
                row, text=str(count), font=("", 11),
                text_color="gray", cursor="hand2", width=35,
            )
            lbl_count.grid(row=0, column=1, sticky="e", padx=(0, 8))

            # Double-click to add/remove from workspace
            for w in (row, lbl_name, lbl_count):
                w.bind("<Double-Button-1>", lambda e, n=name: self._toggle_workspace(n))

    def _toggle_workspace(self, name: str):
        if name in self._workspace:
            self._workspace.remove(name)
        else:
            self._workspace.append(name)
        self._populate_left_list()
        self._rebuild_right_panel()

    # ── Right panel: workspace with purchase details ──

    def _build_right_panel(self):
        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=1)
        self._right_panel = right

        # Scrollable area for purchase groups
        self._right_scroll = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self._right_scroll.grid(row=0, column=0, sticky="nsew")
        self._right_scroll.grid_columnconfigure(0, weight=1)

        # Action buttons at bottom
        actions = ctk.CTkFrame(right, fg_color="transparent")
        actions.grid(row=1, column=0, sticky="ew", padx=10, pady=(5, 8))
        for col in range(4):
            actions.grid_columnconfigure(col, weight=1)

        self._merge_btn = ctk.CTkButton(
            actions, text=self.i18n.t("manage.merge_selected"),
            command=self._on_merge, state="disabled",
        )
        self._merge_btn.grid(row=0, column=0, sticky="ew", padx=(0, 5))

        self._split_btn = ctk.CTkButton(
            actions, text=self.i18n.t("manage.split_selected"),
            command=self._on_split, state="disabled",
        )
        self._split_btn.grid(row=0, column=1, sticky="ew", padx=5)

        self._revert_btn = ctk.CTkButton(
            actions, text=self.i18n.t("manage.revert_selected"),
            command=self._on_revert, state="disabled",
            fg_color="transparent", border_width=1,
        )
        self._revert_btn.grid(row=0, column=2, sticky="ew", padx=5)

        self._clear_btn = ctk.CTkButton(
            actions, text=self.i18n.t("manage.clear_workspace"),
            command=self._on_clear, state="disabled",
            fg_color="transparent", border_width=1,
        )
        self._clear_btn.grid(row=0, column=3, sticky="ew", padx=(5, 0))

        self._sel_label = ctk.CTkLabel(
            actions, text="", font=("", 11), text_color="gray",
        )
        self._sel_label.grid(row=0, column=4, sticky="e", padx=(5, 0))

        self._show_empty_hint()

    def _show_empty_hint(self):
        for w in self._right_scroll.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self._right_scroll,
            text=self.i18n.t("manage.workspace_hint"),
            font=("", 13), text_color="gray",
        ).grid(row=0, column=0, padx=20, pady=40)

    def _rebuild_right_panel(self):
        """Rebuild workspace content based on loaded products."""
        # Preserve unchecked state across rebuilds
        unchecked = {iid for iid, v in self._checkboxes.items() if not v.get()}

        for w in self._right_scroll.winfo_children():
            w.destroy()
        self._checkboxes.clear()
        self._group_vars.clear()

        if not self._workspace:
            self._show_empty_hint()
            self._update_buttons()
            return

        content_row = 0
        for prod_name in self._workspace:
            purchases = get_product_purchases(prod_name)
            count = len(purchases)

            # Group header
            grp_frame = ctk.CTkFrame(self._right_scroll, fg_color="transparent")
            grp_frame.grid(row=content_row, column=0, sticky="ew", padx=5, pady=(8, 2))
            grp_frame.grid_columnconfigure(1, weight=1)

            grp_ids = {p["item_id"] for p in purchases}
            all_checked = not (grp_ids & unchecked)
            grp_var = ctk.BooleanVar(value=all_checked)
            self._group_vars[prod_name] = grp_var

            ctk.CTkCheckBox(
                grp_frame, text="", variable=grp_var, width=20,
                fg_color=_ACCENT, hover_color="#333333",
                command=lambda n=prod_name: self._on_group_toggle(n),
            ).grid(row=0, column=0, padx=(4, 2))

            ctk.CTkLabel(
                grp_frame, text=f"{prod_name}  ({count})",
                font=("", 13, "bold"), anchor="w",
            ).grid(row=0, column=1, sticky="w", padx=4)

            # Remove button
            ctk.CTkButton(
                grp_frame, text="\u2715", width=28, height=24,
                fg_color="transparent", hover_color="#333333",
                text_color="gray", font=("", 12),
                command=lambda n=prod_name: self._remove_from_workspace(n),
            ).grid(row=0, column=2, padx=(0, 4))

            content_row += 1

            # Purchases table
            table = ctk.CTkFrame(self._right_scroll)
            table.grid(row=content_row, column=0, sticky="ew", padx=10, pady=(0, 4))
            table.grid_columnconfigure(0, weight=0)  # checkbox
            table.grid_columnconfigure(1, weight=0)  # date
            table.grid_columnconfigure(2, weight=2)  # orig name
            table.grid_columnconfigure(3, weight=0)  # qty
            table.grid_columnconfigure(4, weight=0)  # unit price
            table.grid_columnconfigure(5, weight=0)  # total

            for ri, p in enumerate(purchases):
                base_bg = _ROW_ODD if ri % 2 == 0 else _ROW_EVEN

                checked = p["item_id"] not in unchecked
                var = ctk.BooleanVar(value=checked)
                self._checkboxes[p["item_id"]] = var

                cb = ctk.CTkCheckBox(
                    table, text="", variable=var, width=20,
                    fg_color=_ACCENT, hover_color="#333333",
                    command=self._on_check_changed,
                )
                cb.grid(row=ri, column=0, padx=(6, 0), pady=1, sticky="w")

                date_str = p["date"][:10] if p["date"] else ""
                qty = p["quantity"]
                qty_str = f"{qty:.0f}" if qty == int(qty) else f"{qty:.1f}"
                values = [
                    date_str,
                    p["name"],
                    qty_str,
                    f'{p["unit_price"]:.2f} \u20ac',
                    f'{p["price"]:.2f} \u20ac',
                ]

                row_labels = []
                for col, val in enumerate(values):
                    lbl = ctk.CTkLabel(
                        table, text=val, font=("", 11), anchor="w",
                        fg_color=base_bg,
                    )
                    lbl.grid(row=ri, column=col + 1, padx=0, pady=0, sticky="nsew")
                    lbl.configure(padx=6, pady=3)
                    row_labels.append(lbl)

                for w in row_labels:
                    w.bind("<Enter>", lambda e, ls=row_labels: self._row_enter(ls))
                    w.bind("<Leave>", lambda e, ls=row_labels, bg=base_bg: self._row_leave(ls, bg))

            content_row += 1

        self._update_buttons()

    def _remove_from_workspace(self, name: str):
        if name in self._workspace:
            self._workspace.remove(name)
            self._populate_left_list()
            self._rebuild_right_panel()

    def _on_group_toggle(self, group_name: str):
        """Toggle all checkboxes in a group."""
        val = self._group_vars[group_name].get()
        purchases = get_product_purchases(group_name)
        for p in purchases:
            if p["item_id"] in self._checkboxes:
                self._checkboxes[p["item_id"]].set(val)
        self._update_buttons()

    def _on_check_changed(self):
        self._update_buttons()

    def _update_buttons(self):
        """Update merge/split button states based on selection."""
        selected = [iid for iid, v in self._checkboxes.items() if v.get()]
        total = len(self._checkboxes)
        count = len(selected)

        # Split: need some selected but not all from workspace
        self._split_btn.configure(state="normal" if 0 < count < total else "disabled")
        # Merge: need >=2 selected
        self._merge_btn.configure(state="normal" if count >= 2 else "disabled")
        # Revert: need at least 1 selected
        self._revert_btn.configure(state="normal" if count > 0 else "disabled")
        # Clear: need at least 1 product in workspace
        self._clear_btn.configure(state="normal" if total > 0 else "disabled")

        if count > 0:
            self._sel_label.configure(text=f"{count}/{total}")
        else:
            self._sel_label.configure(text="")

    # ── Actions ──

    def _on_merge(self):
        """Merge all selected purchases into one product name."""
        selected_ids = [iid for iid, v in self._checkboxes.items() if v.get()]
        if len(selected_ids) < 2:
            return

        # Suggest the name with most purchases among workspace products
        counts = get_all_product_counts()
        best_name = self._workspace[0] if self._workspace else ""
        best_count = 0
        for name in self._workspace:
            c = counts.get(name, 0)
            if c > best_count:
                best_count = c
                best_name = name

        new_name = self._ask_name(
            self.i18n.t("manage.merge_selected"),
            self.i18n.t("manage.merge_name_prompt"),
            default=best_name,
        )
        if not new_name:
            return

        # Use split_product since it works on individual item_ids
        split_product(selected_ids, new_name)

        # Update workspace
        if new_name not in self._workspace:
            self._workspace.append(new_name)
        # Remove products that now have 0 purchases
        counts = get_all_product_counts()
        self._workspace = [n for n in self._workspace if counts.get(n, 0) > 0]
        if new_name not in self._workspace:
            self._workspace.append(new_name)

        self._populate_left_list()
        self._rebuild_right_panel()

    def _on_split(self):
        """Split selected purchases into a new product."""
        selected_ids = [iid for iid, v in self._checkboxes.items() if v.get()]
        if not selected_ids:
            return

        # Find the original name of the first selected item for default
        default_name = ""
        for prod_name in self._workspace:
            for p in get_product_purchases(prod_name):
                if p["item_id"] in selected_ids:
                    default_name = p["name"]
                    break
            if default_name:
                break

        new_name = self._ask_name(
            self.i18n.t("manage.split_selected"),
            self.i18n.t("manage.split_name_prompt"),
            default=default_name,
        )
        if not new_name:
            return

        split_product(selected_ids, new_name)

        # Add new product to workspace if not there
        if new_name not in self._workspace:
            self._workspace.append(new_name)
        # Remove products that now have 0 purchases
        counts = get_all_product_counts()
        self._workspace = [n for n in self._workspace if counts.get(n, 0) > 0]

        self._populate_left_list()
        self._rebuild_right_panel()

    def _on_clear(self):
        """Remove all products from the workspace."""
        self._workspace.clear()
        self._checkboxes.clear()
        self._group_vars.clear()
        self._populate_left_list()
        self._rebuild_right_panel()

    def _on_revert(self):
        """Revert selected purchases to their original product names."""
        selected_ids = [iid for iid, v in self._checkboxes.items() if v.get()]
        if not selected_ids:
            return

        unsplit_product(selected_ids)

        # Refresh workspace — remove empty, add new names that appeared
        counts = get_all_product_counts()
        self._workspace = [n for n in self._workspace if counts.get(n, 0) > 0]

        self._populate_left_list()
        self._rebuild_right_panel()

    def _ask_name(self, title: str, prompt: str, default: str = "") -> str | None:
        """Show a small modal dialog with a pre-filled entry. Returns name or None."""
        dlg = ctk.CTkToplevel(self)
        dlg.title(title)
        dlg.geometry("400x150")
        dlg.resizable(False, False)
        dlg.grab_set()

        result: list[str | None] = [None]

        ctk.CTkLabel(dlg, text=prompt, font=("", 13)).pack(padx=20, pady=(20, 8))

        entry = ctk.CTkEntry(dlg, width=340)
        entry.pack(padx=20)
        if default:
            entry.insert(0, default)
            entry.select_range(0, "end")
        entry.focus_set()

        def on_ok(*_a):
            result[0] = entry.get().strip() or None
            dlg.destroy()

        def on_cancel():
            dlg.destroy()

        entry.bind("<Return>", on_ok)
        entry.bind("<Escape>", lambda _: on_cancel())

        btn_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_frame.pack(pady=(12, 0))
        ctk.CTkButton(btn_frame, text="OK", width=100, command=on_ok).pack(side="left", padx=5)
        ctk.CTkButton(
            btn_frame, text=self.i18n.t("settings.no"), width=100,
            fg_color="transparent", border_width=1, command=on_cancel,
        ).pack(side="left", padx=5)

        dlg.wait_window()
        return result[0]

    # ── Helpers ──

    def _row_enter(self, labels):
        for lbl in labels:
            lbl.configure(fg_color=_ROW_HOVER)

    def _row_leave(self, labels, base_bg):
        for lbl in labels:
            lbl.configure(fg_color=base_bg)

    def _update_texts(self):
        """Refresh on language change."""
        self._left_search.configure(
            placeholder_text=self.i18n.t("manage.search_products")
        )
        self._left_hint.configure(text=self.i18n.t("manage.dblclick_add"))
        self._merge_btn.configure(text=self.i18n.t("manage.merge_selected"))
        self._split_btn.configure(text=self.i18n.t("manage.split_selected"))
        self._revert_btn.configure(text=self.i18n.t("manage.revert_selected"))
        self._clear_btn.configure(text=self.i18n.t("manage.clear_workspace"))
        self._populate_left_list()
        self._rebuild_right_panel()

    def refresh(self):
        self._populate_left_list()
        self._rebuild_right_panel()

    def destroy(self):
        self.i18n.remove_observer(self._update_texts)
        super().destroy()
