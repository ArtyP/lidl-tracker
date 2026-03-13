"""Matplotlib chart builders with dark theme support."""

import matplotlib.dates as mdates
from datetime import datetime
from matplotlib.figure import Figure

# Dark theme colors matching customtkinter
BG_COLOR = "#2b2b2b"
FG_COLOR = "#DCE4EE"
ACCENT_COLOR = "#1F6AA5"
GRID_COLOR = "#3d3d3d"
LINE_COLORS = [
    "#1F6AA5", "#2E8B57", "#CD853F", "#8B668B",
    "#4682B4", "#6B8E23", "#CD5C5C", "#708090",
    "#DAA520", "#20B2AA",
]


def apply_dark_theme(fig: Figure, ax) -> None:
    """Apply dark theme to matplotlib figure and axes."""
    fig.patch.set_facecolor(BG_COLOR)
    ax.set_facecolor(BG_COLOR)
    ax.tick_params(colors=FG_COLOR, labelsize=9)
    ax.xaxis.label.set_color(FG_COLOR)
    ax.yaxis.label.set_color(FG_COLOR)
    ax.title.set_color(FG_COLOR)
    for spine in ax.spines.values():
        spine.set_color(GRID_COLOR)
    ax.grid(True, color=GRID_COLOR, alpha=0.5, linewidth=0.5)


DISCOUNT_COLOR = "#2ea043"


def create_monthly_chart(data: list[dict], fig: Figure, show_discounts: bool = False) -> None:
    """
    Create monthly spending bar chart with optional stacked discount bars.
    data: list of {"month": "2024-01", "total": 123.45, "saved": 0.0}
    When show_discounts=True and "saved" > 0, shows stacked bar.
    """
    fig.clear()
    ax = fig.add_subplot(111)
    apply_dark_theme(fig, ax)

    if not data:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", color=FG_COLOR, fontsize=14)
        return

    months = [d["month"] for d in data]
    totals = [d["total"] for d in data]
    saved = [d.get("saved", 0) or 0 for d in data]
    has_discounts = show_discounts and any(s > 0 for s in saved)

    # Abbreviate labels
    labels = [m[2:] for m in months]  # "24-01" instead of "2024-01"

    # Adjust font size for many bars
    font_size = 8 if len(months) <= 30 else 6 if len(months) <= 50 else 5

    x = range(len(months))
    bars = ax.bar(x, totals, color=ACCENT_COLOR, width=0.7, label="Paid")

    if has_discounts:
        ax.bar(x, saved, bottom=totals, color=DISCOUNT_COLOR, width=0.7, alpha=0.8, label="Saved")

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=font_size)
    ax.set_ylabel("EUR")

    # Add value labels on bars (skip if too many)
    if len(months) <= 36:
        for bar, val in zip(bars, totals):
            ax.text(
                bar.get_x() + bar.get_width() / 2, bar.get_height() + 1,
                f"{val:.0f}", ha="center", va="bottom", color=FG_COLOR, fontsize=7,
            )

    if has_discounts:
        ax.legend(fontsize=8, loc="upper left", framealpha=0.8,
                  facecolor=BG_COLOR, edgecolor=GRID_COLOR, labelcolor=FG_COLOR)

    fig.tight_layout()


def _parse_chart_date(key: str) -> datetime | None:
    """Parse date key in various formats: 2024-01-15, 2024-W03, 2024-01."""
    for fmt in ("%Y-%m-%d", "%Y-%m"):
        try:
            return datetime.strptime(key, fmt)
        except ValueError:
            continue
    # ISO week: "2024-W03"
    if "-W" in key:
        try:
            year, week = key.split("-W")
            return datetime.strptime(f"{year} {int(week)} 1", "%G %V %u")
        except (ValueError, IndexError):
            pass
    return None


def create_price_trend_chart(
    data: dict[str, list[dict]],
    fig: Figure,
    color_map: dict[str, str] | None = None,
) -> dict[str, str]:
    """
    Create price trend line chart.
    data: {item_name: [{"month": "<date_key>", "price": 1.23}, ...], ...}
    date_key can be: "2024-01-15" (day), "2024-W03" (week), "2024-01" (month).
    """
    fig.clear()
    ax = fig.add_subplot(111)
    apply_dark_theme(fig, ax)

    if color_map is None:
        color_map = {}

    if not data:
        ax.text(0.5, 0.5, "No data", ha="center", va="center", color=FG_COLOR, fontsize=14)
        return color_map

    fallback_idx = 0
    for name, prices in data.items():
        dates = []
        values = []
        for p in prices:
            dt = _parse_chart_date(p["month"])
            if dt is not None:
                dates.append(dt)
                values.append(p["price"])

        if not dates:
            continue

        if name in color_map:
            color = color_map[name]
        else:
            color = LINE_COLORS[fallback_idx % len(LINE_COLORS)]
            color_map[name] = color
            fallback_idx += 1
        ax.plot(dates, values, marker="o", markersize=4, label=name,
                color=color, linewidth=1.5, alpha=0.9)

    ax.set_ylabel("EUR")
    ax.legend(fontsize=8, loc="upper left", framealpha=0.8,
              facecolor=BG_COLOR, edgecolor=GRID_COLOR, labelcolor=FG_COLOR)

    # Format x-axis as dates — auto-pick locator
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator())
    fig.autofmt_xdate(rotation=45, ha="right")

    fig.tight_layout()

    return color_map


def setup_price_hover(fig: Figure, canvas) -> None:
    """Add hover tooltip showing price at data points on the chart."""
    axes = fig.get_axes()
    if not axes:
        return
    ax = axes[0]

    annot = ax.annotate(
        "", xy=(0, 0), xytext=(10, 15),
        textcoords="offset points",
        fontsize=9,
        color=FG_COLOR,
        bbox=dict(boxstyle="round,pad=0.4", fc="#1a1a1a", ec=GRID_COLOR, alpha=0.95),
        arrowprops=dict(arrowstyle="-", color=GRID_COLOR, lw=0.8),
    )
    annot.set_visible(False)

    def on_move(event):
        if event.inaxes != ax:
            if annot.get_visible():
                annot.set_visible(False)
                canvas.draw_idle()
            return

        found = False
        for line in ax.get_lines():
            cont, ind = line.contains(event)
            if cont:
                idx = ind["ind"][0]
                x = line.get_xdata()[idx]
                y = line.get_ydata()[idx]
                label = line.get_label()
                # Format date (date only, no time)
                try:
                    dt = x if hasattr(x, "strftime") else mdates.num2date(x)
                    date_str = dt.strftime("%d.%m.%Y")
                except Exception:
                    date_str = str(x)[:10]

                # Adaptive offset: flip tooltip when near edges
                xlim = ax.get_xlim()
                ylim = ax.get_ylim()
                xnum = mdates.date2num(x) if not isinstance(x, (int, float)) else float(x)
                xfrac = (xnum - xlim[0]) / (xlim[1] - xlim[0]) if xlim[1] != xlim[0] else 0.5
                yfrac = (float(y) - ylim[0]) / (ylim[1] - ylim[0]) if ylim[1] != ylim[0] else 0.5
                ox = -80 if xfrac > 0.75 else 10
                oy = -30 if yfrac > 0.75 else 15
                annot.set_position((ox, oy))

                annot.xy = (x, y)
                annot.set_text(f"{label}\n{date_str}: {y:.2f} €")
                annot.set_visible(True)
                found = True
                break

        if not found and annot.get_visible():
            annot.set_visible(False)

        canvas.draw_idle()

    fig._hover_cid = fig.canvas.mpl_connect("motion_notify_event", on_move)
