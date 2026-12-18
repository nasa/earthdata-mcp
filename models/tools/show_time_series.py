"""Input models for the show_time_series MCP tool."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SERIES = 10
MAX_POINTS_PER_SERIES = 5000


class TimeSeriesPoint(BaseModel):
    """One observation: an ISO 8601 timestamp and a numeric value (null for a gap)."""

    model_config = ConfigDict(extra="forbid")

    time: datetime = Field(
        description="ISO 8601 date or datetime, e.g. '2023-07-01' or '2023-07-01T12:00:00Z'."
    )
    value: float | None = Field(
        description="Measured value at this time. Use null for a missing value (drawn as a gap)."
    )

    @field_validator("value")
    @classmethod
    def _finite(cls, v: float | None) -> float | None:
        # NaN / inf can't be serialized to JSON for the renderer; treat them as gaps.
        if v is not None and not math.isfinite(v):
            return None
        return v


class TimeSeries(BaseModel):
    """A named line on the chart."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        min_length=1,
        max_length=100,
        description="Legend label, e.g. 'Precipitation (mm/day)' or 'MODIS Terra LST'.",
    )
    points: list[TimeSeriesPoint] = Field(
        min_length=1,
        max_length=MAX_POINTS_PER_SERIES,
        description=f"Observations for this series (1 to {MAX_POINTS_PER_SERIES}). Order does not matter.",
    )
    color: str | None = Field(
        default=None,
        max_length=32,
        pattern=r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]+)$",
        description="Optional CSS color, e.g. '#1f77b4'. Defaults to the chart palette.",
    )


TitleParam = Annotated[
    str,
    Field(min_length=1, max_length=200, description="Chart title."),
]

SeriesParam = Annotated[
    list[TimeSeries],
    Field(
        min_length=1,
        max_length=MAX_SERIES,
        description=(
            f"One to {MAX_SERIES} series to draw as lines on a shared time axis. "
            "Each series is a name plus a list of {time, value} points. "
            "Only pass values you actually retrieved from data (e.g. from a Harmony "
            "area-average or an earthaccess download); never invent values."
        ),
    ),
]

SubtitleParam = Annotated[
    str | None,
    Field(
        default=None,
        max_length=300,
        description="Optional subtitle, e.g. units, region and source collection.",
    ),
]

CollectionConceptIdParam = Annotated[
    str | None,
    Field(
        default=None,
        pattern=r"^C\d+-[A-Za-z0-9_]+$",
        description=(
            "Optional CMR collection concept ID the data came from "
            "(format: C<number>-<PROVIDER>). Shown as the source under the chart."
        ),
    ),
]

CurveParam = Annotated[
    str,
    Field(
        default="linear",
        pattern=r"^(linear|smooth|step)$",
        description="Line style: 'linear' (default), 'smooth', or 'step'.",
    ),
]
