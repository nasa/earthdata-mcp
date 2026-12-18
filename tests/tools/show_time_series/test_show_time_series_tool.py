"""Tests for the show_time_series tool."""

import json
from datetime import datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from models.tools.show_time_series import MAX_SERIES, SeriesParam, TimeSeries
from tools.show_time_series.tool import show_time_series


def _series(name="Precip", points=None, **kw):
    """Build a TimeSeries with two monthly points by default."""
    points = points or [
        {"time": "2023-01-01", "value": 1.0},
        {"time": "2023-02-01", "value": 3.0},
    ]
    return TimeSeries(name=name, points=points, **kw)


def _find(node, type_name):
    """Depth-first search for the first serialized component with this type."""
    stack = [node]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if cur.get("type") == type_name:
                return cur
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def test_returns_prefab_line_chart():
    """structured_content must be a serialized PrefabApp containing a LineChart."""
    result = show_time_series(title="T", series=[_series()])
    assert "$prefab" in result.structured_content
    chart = _find(result.structured_content, "LineChart")
    assert chart is not None
    assert chart["xAxis"] == "time"
    assert chart["showTooltip"] is True
    assert chart["data"] == [
        {"time": "2023-01-01", "s0": 1.0},
        {"time": "2023-02-01", "s0": 3.0},
    ]
    assert chart["series"][0]["label"] == "Precip"


def test_text_summary_stats():
    """Text content carries per-series stats for non-app clients."""
    pts = [
        {"time": "2023-03-01", "value": None},
        {"time": "2023-01-01", "value": 1.0},
        {"time": "2023-02-01", "value": 3.0},
    ]
    result = show_time_series(
        title="T", series=[_series(points=pts)], collection_concept_id="C123-PROV"
    )
    text = json.loads(result.content[0].text)
    assert text["collection_concept_id"] == "C123-PROV"
    s = text["series"][0]
    assert (s["points"], s["missing"], s["min"], s["max"], s["mean"]) == (3, 1, 1.0, 3.0, 2.0)
    assert s["start"].startswith("2023-01-01") and s["end"].startswith("2023-03-01")


def test_all_missing_series_has_no_stats():
    """A series with only null values reports no min/max/mean."""
    result = show_time_series(
        title="T", series=[_series(points=[{"time": "2023-01-01", "value": None}])]
    )
    s = json.loads(result.content[0].text)["series"][0]
    assert "min" not in s and s["missing"] == 1


def test_multiple_series_merge_with_gaps():
    """Series with different timestamps share one sorted axis; absent values are None."""
    a = _series("A", [{"time": "2023-01-02", "value": 2}, {"time": "2023-01-01", "value": 1}])
    b = _series("B", [{"time": "2023-01-03", "value": 9}], color="#ff0000")
    chart = _find(show_time_series(title="T", series=[a, b]).structured_content, "LineChart")
    assert [r["time"] for r in chart["data"]] == ["2023-01-01", "2023-01-02", "2023-01-03"]
    assert chart["data"][2] == {"time": "2023-01-03", "s0": None, "s1": 9.0}
    assert chart["series"][1]["color"] == "#ff0000"


def test_sub_daily_times_keep_hours_and_normalize_to_utc():
    """Sub-daily data keeps HH:MM labels and offsets are converted to UTC."""
    pts = [
        {"time": "2023-01-01T00:00:00Z", "value": 1},
        {"time": "2023-01-01T07:30:00-05:00", "value": 2},
    ]
    chart = _find(
        show_time_series(title="T", series=[_series(points=pts)]).structured_content,
        "LineChart",
    )
    assert [r["time"] for r in chart["data"]] == ["2023-01-01 00:00", "2023-01-01 12:30"]


def test_subtitle_and_source_note_rendered():
    """Subtitle and source collection note appear in the card."""
    result = show_time_series(
        title="T", subtitle="mm/hr", series=[_series()], collection_concept_id="C1-GES_DISC"
    )
    dumped = json.dumps(result.structured_content)
    assert "mm/hr" in dumped
    assert "Source collection: C1-GES_DISC" in dumped


def test_curve_passed_through():
    """The curve option reaches the LineChart."""
    chart = _find(
        show_time_series(title="T", series=[_series()], curve="step").structured_content,
        "LineChart",
    )
    assert chart["curve"] == "step"


def test_nan_and_inf_become_gaps():
    """Non-finite values are stored as gaps so the payload stays valid JSON."""
    s = TimeSeries(
        name="x",
        points=[
            {"time": "2023-01-01", "value": float("nan")},
            {"time": "2023-01-02", "value": float("inf")},
        ],
    )
    assert [p.value for p in s.points] == [None, None]


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "x", "points": []},
        {"name": "", "points": [{"time": "2023-01-01", "value": 1}]},
        {"name": "x", "points": [{"time": "not a date", "value": 1}]},
        {"name": "x", "points": [{"time": "2023-01-01", "value": 1}], "color": "red;}"},
        {"name": "x", "points": [{"time": "2023-01-01", "value": 1, "extra": 1}]},
    ],
)
def test_invalid_series_rejected(bad):
    """Malformed series input fails validation."""
    with pytest.raises(ValidationError):
        TimeSeries(**bad)


def test_too_many_series_rejected():
    """More than MAX_SERIES series fails validation."""
    adapter = TypeAdapter(SeriesParam)
    one = {"name": "x", "points": [{"time": "2023-01-01", "value": 1}]}
    with pytest.raises(ValidationError):
        adapter.validate_python([one] * (MAX_SERIES + 1))


def test_time_parsed_as_datetime():
    """ISO date strings parse into datetimes."""
    assert isinstance(_series().points[0].time, datetime)
