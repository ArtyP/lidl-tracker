"""Login screen for Lidl Plus authentication."""

import customtkinter as ctk

from config import save_refresh_token
from i18n import I18n
from lidl_api.auth import AuthError, BrowserNotFoundError, login
from utils import run_in_background


class LoginFrame(ctk.CTkFrame):
    def __init__(self, parent, on_login_success):
        super().__init__(parent)
        self.i18n = I18n()
        self._on_login_success = on_login_success

        self.grid_columnconfigure(0, weight=1)

        # Center container
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.grid(row=0, column=0, pady=120)
        container.grid_columnconfigure(0, weight=1)

        self.title_label = ctk.CTkLabel(
            container, text=self.i18n.t("login.title"), font=("", 24, "bold")
        )
        self.title_label.grid(row=0, column=0, padx=40, pady=(0, 10))

        self.hint_label = ctk.CTkLabel(
            container,
            text=self.i18n.t("login.hint"),
            font=("", 13),
            text_color="gray",
            wraplength=350,
        )
        self.hint_label.grid(row=1, column=0, padx=40, pady=(0, 25))

        self.login_btn = ctk.CTkButton(
            container,
            text=self.i18n.t("login.login_button"),
            command=self._do_login,
            width=300,
            height=45,
            font=("", 15),
        )
        self.login_btn.grid(row=2, column=0, padx=40, pady=(0, 15))

        self.progress = ctk.CTkProgressBar(container, width=300)
        self.progress.grid(row=3, column=0, padx=40, pady=(0, 10))
        self.progress.set(0)
        self.progress.grid_remove()

        self.status_label = ctk.CTkLabel(
            container, text="", font=("", 12), text_color="gray", wraplength=350
        )
        self.status_label.grid(row=4, column=0, padx=40)

        self.error_label = ctk.CTkLabel(
            container, text="", text_color="#FF6B6B", wraplength=350
        )
        self.error_label.grid(row=5, column=0, padx=40, pady=(5, 0))

        self.i18n.on_language_change(self._update_texts)

    def _update_texts(self):
        self.title_label.configure(text=self.i18n.t("login.title"))
        self.hint_label.configure(text=self.i18n.t("login.hint"))
        self.login_btn.configure(text=self.i18n.t("login.login_button"))

    def _do_login(self):
        self.error_label.configure(text="")
        self.status_label.configure(text=self.i18n.t("login.waiting_browser"))
        self.login_btn.configure(state="disabled", text=self.i18n.t("login.logging_in"))
        self.progress.grid()
        self.progress.configure(mode="indeterminate")
        self.progress.start()

        def task():
            return login()

        def on_success(refresh_token):
            self.progress.stop()
            self.progress.grid_remove()
            self.status_label.configure(text="")
            save_refresh_token(refresh_token)
            self._on_login_success()

        def on_error(err):
            self.progress.stop()
            self.progress.grid_remove()
            self.status_label.configure(text="")
            self.login_btn.configure(state="normal", text=self.i18n.t("login.login_button"))

            if isinstance(err, BrowserNotFoundError):
                msg = self.i18n.t("login.error_browser")
            elif isinstance(err, AuthError):
                msg = str(err)
            else:
                msg = self.i18n.t("login.error_unknown").replace("{error}", str(err))

            self.error_label.configure(text=msg)

        run_in_background(task, on_success, on_error, self)

    def destroy(self):
        self.i18n.remove_observer(self._update_texts)
        super().destroy()
