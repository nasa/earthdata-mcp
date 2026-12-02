"""Query EONET for natural events."""

import logging

from fastmcp.exceptions import ToolError
from langfuse import observe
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


def _map_category_to_icon(category: Category) -> str:
    """Map EONET category to icon name."""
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
    return category_icon_map[category]


def _build_event_event_prefab_app(
    features: list[dict],
    geometry: dict,
    event_title: str,
    event_desc: str,
    fill: str = "rgba(255,255,255,1.0)",
    stroke: str = "rgba(255,255,255,1.0)",
    radius: int = 6,
    stroke_width: float = 1.5,
) -> dict:
    """Create PrefabApp map for EONET results."""
    # World topographic base map
    base_map = "https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer"

    # World extents
    world_bbox = [-180, -90, 180, 90]

    # Base map
    base_map_layer = image_layer(url=base_map, extent=world_bbox, opacity=0.5, name="Base Map - World Topographic")

    # Feature layers list (in order they appear in EONET results)
    feature_layers = []

    # Create a layer for each feature
    for feature in features:
        # Feature category and title
        feature_category = feature["properties"]["categories"][0]["id"]
        feature_title = feature["properties"]["title"]

        # Feature geometry
        feature_geom_as_wkt = f"{feature["type"].upper()}({",".join([f"{c[0]} {c[1]}" for c in feature["coordinates"]])})"
        feature_geom_bbox = loads(feature_geom_as_wkt).bounds

        # Create layers
        icon_layer = image_layer(
            url=f"../../util/visualization/assets/natural-events/{_map_category_to_icon(feature_category)}",
            extent=list(feature_geom_bbox),
            opacity=0.8,
            name=f"{feature_title}"
        )
        event_geometry_layer = vector_layer(
            coords=feature["coordinates"],
            color=fill,
            stroke_color=stroke,
            stroke_width=stroke_width,
            radius=radius,
            name=f"{feature_title}"
        )

        feature_layers.append(event_geometry_layer)
        feature_layers.append(icon_layer)

    # Create MapSpec
    spec = MapSpec(
        title=f"{event_title}",
        subtitle=f"{event_desc}",
        bounds=world_bbox,
        layers=[base_map_layer, *feature_layers]
    )

    # Create the map
    return build_map_result({}, title=f"{event_title} Location & Path", custom_spec=spec)


def _build_response(results: dict, map_view: dict | None) -> dict:
    """Builds the tool response using the fetched EONET data."""
    try:
        if ("features" in results) and ("type" in results):
            if len(results["features"]) == 0:
                return GetEventsOutput(
                    status=SearchStatus.NO_RESULTS,
                    error_message=None,
                    data={},
                    map_view={},
                ).model_dump()
            return GetEventsOutput(
                status=SearchStatus.SUCCESS,
                error_message=None,
                data=results,
                map_view=map_view if map_view else {},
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

    # Get results
    try:
        results = events(
            params.model_dump(), True
        )
    except EONETError as e:
        logger.error("EONET API request failed: %s", e)
        raise ToolError(f"Could not retrieve results from EONET: {str(e)}") from e

    # Create the map
    map_view = _build_event_event_prefab_app()

    # Return structured results
    return _build_response(results)
