import json
import os
import sys

APP_NAME = "ReceiptTracker"
APP_VERSION = "1.0.0"


def get_data_dir() -> str:
    """Return %APPDATA%/ReceiptTracker/, creating it if needed."""
    base = os.getenv("APPDATA", os.path.expanduser("~"))
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def get_resource_path(relative: str) -> str:
    """Resolve path to bundled resource (works with PyInstaller)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


def db_path() -> str:
    return os.path.join(get_data_dir(), "receipts.db")


def _config_path() -> str:
    return os.path.join(get_data_dir(), "config.json")


def load_config() -> dict:
    path = _config_path()
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_config(updates: dict) -> None:
    cfg = load_config()
    cfg.update(updates)
    with open(_config_path(), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def get_refresh_token() -> str | None:
    return load_config().get("refresh_token")


def save_refresh_token(token: str) -> None:
    save_config({"refresh_token": token})


def get_discount_mode() -> bool:
    """Return True if discounts should be accounted for in price calculations."""
    return load_config().get("discount_mode", True)


def set_discount_mode(enabled: bool) -> None:
    save_config({"discount_mode": enabled})


def clear_refresh_token() -> None:
    cfg = load_config()
    cfg.pop("refresh_token", None)
    with open(_config_path(), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
