import json
import os
from typing import Callable

from config import get_resource_path, load_config, save_config

SUPPORTED_LANGUAGES = {"en": "English", "de": "Deutsch", "ru": "Русский"}


class I18n:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._strings: dict = {}
        self._observers: list[Callable] = []
        self._lang = load_config().get("language", "en")
        self._load(self._lang)

    def _load(self, lang: str) -> None:
        path = get_resource_path(os.path.join("locales", f"{lang}.json"))
        with open(path, "r", encoding="utf-8") as f:
            self._strings = json.load(f)

    @property
    def lang(self) -> str:
        return self._lang

    def set_language(self, lang: str) -> None:
        if lang == self._lang:
            return
        self._lang = lang
        self._load(lang)
        save_config({"language": lang})
        for cb in self._observers:
            cb()

    def t(self, key: str) -> str:
        """Translate key like 'login.title' using dot-notation lookup."""
        parts = key.split(".")
        val = self._strings
        for p in parts:
            if isinstance(val, dict):
                val = val.get(p, None)
            else:
                return key
        return val if isinstance(val, str) else key

    def has_key(self, key: str) -> bool:
        """Check if a translation key exists."""
        return self.t(key) != key

    def on_language_change(self, callback: Callable) -> None:
        self._observers.append(callback)

    def remove_observer(self, callback: Callable) -> None:
        self._observers = [cb for cb in self._observers if cb is not callback]
