"""Query EONET for natural events."""

import base64
import json
import logging
from copy import deepcopy
from pathlib import Path

from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from langfuse import observe
from mcp.types import TextContent
from prefab_ui import PrefabApp
from prefab_ui.components import H3
from prefab_ui.components.card import (
    Card,
    CardContent,
    CardHeader,
    CardTitle,
)

from models.tools.get_events import (
    Bbox,
    Category,
    Days,
    End,
    GetEventsInput,
    IncludeMap,
    Limit,
    MagId,
    MagMax,
    MagMin,
    Source,
    Start,
    Status,
)
from util.eonet.client import EONETError, events
from util.langfuse import trace_update
from util.visualization import MapSpec, map_card
from util.visualization.layers import geojson_layer

logger = logging.getLogger(__name__)


def _get_coords(feature: dict) -> list:
    return feature["geometry"]["coordinates"]


def _get_icon_from_cat(category):
    icons = {
      "drought": "icon-dust-and-haze.svg",
      "dustHaze": "icon-dust-and-haze.svg",
      "earthquakes": "icon-dust-and-haze.svg",
      "floods": "icon-floods.svg",
      "landslides": "icon-dust-and-haze.svg",
      "manmade": "icon-manmade.svg",
      "seaLakeIce": "icon-sea-and-lake-ice.svg",
      "severeStorms": "icon-severe-storms.svg",
      "snow": "icon-snow.svg",
      "tempExtremes": "icon-wildfires.svg",
      "volcanoes": "icon-volcanoes.svg",
      "waterColor": "icon-water-color.svg",
      "wildfires": "icon-wildfires.svg",
      "default": "icon-default.svg"
    }

    icon_path = (
        Path(__file__).resolve().parents[2]
        / f"util/visualization/assets/natural_events/{icons[category]}"
    )
    icon_url = (
        "data:image/svg+xml;base64,"
        + base64.b64encode(icon_path.read_bytes()).decode("ascii")
    )

    # Include "icon_url": icon_url in the params passed to _js(...)
    return icon_url


def _get_no_results_card() -> Card:
    """Returns the Prefab app card that conveys no results were found."""
    header = [CardTitle("EONET Results Map Visualization")]
    content: list = [H3("No results were found!")]

    return Card(
        children=[
            CardHeader(children=header),
            CardContent(children=content, css_class="font-[family-name:var(--terra-font-family--public-sans)] \
                                                     text-[length:var(--terra-font-size-2x-large)] \
                                                     text-[var(--terra-color-carbon-black)] \
                                                     items-center \
                                                     flex \
                                                     flex-col"),
        ]
    )


def _get_no_map_requested_card() -> Card:
    """Returns the Prefab app card that conveys no map was requested."""
    header = [CardTitle("EONET Results Map Visualization")]
    content: list = [H3("Accept the map request prompt to display event(s) here...")]

    return Card(
        children=[
            CardHeader(children=header),
            CardContent(children=content, css_class="font-[family-name:var(--terra-font-family--public-sans)] \
                                                     text-[length:var(--terra-font-size-2x-large)] \
                                                     text-[var(--terra-color-carbon-black)] \
                                                     items-center \
                                                     flex \
                                                     flex-col"),
        ]
    )


