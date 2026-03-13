import customtkinter as ctk

from config import APP_VERSION, get_refresh_token
from i18n import I18n


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.i18n = I18n()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title(self.i18n.t("app.title"))
        self.geometry("1000x700")
        self.minsize(800, 550)

        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self._login_frame = None
        self._main_frame = None

        self.i18n.on_language_change(self._on_language_change)

        if get_refresh_token():
            self.show_main()
        else:
            self.show_login()

    def show_login(self) -> None:
        if self._main_frame is not None:
            self._main_frame.grid_forget()
            self._main_frame.destroy()
            self._main_frame = None

        from ui.login_frame import LoginFrame

        self._login_frame = LoginFrame(self, on_login_success=self.show_main)
        self._login_frame.grid(row=0, column=0, sticky="nsew")

    def show_main(self) -> None:
        if self._login_frame is not None:
            self._login_frame.grid_forget()
            self._login_frame.destroy()
            self._login_frame = None

        from ui.main_frame import MainFrame

        self._main_frame = MainFrame(self, on_logout=self.show_login)
        self._main_frame.grid(row=0, column=0, sticky="nsew")

    def _on_language_change(self) -> None:
        self.title(self.i18n.t("app.title"))
