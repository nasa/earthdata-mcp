"""TimeSeriesSpec -> Prefab card with an interactive line chart.

The chart is a Prefab ``LineChart`` (Recharts in the host), so hover tooltips,
a clickable legend and responsive sizing come from the renderer; no extra CDN
assets or CSP domains are needed.
"""

from __future__ import annotations

from datetime import UTC, datetime, time

from prefab_ui.components.card import (
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
)
from prefab_ui.components.charts import ChartSeries, LineChart
from prefab_ui.components.markdown import Markdown

from util.visualization.specs import TimeSeriesSpec

TIME_KEY = "time"
# Above this many rows, per-point dots clutter the line.
_MAX_ROWS_WITH_DOTS = 60


def _to_utc(t: datetime) -> datetime:
    return t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)


def series_key(index: int) -> str:
    """Stable data key for the Nth series (names may contain any characters)."""
    return f"s{index}"


def time_series_rows(spec: TimeSeriesSpec) -> list[dict]:
    """Merge every series onto one time axis, sorted by time.

    Returns rows like ``{"time": "2023-07-01", "s0": 1.2, "s1": None}``. A series
    with no point at a given time gets None there, so the line shows a gap
    instead of an invented value. Duplicate times within a series keep the last.
    """
    by_time: dict[datetime, dict[str, float | None]] = {}
    for i, series in enumerate(spec.series):
        key = series_key(i)
        for t, value in series.points:
            by_time.setdefault(_to_utc(t), {})[key] = value

    times = sorted(by_time)
    date_only = all(t.time() == time(0) for t in times)
    fmt = "%Y-%m-%d" if date_only else "%Y-%m-%d %H:%M"
    keys = [series_key(i) for i in range(len(spec.series))]
    return [{TIME_KEY: t.strftime(fmt), **{k: by_time[t].get(k) for k in keys}} for t in times]


def time_series_card(spec: TimeSeriesSpec, extra_notes: list[str] | None = None) -> Card:
    """Prefab card: title, interactive line chart, and optional notes."""
    rows = time_series_rows(spec)
    header = [CardTitle(spec.title)]
    if spec.subtitle:
        header.append(CardDescription(spec.subtitle))

    chart = LineChart(
        data=rows,
        series=[
            ChartSeries(data_key=series_key(i), label=s.name, color=s.color)
            for i, s in enumerate(spec.series)
        ],
        x_axis=TIME_KEY,
        height=spec.height,
        curve=spec.curve,
        show_dots=len(rows) <= _MAX_ROWS_WITH_DOTS,
        show_legend=True,
        show_tooltip=True,
    )

    content: list = [chart]
    notes = [*spec.notes, *(extra_notes or [])]
    if notes:
        content.append(Markdown(content="\n".join(f"> {n}" for n in notes)))

    return Card(
        children=[
            CardHeader(children=header),
            CardContent(children=content),
        ]
    )
