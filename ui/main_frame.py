"""Main application frame with tabs."""

import customtkinter as ctk

from config import get_refresh_token, load_config, save_config
from db import get_last_receipt_date, get_receipt_count, init_db
from i18n import I18n
from lidl_api.client import LidlClient, TokenExpiredError
from sync import sync_receipts
from utils import format_date, format_datetime, run_in_background


class MainFrame(ctk.CTkFrame):
    def __init__(self, parent, on_logout):
        super().__init__(parent)
        self.i18n = I18n()
        self._on_logout = on_logout
        self._client: LidlClient | None = None

        init_db()

        self.grid_columnconfigure(0, weight=1)

        # Header bar
        header = ctk.CTkFrame(self, height=50)
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 0))
        header.grid_columnconfigure(1, weight=1)

        self.sync_btn = ctk.CTkButton(
            header, text=self.i18n.t("sync.button"), command=self._do_sync, width=140
        )
        self.sync_btn.grid(row=0, column=0, padx=10, pady=8)

        self.sync_label = ctk.CTkLabel(header, text=self._sync_status_text(), font=("", 12))
        self.sync_label.grid(row=0, column=1, padx=10, sticky="w")

        self.sync_progress = ctk.CTkProgressBar(header, width=200)
        self.sync_progress.grid(row=0, column=2, padx=10, pady=8)
        self.sync_progress.set(0)
        self.sync_progress.grid_remove()

        # Navigation
        self._tab_keys = ["receipts", "products", "manage", "settings"]
        tab_labels = [self.i18n.t(f"tabs.{k}") for k in self._tab_keys]

        self.nav = ctk.CTkSegmentedButton(
            self, values=tab_labels, command=self._on_tab_change,
            font=("", 14), height=36,
        )
        self.nav.grid(row=1, column=0, sticky="ew", padx=10, pady=(10, 0))
        self.nav.set(tab_labels[0])

        # Content area
        self._content = ctk.CTkFrame(self, fg_color="transparent")
        self._content.grid(row=2, column=0, sticky="nsew", padx=10, pady=(5, 10))
        self._content.grid_columnconfigure(0, weight=1)
        self._content.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        # Populate tabs (lazy imports to avoid circular deps)
        from ui.manage_tab import ManageTab
        from ui.products_tab import ProductsTab
        from ui.receipts_tab import ReceiptsTab
        from ui.settings_tab import SettingsTab
        self.receipts_tab = ReceiptsTab(self._content)
        self.products_tab = ProductsTab(self._content)
        self.manage_tab = ManageTab(self._content)
        self.settings_tab = SettingsTab(
            self._content,
            on_sync=self._do_sync,
            on_logout=self._handle_logout,
            on_discount_change=self._on_discount_change,
        )

        self._tabs = {
            "receipts": self.receipts_tab,
            "products": self.products_tab,
            "manage": self.manage_tab,
            "settings": self.settings_tab,
        }
        self._current_tab = "receipts"
        self.receipts_tab.grid(row=0, column=0, sticky="nsew")

        self.i18n.on_language_change(self._on_language_change)

    def _on_tab_change(self, label: str):
        # Find key by matching translated label
        for key in self._tab_keys:
            if self.i18n.t(f"tabs.{key}") == label:
                break
        else:
            return

        if key == self._current_tab:
            return

        self._tabs[self._current_tab].grid_remove()
        self._tabs[key].grid(row=0, column=0, sticky="nsew")
        self._current_tab = key

    def _get_client(self) -> LidlClient:
        token = get_refresh_token()
        if not token:
            raise TokenExpiredError("No refresh token")
        if self._client is None or self._client.refresh_token != token:
            self._client = LidlClient(token)
        return self._client

    def _sync_status_text(self) -> str:
        last = load_config().get("last_sync")
        if last:
            return self.i18n.t("sync.last_sync").replace("{date}", format_datetime(last, self.i18n.lang))
        # No sync timestamp, but we may already have data
        count = get_receipt_count()
        if count > 0:
            last_date = get_last_receipt_date()
            if last_date:
                date_str = format_date(last_date, self.i18n.lang)
                return (self.i18n.t("sync.has_data")
                        .replace("{count}", str(count))
                        .replace("{date}", date_str))
        return self.i18n.t("sync.never")

    def _do_sync(self):
        self.sync_btn.configure(state="disabled", text=self.i18n.t("sync.syncing"))
        self.sync_progress.grid()
        self.sync_progress.set(0)

        def task():
            client = self._get_client()

            def progress_cb(current, total):
                if total > 0:
                    self.after(0, lambda: self.sync_progress.set(current / total))

            count = sync_receipts(client, progress_cb)
            # Update refresh token if it was rotated
            from config import save_refresh_token
            save_refresh_token(client.refresh_token)
            return count

        def on_success(count):
            from datetime import datetime, timezone
            save_config({"last_sync": datetime.now(timezone.utc).isoformat()})

            self.sync_progress.grid_remove()
            self.sync_btn.configure(state="normal", text=self.i18n.t("sync.button"))
            self.sync_label.configure(text=self._sync_status_text())

            if count > 0:
                msg = self.i18n.t("sync.done").replace("{count}", str(count))
            else:
                msg = self.i18n.t("sync.up_to_date")

            self.sync_label.configure(text=msg)
            self.receipts_tab.refresh()
            self.products_tab.refresh()

        def on_error(err):
            self.sync_progress.grid_remove()
            self.sync_btn.configure(state="normal", text=self.i18n.t("sync.button"))

            if isinstance(err, TokenExpiredError):
                self._handle_logout()
                return

            msg = self.i18n.t("sync.error").replace("{error}", str(err))
            self.sync_label.configure(text=msg)

        run_in_background(task, on_success, on_error, self)

    def _handle_logout(self):
        from config import clear_refresh_token
        clear_refresh_token()
        if self._client:
            self._client.close()
            self._client = None
        self._on_logout()

    def _on_language_change(self):
        self.sync_btn.configure(text=self.i18n.t("sync.button"))
        self.sync_label.configure(text=self._sync_status_text())
        # Update nav labels
        new_labels = [self.i18n.t(f"tabs.{k}") for k in self._tab_keys]
        self.nav.configure(values=new_labels)
        self.nav.set(self.i18n.t(f"tabs.{self._current_tab}"))

    def _on_discount_change(self):
        """Refresh tabs when discount mode is toggled."""
        self.receipts_tab.refresh()
        self.products_tab.refresh()

    def destroy(self):
        self.i18n.remove_observer(self._on_language_change)
        if self._client:
            self._client.close()
            self._client = None
        super().destroy()
