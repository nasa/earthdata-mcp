"""Query EONET for natural events."""

import logging

from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent, JSONRPCResponse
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

logger = logging.getLogger(__name__)


def _create_layers(geojson):
    """Builds a set of layers for a `FeatureCollection`"""
    # Event icons
    category_icon_map = {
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

    



def _build_response(results: dict) -> dict:
    """Builds the tool response using the fetched EONET data."""
    try:
        if ("features" in results) and ("type" in results):
            if len(results["features"]) == 0:
                return ToolResult(
                    content=[TextContent(type="text", text="No events were found.")],
                    structured_content={},
                )

            # World extents
            world_bbox = [-180, -90, 180, 90]

            # Create the layers
            feature_layers = _create_layers(results)

            # Create MapSpec
            spec = MapSpec(
                title="EONET Results Map Visualization",
                subtitle="",
                bounds=world_bbox,
                layers=[*feature_layers]
            )

            return ToolResult(
                content=[JSONRPCResponse(result=results)],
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
