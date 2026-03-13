"""Settings tab: language, sync, export, logout."""

import os
from tkinter import filedialog, messagebox

import customtkinter as ctk

from config import APP_VERSION, get_discount_mode, load_config, set_discount_mode
from db import export_csv
from i18n import I18n, SUPPORTED_LANGUAGES
from utils import format_datetime


class SettingsTab(ctk.CTkFrame):
    def __init__(self, parent, on_sync, on_logout, on_discount_change=None):
        super().__init__(parent, fg_color="transparent")
        self.i18n = I18n()
        self._on_sync = on_sync
        self._on_logout = on_logout
        self._on_discount_change = on_discount_change

        self.grid_columnconfigure(0, weight=1)

        row = 0

        # Title
        self.title_label = ctk.CTkLabel(
            self, text=self.i18n.t("settings.title"), font=("", 22, "bold")
        )
        self.title_label.grid(row=row, column=0, sticky="w", padx=20, pady=(15, 20))
        row += 1

        # Language
        self.lang_label = ctk.CTkLabel(self, text=self.i18n.t("settings.language"), font=("", 14))
        self.lang_label.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 5))
        row += 1

        lang_names = list(SUPPORTED_LANGUAGES.values())
        current_lang_name = SUPPORTED_LANGUAGES.get(self.i18n.lang, "English")
        self.lang_var = ctk.StringVar(value=current_lang_name)

        self.lang_menu = ctk.CTkOptionMenu(
            self, variable=self.lang_var, values=lang_names,
            command=self._on_lang_change, width=200
        )
        self.lang_menu.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 20))
        row += 1

        # Separator
        ctk.CTkFrame(self, height=2, fg_color="gray30").grid(
            row=row, column=0, sticky="ew", padx=20, pady=5
        )
        row += 1

        # Discount mode
        self.discount_label = ctk.CTkLabel(
            self, text=self.i18n.t("settings.discount_mode"), font=("", 14)
        )
        self.discount_label.grid(row=row, column=0, sticky="w", padx=20, pady=(10, 0))
        row += 1

        self.discount_hint = ctk.CTkLabel(
            self, text=self.i18n.t("settings.discount_hint"),
            font=("", 11), text_color="gray", wraplength=400, anchor="w", justify="left",
        )
        self.discount_hint.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 5))
        row += 1

        self.discount_var = ctk.StringVar(value="on" if get_discount_mode() else "off")
        self.discount_switch = ctk.CTkSwitch(
            self, text="", variable=self.discount_var,
            onvalue="on", offvalue="off",
            command=self._on_discount_toggle,
        )
        self.discount_switch.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 20))
        row += 1

        # Separator
        ctk.CTkFrame(self, height=2, fg_color="gray30").grid(
            row=row, column=0, sticky="ew", padx=20, pady=5
        )
        row += 1

        # Sync section
        self.sync_label = ctk.CTkLabel(
            self, text=self.i18n.t("settings.sync_section"), font=("", 14)
        )
        self.sync_label.grid(row=row, column=0, sticky="w", padx=20, pady=(10, 5))
        row += 1

        last_sync = load_config().get("last_sync")
        if last_sync:
            sync_text = self.i18n.t("sync.last_sync").replace("{date}", format_datetime(last_sync, self.i18n.lang))
        else:
            sync_text = self.i18n.t("sync.never")

        self.last_sync_label = ctk.CTkLabel(self, text=sync_text, font=("", 12), text_color="gray")
        self.last_sync_label.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 5))
        row += 1

        self.sync_btn = ctk.CTkButton(
            self, text=self.i18n.t("sync.button"), command=self._on_sync, width=200
        )
        self.sync_btn.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 20))
        row += 1

        # Separator
        ctk.CTkFrame(self, height=2, fg_color="gray30").grid(
            row=row, column=0, sticky="ew", padx=20, pady=5
        )
        row += 1

        # Export
        self.export_btn = ctk.CTkButton(
            self, text=self.i18n.t("settings.export_csv"),
            command=self._do_export, width=200,
        )
        self.export_btn.grid(row=row, column=0, sticky="w", padx=20, pady=(10, 5))
        row += 1

        self.export_status = ctk.CTkLabel(self, text="", font=("", 12), text_color="gray")
        self.export_status.grid(row=row, column=0, sticky="w", padx=20, pady=(0, 20))
        row += 1

        # Separator
        ctk.CTkFrame(self, height=2, fg_color="gray30").grid(
            row=row, column=0, sticky="ew", padx=20, pady=5
        )
        row += 1

        # Logout
        self.logout_btn = ctk.CTkButton(
            self, text=self.i18n.t("settings.logout"),
            command=self._do_logout, width=200,
            fg_color="#8B0000", hover_color="#A52A2A",
        )
        self.logout_btn.grid(row=row, column=0, sticky="w", padx=20, pady=(10, 5))
        row += 1

        # Delete all data
        self.delete_btn = ctk.CTkButton(
            self, text=self.i18n.t("settings.delete_data"),
            command=self._do_delete_data, width=200,
            fg_color="#8B0000", hover_color="#A52A2A",
        )
        self.delete_btn.grid(row=row, column=0, sticky="w", padx=20, pady=(5, 5))
        row += 1

        # Version
        version_text = self.i18n.t("settings.version").replace("{version}", APP_VERSION)
        self.version_label = ctk.CTkLabel(
            self, text=version_text, font=("", 11), text_color="gray40"
        )
        self.version_label.grid(row=row, column=0, sticky="w", padx=20, pady=(20, 10))

        self.i18n.on_language_change(self._update_texts)

    def _on_discount_toggle(self):
        enabled = self.discount_var.get() == "on"
        set_discount_mode(enabled)
        if self._on_discount_change:
            self._on_discount_change()

    def _on_lang_change(self, name: str):
        code = next((k for k, v in SUPPORTED_LANGUAGES.items() if v == name), "en")
        self.i18n.set_language(code)

    def _do_export(self):
        filepath = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="receipts_export.csv",
        )
        if not filepath:
            return
        try:
            count = export_csv(filepath)
            msg = self.i18n.t("settings.export_done").replace("{path}", os.path.basename(filepath))
            self.export_status.configure(text=f"{msg} ({count} rows)")
        except Exception as e:
            self.export_status.configure(text=str(e))

    def _do_logout(self):
        result = messagebox.askyesno(
            self.i18n.t("settings.logout"),
            self.i18n.t("settings.logout_confirm"),
        )
        if result:
            from config import clear_refresh_token
            clear_refresh_token()
            self._on_logout()

    def _do_delete_data(self):
        result = messagebox.askyesno(
            self.i18n.t("settings.delete_data"),
            self.i18n.t("settings.delete_confirm"),
        )
        if result:
            import os
            from config import clear_refresh_token, db_path
            clear_refresh_token()
            path = db_path()
            if os.path.exists(path):
                os.remove(path)
            self._on_logout()

    def _update_texts(self):
        self.title_label.configure(text=self.i18n.t("settings.title"))
        self.lang_label.configure(text=self.i18n.t("settings.language"))
        self.discount_label.configure(text=self.i18n.t("settings.discount_mode"))
        self.discount_hint.configure(text=self.i18n.t("settings.discount_hint"))
        self.sync_label.configure(text=self.i18n.t("settings.sync_section"))
        self.sync_btn.configure(text=self.i18n.t("sync.button"))
        self.export_btn.configure(text=self.i18n.t("settings.export_csv"))
        self.logout_btn.configure(text=self.i18n.t("settings.logout"))
        self.delete_btn.configure(text=self.i18n.t("settings.delete_data"))
        self.version_label.configure(
            text=self.i18n.t("settings.version").replace("{version}", APP_VERSION)
        )

    def destroy(self):
        self.i18n.remove_observer(self._update_texts)
        super().destroy()
