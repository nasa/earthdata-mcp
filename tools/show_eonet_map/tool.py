"""Query EONET for natural events."""

import logging

from fastmcp.exceptions import ToolError
from langfuse import observe
from shapely.geometry.point import Point
from shapely.geometry.polygon import Polygon

from models.tools.get_events import Category
from models.tools.show_eonet_map import ShowEonetMapInput
from util.langfuse import trace_update
from util.mcp_apps import build_map_result
from util.visualization import MapSpec
from util.visualization.layers import image_layer, vector_layer

logger = logging.getLogger(__name__)


def _map_category_to_icon(category: Category) -> str:
    """Map EONET category to icon file name."""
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


@observe(name="get_events")
def show_eonet_map(
    features: list[dict],
    fill: str = "rgba(255,255,255,1.0)",
    stroke: str = "rgba(255,255,255,1.0)",
    radius: int = 6,
    stroke_width: float = 1.5,
) -> dict:
    """Create PrefabApp map for EONET results."""
    trace_update(
        tags=["eonet", "map"],
        metadata={
            "features": features,
            "fill": fill,
            "stroke": stroke,
            "radius": radius,
            "stroke_width": stroke_width,
        },
    )

    try:
        params = ShowEonetMapInput(
            features=features,
            fill=fill,
            stroke=stroke,
            radius=radius,
            stroke_width=stroke_width,
        )
    except (ValueError, TypeError) as e:
        logger.warning("show_eonet_map input validation failed: %s", e)
        raise ToolError(f"show_eonet_map {type(e).__name__}: {str(e)}") from e

    # World topographic base map
    base_map = "https://basemaps.arcgis.com/arcgis/rest/services/World_Basemap_v2/VectorTileServer"

    # World extents
    world_bbox = [-180, -90, 180, 90]

    # Base map
    base_map_layer = image_layer(url=base_map, extent=world_bbox, opacity=0.5, name="Base Map - World Topographic")

    # Feature layers list (in order they appear in EONET results)
    feature_layers = []

    params_dict = params.model_dump()

    # Create a layer for each feature
    for feature in params_dict["features"]:
        # Feature category and title
        feature_category = feature["properties"]["categories"][0]["id"]
        feature_title = feature["properties"]["title"]

        # Feature geometry
        feature_geom = None
        try:
            if feature["geometry"]["type"] == "Point":
                feature_geom = Point(feature["geometry"]["coordinates"])
            else:
                feature_geom = Polygon(feature["geometry"]["coordinates"][0])
        except (ValueError, TypeError) as e:
            logger.warning("Feature geometry could not be created: %s", e)
            raise ToolError(f"Could not extract geometry bounds for feature icon layer: {str(e)}") from e

        feature_geom_bbox = feature_geom.bounds

        # Create layers
        icon_layer = image_layer(
            url=f"../../util/visualization/assets/natural-events/{_map_category_to_icon(feature_category)}",
            extent=list(feature_geom_bbox),
            opacity=0.8,
            name=f"{feature_title}-icon"
        )
        event_geometry_layer = vector_layer(
            coords=feature["geometry"]["coordinates"],
            color=params_dict["fill"],
            stroke_color=params_dict["stroke"],
            stroke_width=params_dict["stroke_width"],
            radius=params_dict["radius"],
            name=f"{feature_title}-geometry"
        )

        feature_layers.append(event_geometry_layer)
        feature_layers.append(icon_layer)

    # Create MapSpec
    spec = MapSpec(
        title="Location and/or Path Data",
        subtitle="",
        bounds=world_bbox,
        layers=[base_map_layer, *feature_layers]
    )

    # Create the map
    return build_map_result({"desc": "PrefabApp for `get_events` tool output"}, title="EONET Events Map Visualization", custom_spec=spec)
