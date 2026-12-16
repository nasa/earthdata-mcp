"""Input and output models for the sample_cog_timeseries MCP tool."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CollectionParam = Annotated[
    Literal["HLSS30", "HLSL30"],
    Field(
        default="HLSS30",
        description="HLS collection: HLSS30 (Sentinel-2 at 30 m) or HLSL30 (Landsat at 30 m).",
    ),
]

LonParam = Annotated[
    float,
    Field(description="Longitude in WGS84 decimal degrees (−180 to 180). Longitude comes first."),
]

LatParam = Annotated[
    float,
    Field(description="Latitude in WGS84 decimal degrees (−90 to 90)."),
]

StartParam = Annotated[
    str,
    Field(description="Inclusive start date in ISO 8601 format (YYYY-MM-DD)."),
]

EndParam = Annotated[
    str,
    Field(description="Inclusive end date in ISO 8601 format (YYYY-MM-DD)."),
]

BandParam = Annotated[
    str,
    Field(
        default="B04",
        description=(
            "Band name as it appears in the HLS filename suffix, e.g. B01, B04, B8A. "
            "Fmask is handled internally and does not need to be specified here."
        ),
    ),
]

MaskParam = Annotated[
    bool,
    Field(
        default=True,
        description=(
            "Apply the HLS Fmask quality layer. When true, pixels flagged as cloud, "
            "cloud shadow, or adjacent to cloud are returned as null with a reason."
        ),
    ),
]


class SampleCogTimeseriesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: CollectionParam = "HLSS30"
    lon: LonParam
    lat: LatParam
    start: StartParam
    end: EndParam
    band: BandParam = "B04"
    mask: MaskParam = True

    @model_validator(mode="after")
    def validate_inputs(self) -> "SampleCogTimeseriesInput":
        if not (-180.0 <= self.lon <= 180.0):
            raise ValueError(f"lon must be in [-180, 180], got {self.lon}")
        if not (-90.0 <= self.lat <= 90.0):
            raise ValueError(f"lat must be in [-90, 90], got {self.lat}")

        try:
            start_dt = date.fromisoformat(self.start)
            end_dt = date.fromisoformat(self.end)
        except ValueError as exc:
            raise ValueError(f"start and end must be ISO dates (YYYY-MM-DD): {exc}") from exc

        if start_dt > end_dt:
            raise ValueError(f"start ({self.start}) must not be after end ({self.end})")

        delta_days = (end_dt - start_dt).days
        if delta_days > 730:
            raise ValueError(
                f"Date range must be ≤ 2 years; got {delta_days} days. Narrow the range."
            )

        return self


class SeriesEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    value: float | None = None
    reason: str | None = None
    granule: str


class TimeseriesSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    granules_found: int
    valid: int
    masked: int
    outside_footprint: int
    errors: list[str] = Field(default_factory=list)


class SampleCogTimeseriesOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collection: str
    band: str
    location: dict[str, float]
    series: list[SeriesEntry]
    summary: TimeseriesSummary
