import threading
from datetime import datetime
from typing import Any, Callable


def parse_price(value: str | float | int | None) -> float:
    """Parse locale-formatted price string to float. '2,19' -> 2.19"""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return 0.0
    # Handle European format: "1.234,56" -> "1234.56"
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return 0.0


def format_date(iso_str: str, lang: str = "en") -> str:
    """Format ISO date string for display."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return iso_str or ""
    if lang == "de":
        return dt.strftime("%d.%m.%Y")
    elif lang == "ru":
        return dt.strftime("%d.%m.%Y")
    return dt.strftime("%Y-%m-%d")


def format_datetime(iso_str: str, lang: str = "en") -> str:
    """Format ISO datetime string for display."""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return iso_str or ""
    if lang == "de":
        return dt.strftime("%d.%m.%Y %H:%M")
    elif lang == "ru":
        return dt.strftime("%d.%m.%Y %H:%M")
    return dt.strftime("%Y-%m-%d %H:%M")


def run_in_background(
    task_fn: Callable[[], Any],
    on_success: Callable[[Any], None],
    on_error: Callable[[Exception], None],
    master_widget,
) -> None:
    """Run task_fn in a background thread, dispatch result to main thread via after()."""
    result_holder: dict = {}

    def worker():
        try:
            result_holder["value"] = task_fn()
            result_holder["ok"] = True
        except Exception as e:
            result_holder["error"] = e
            result_holder["ok"] = False

    def poll():
        if thread.is_alive():
            master_widget.after(100, poll)
            return
        if result_holder.get("ok"):
            on_success(result_holder.get("value"))
        else:
            on_error(result_holder.get("error", RuntimeError("Unknown error")))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    master_widget.after(100, poll)
