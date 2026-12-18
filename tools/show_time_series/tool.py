"""Tool: render an interactive time-series line chart from caller-supplied values."""

import json
from statistics import fmean

from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from prefab_ui import PrefabApp

from models.tools.show_time_series import (
    CollectionConceptIdParam,
    CurveParam,
    SeriesParam,
    SubtitleParam,
    TimeSeries,
    TitleParam,
)
from util.visualization import SeriesSpec, TimeSeriesSpec, time_series_card


def _summary(series: TimeSeries) -> dict:
    """Per-series stats the model can quote back without re-reading every point."""
    ordered = sorted(series.points, key=lambda p: p.time)
    values = [p.value for p in ordered if p.value is not None]
    summary = {
        "name": series.name,
        "points": len(ordered),
        "missing": len(ordered) - len(values),
        "start": ordered[0].time.isoformat(),
        "end": ordered[-1].time.isoformat(),
    }
    if values:
        summary |= {"min": min(values), "max": max(values), "mean": round(fmean(values), 6)}
    return summary


def show_time_series(
    title: TitleParam,
    series: SeriesParam,
    subtitle: SubtitleParam = None,
    collection_concept_id: CollectionConceptIdParam = None,
    curve: CurveParam = "linear",
) -> ToolResult:
    """Show an interactive time-series line chart.

    The chart supports hover tooltips and toggling series from the legend in
    MCP Apps hosts. The text content carries per-series summary stats for
    clients that don't render apps.
    """
    notes = [f"Source collection: {collection_concept_id}"] if collection_concept_id else []
    spec = TimeSeriesSpec(
        title=title,
        subtitle=subtitle,
        curve=curve,
        notes=notes,
        series=[
            SeriesSpec(
                name=s.name,
                color=s.color,
                points=[(p.time, p.value) for p in s.points],
            )
            for s in series
        ],
    )

    text = {
        "message": f"Rendered interactive time-series chart '{title}'.",
        "collection_concept_id": collection_concept_id,
        "series": [_summary(s) for s in series],
    }
    return ToolResult(
        content=[TextContent(type="text", text=json.dumps(text))],
        structured_content=PrefabApp(title=title, view=time_series_card(spec)),
    )
