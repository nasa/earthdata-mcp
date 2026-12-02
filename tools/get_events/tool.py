"""Query EONET for natural events."""

import logging

from fastmcp.exceptions import ToolError
from langfuse import observe
from prefab_ui import PrefabApp
from shapely.wkt import loads
from util.mcp_apps import build_map_result
from util.visualization import MapSpec
from util.visualization.layers import image_layer, vector_layer

from models.tools.cmr_search import SearchStatus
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
    GetEventsOutput,
)
from util.eonet.client import (
    EONETError,
    events,
)
from util.langfuse import trace_update

logger = logging.getLogger(__name__)


def _build_event_event_prefab_app(
        geometry: dict,
        icon_path: str,
        event_title: str,
        event_desc: str,
        fill: str = "rgba(255,255,255,1.0)",
        stroke: str = "rgba(255,255,255,1.0)",
        radius: int = 6,
        stroke_thickness: float = 1.5,
) -> PrefabApp:
    """Create an event's PrefabApp map view."""
    # World topographic base map
    base_map = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer"

    # World extents
    world_bbox = [-180, -90, 180, 90]

    # Get the icon extents
    geometry_as_wkt = f"{geometry['type'].upper()}({','.join([f'{c[0]} {c[1]}' for c in geometry['coordinates']])})"
    geometry_bbox = loads(geometry_as_wkt).bounds

    # Create layers
    icon_layer = image_layer(url=icon_path, extent=list(geometry_bbox), opacity=0.8, name=f"{event_title}")
    base_map_layer = image_layer(url=base_map, extent=world_bbox, opacity=0.5, name="Base Map - World Topographic")
    event_geometry_layer = vector_layer(
        coords=geometry["coordinates"], color=fill, stroke_color=stroke, stroke_width=stroke_thickness, radius=radius, name=f"{event_title}"
    )

    # Create MapSpec
    spec = MapSpec(
        title=f"{event_title}",
        subtitle=f"{event_desc}",
        bounds=world_bbox,
        layers=[base_map_layer, event_geometry_layer, icon_layer]
    )

    # Create the map
    map_structure = build_map_result({}, title=f"{event_title} Location & Path", custom_spec=spec)


def _build_response(results: dict) -> dict:
    """Builds the tool response using the fetched EONET data."""
    try:
        if ("features" in results) and ("type" in results):
            if len(results["features"]) == 0:
                return GetEventsOutput(
                    status=SearchStatus.NO_RESULTS,
                    error_message=None,
                    data={},
                ).model_dump()
            return GetEventsOutput(
                status=SearchStatus.SUCCESS,
                error_message=None,
                data=results,
            ).model_dump()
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
    magID: MagId = None,
    magMin: MagMin = None,
    magMax: MagMax = None,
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
            "magID": magID,
            "magMin": magMin,
            "magMax": magMax,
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
            magID=magID,
            magMin=magMin,
            magMax=magMax,
            bbox=bbox,
        )
    except (ValueError, TypeError) as e:
        logger.warning("get_events input validation failed: %s", e)
        raise ToolError(f"get_events {type(e).__name__}: {str(e)}") from e

    try:
        results = events(
            params.model_dump(), True
        )
    except EONETError as e:
        logger.error("EONET API request failed: %s", e)
        raise ToolError(f"Could not retrieve results from EONET: {str(e)}") from e

    return _build_response(results)