def _build_response(results: dict, category: str, include_map: bool = False) -> ToolResult:
    """Builds the tool response using the fetched EONET data."""
    try:
        if ("features" in results) and ("type" in results):
            if len(results["features"]) == 0:
                return ToolResult(
                    content=[TextContent(type="text", text="No events were found.")],
                    structured_content=PrefabApp(title="EONET Results Map Visualization",
                                                 view=_get_no_results_card()),
                )

            # Only build the map if it was requested to be included in the tool output
            if include_map:
                icon = category if category else "default"

                # Create the layers
                feature_layers = []             # Map layers
                features = results["features"]
                index = 0
                while index < len(features): # pylint: disable=consider-using-enumerate
                    linestring_list = []
                    counter = index
                    current_id = features[index]["properties"]["id"]

                    while counter < len(features) and (features[counter]["properties"]["id"] == current_id):    # Collect all features for a single event (by ID)
                        if features[counter]["geometry"]["type"] == "Point":                # Extract Points to build LineString
                            linestring_list.append(features[counter])
                        else:
                            feature_layers.append(geojson_layer(                            # Polygons should be added as is
                                features[counter],
                                _get_icon_from_cat(icon),
                                features[counter]["properties"]["id"],
                                False,
                                name=f"{features[index]["properties"]["id"]}-layer"
                            ))
                        counter = counter + 1

                    if len(linestring_list) > 1:
                        linestring_feature = deepcopy(features[index])                      # Capture current feature
                        linestring_feature["geometry"]["type"] = "LineString"               # Set that feature's type to LineString
                        linestring_coords = [_get_coords(f) for f in linestring_list]       # Extract each LineString position to create a list of coordinates
                        linestring_feature["geometry"]["coordinates"] = linestring_coords   # Set the feature's coordinates to the new coordinate list
                        feature_layers.append(geojson_layer(linestring_feature,             # Pass the LineString feature to layer func instead of separate positions
                            _get_icon_from_cat(icon),
                            linestring_feature["properties"]["id"],
                            True,
                            name=f"{features[index]["properties"]["id"]}-layer"
                        ))
                    elif len(linestring_list) == 1:
                        feature_layers.append(geojson_layer(    # Current feature is just a Point, so create a layer for that Point
                            linestring_list[0],
                            _get_icon_from_cat(icon),
                            linestring_list[0]["properties"]["id"],
                            False,
                            name=f"{features[index]["properties"]["id"]}-layer"
                        ))
                    index = counter     # Advance index past all of the features that have been converted to a LineString

                # Create MapSpec
                spec = MapSpec(
                    title="EONET Results Map Visualization",
                    subtitle="",
                    layers=[*feature_layers]
                )

                return ToolResult(
                    content=[TextContent(type="text", text=json.dumps(results))],
                    structured_content=PrefabApp(title=spec.title, view=map_card(spec)),
                )
            return ToolResult(
                content=[TextContent(type="text", text=json.dumps(results))],
                structured_content=PrefabApp(title="EONET Results Map Visualization",
                                             view=_get_no_map_requested_card()),
            )
        raise EONETError("Unexpected response shape: 'features' and/or 'type' keys missing.")
    except (ValueError, TypeError, EONETError) as e:
        logger.error("Results could not be saved: %s", e)
        raise ToolError(f"Attempting to save malformed results: {str(e)}") from e


@observe(name="get_events")
def get_events(  # pylint: disable=too-many-arguments
    source: Source = None,
    category: Category = None,
    status: Status = "all",
    limit: Limit = 5,
    days: Days = None,
    start: Start = None,
    end: End = None,
    mag_id: MagId = None,
    mag_min: MagMin = None,
    mag_max: MagMax = None,
    bbox: Bbox = None,
    include_map: IncludeMap = False,
) -> ToolResult:
    """Send a request to the EONET API to retrieve event data based on specified parameters.

    This tool receives the parameters for a request to the events/geojson endpoint of the EONET API.
    It sends a request to the endpoint with the given parameters and returns a ToolResult object that
    contains GeoJSON results and an optional map view of the results to visualize event location(s) and/or
    path(s).
    """
    trace_update(
        tags=["eonet", "eventsapi"],
        metadata={
            "source": source,
            "category": category,
            "status": status,
            "limit": limit,
            "days": days,
            "start": start,
            "end": end,
            "mag_id": mag_id,
            "mag_min": mag_min,
            "mag_max": mag_max,
            "bbox": bbox,
            "include_map": include_map,
        },
    )

    try:
        params = GetEventsInput(
            source=source,
            category=category,
            status=status,
            limit=limit,
            days=days,
            start=start,
            end=end,
            mag_id=mag_id,
            mag_min=mag_min,
            mag_max=mag_max,
            bbox=bbox,
            include_map=include_map,
        )
    except (ValueError, TypeError) as e:
        logger.warning("get_events input validation failed: %s", e)
        raise ToolError(f"get_events {type(e).__name__}: {str(e)}") from e

    # Get results
    try:
        results = events(params.model_dump(exclude={ "include_map" }))
    except EONETError as e:
        logger.error("EONET API request failed: %s", e)
        raise ToolError(f"Could not retrieve results from EONET: {str(e)}") from e

    # Return structured results
    return _build_response(results, params.category, params.include_map)
