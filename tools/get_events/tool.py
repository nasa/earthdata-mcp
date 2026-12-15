"""Query EONET for natural events."""

import base64
import json
import logging
from pathlib import Path

from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from langfuse import observe
from prefab_ui import PrefabApp

from models.tools.get_events import (
    Source,
    Category,
    Status,
    Limit,
    Days,
    Start,
    End,
    MagId,
    MagMin,
    MagMax,
    Bbox,
    GetEventsInput,
)
from util.eonet.client import EONETError, events
from util.langfuse import trace_update
from util.visualization import MapSpec, map_card
from util.visualization.layers import geojson_layer

logger = logging.getLogger(__name__)


def _get_coords(feature: dict) -> list:
    return feature["geometry"]["coordinates"]


def _is_shared_event(prev_feature: dict, feature: dict) -> bool:
    return feature["properties"]["id"] == prev_feature["properties"]["id"]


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
      "wildfires": "icon-wildfires.svg"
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


def _build_response(results: dict) -> dict:
    """Builds the tool response using the fetched EONET data."""
    try:
        if ("features" in results) and ("type" in results):
            if len(results["features"]) == 0:
                return ToolResult(
                    content=[TextContent(type="text", text="No events were found.")],
                    structured_content={},
                )

            # Create the layers
            feature_layers = []             # Map layers
            linestring_list = []            # Stores all features for a single event if multiple features belong to a single event
            features = results["features"]
            previous_feature = features[0]
            index = 0
            while index < len(features): # pylint: disable=consider-using-enumerate
                counter = index
                # Collect all features for a single event (compare current event ID with previous event ID)
                while (counter < len(features)) and _is_shared_event(previous_feature, features[counter]):
                    linestring_list.append(features[counter])
                    previous_feature = features[counter]
                    counter = counter + 1
                if len(linestring_list) != 0:
                    linestring_feature = features[index]                                            # Capture current feature
                    linestring_feature["geometry"]["type"] = "LineString"                           # Set that feature's type to LineString
                    linestring_coords = list(map(_get_coords, linestring_list, strict=True))        # Extract each LineString position to create a list of coordinates
                    linestring_feature["geometry"]["coordinates"] = linestring_coords               # Set the feature's coordinates to the new coordinate list
                    feature_layers.append(geojson_layer(linestring_feature,                         # Pass the LineString feature to layer func instead of separate positions
                        _get_icon_from_cat(linestring_list[0]["properties"]["categories"][0]["id"]),
                        linestring_list[0]["properties"]["id"],
                        True
                    ))
                    index = counter + 1
                else:
                    feature_layers.append(geojson_layer(features[index],                            # Pass in current feature as is
                        _get_icon_from_cat(features[index]["properties"]["categories"][0]["id"]),
                        features[index]["properties"]["id"],
                        False
                    ))
                # Reset the LineString list for the next feature
                linestring_list = []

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
        raise EONETError("Unexpected response shape: 'features' and/or 'type' keys missing.")
    except (ValueError, TypeError, EONETError) as e:
        logger.error("Results could not be saved: %s", e)
        raise ToolError(f"Attempting to save malformed results: {str(e)}") from e


@observe(name="get_events")
def get_events(  # pylint: disable=too-many-arguments
    source: Source = None,
    category: Category = None,
    status: Status = "all",
    limit: Limit = 10,
    days: Days = None,
    start: Start = None,
    end: End = None,
    mag_id: MagId = None,
    mag_min: MagMin = None,
    mag_max: MagMax = None,
    bbox: Bbox = None,
) -> dict:
    """Send a request to the EONET API to retrieve event data based on specified parameters.

    This tool receives the parameters for a request to the events/geojson endpoint of the EONET API.
    It sends a request to the endpoint with the given parameters and returns GeoJSON results wrapped 
    with a status and any error messages. It also builds a map view of an event to visualize it's 
    location and/or path.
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
        )
    except (ValueError, TypeError) as e:
        logger.warning("get_events input validation failed: %s", e)
        raise ToolError(f"get_events {type(e).__name__}: {str(e)}") from e

    # Get results
    try:
        results = events(params.model_dump())
    except EONETError as e:
        logger.error("EONET API request failed: %s", e)
        raise ToolError(f"Could not retrieve results from EONET: {str(e)}") from e

    # Return structured results
    return _build_response(results)
