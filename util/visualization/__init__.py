"""Map and chart cards for MCP Apps hosts.

Build a renderer-neutral MapSpec, then turn it into a Prefab Card
(map_card) or raw HTML (map_html) embedding a <terra-map>.
Build a TimeSeriesSpec, then turn it into a Prefab Card with an
interactive line chart (time_series_card).
    specs.py     Renderer-neutral contract (MapSpec)
    config.py    Pinned CDN assets
    map_card.py  MapSpec -> Prefab Card with an embedded <terra-map>
    chart_card.py  TimeSeriesSpec -> Prefab Card with a LineChart
    result.py    Card + text summary -> ToolResult
"""

from util.visualization.chart_card import time_series_card, time_series_rows
from util.visualization.layers import image_layer, vector_layer, wms_layer
from util.visualization.map_card import map_card, map_html
from util.visualization.specs import MapSpec, SeriesSpec, TimeSeriesSpec

__all__ = [
    "MapSpec",
    "SeriesSpec",
    "TimeSeriesSpec",
    "image_layer",
    "map_card",
    "map_html",
    "time_series_card",
    "time_series_rows",
    "vector_layer",
    "wms_layer",
]
