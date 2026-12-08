"""Input and output models for the get_events MCP tool."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Features = Annotated[
    list[dict] | None,
    Field(
        None,
        description="The set of features to display on the map.",
    ),
]

Fill = Annotated[
    str,
    Field(
        "rgba(255,255,255,1.0)",
        description="The fill color for the event markers.",
    ),
]

Stroke = Annotated[
    str,
    Field(
        "rgba(255,255,255,1.0)",
        description="The stroke color for the event markers."
    ),
]

Radius = Annotated[
    int,
    Field(
        6,
        ge=1,
        le=10,
        description=(
            "The radius of the event markers."
        ),
    ),
]

StrokeWidth = Annotated[
    float,
    Field(
        1.5,
        description="The width of the stroke for the event markers.",
    ),
]


class ShowEonetMapInput(BaseModel):
    """Input model for show_eonet_map."""

    model_config = ConfigDict(extra="forbid")

    features: Features = None
    fill: Fill = "rgba(255,255,255,1.0)"
    stroke: Stroke = "rgba(255,255,255,1.0)"
    radius: Radius = 6
    stroke_width: StrokeWidth = 1.5
