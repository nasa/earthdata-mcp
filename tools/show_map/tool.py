"""Tool: render a terra-map, optionally loading GIBS imagery for a CMR collection."""

from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from prefab_ui import PrefabApp

from models.tools.show_map import CollectionConceptIdParam
from util.cmr import fetch_collection_tags
from util.visualization import MapSpec, map_card

_GIBS_TAG = "edsc.extra.serverless.gibs"


def show_map(collection_concept_id: CollectionConceptIdParam = None) -> ToolResult:
    """Show an interactive terra-map.

    If a CMR collection concept ID is provided, terra-map loads associated
    GIBS imagery automatically. Without one, a bare world map is returned.
    """
    title = f"Map — {collection_concept_id}" if collection_concept_id else "Map"
    spec = MapSpec(title=title, collection_id=collection_concept_id)

    if collection_concept_id:
        tags = fetch_collection_tags(collection_concept_id)
        if _GIBS_TAG not in tags:
            # rationale here is that the user is looking for a map with data.
            # if the collection has no gibs imagery it will just return an empty map.
            # this is not the user experience that a user would expect when asking for data.
            # instead by raising a toolerror, it allows the LLM to loop through collections
            # without spinning up a bunch of empty maps and wasting tokens.
            # in the future when we add layers to this tool - we can bypass the toolerr return.
            raise ToolError(
                f"Collection {collection_concept_id} has no GIBS imagery — cannot render a map."
            )
        text = f"Rendered map for collection {collection_concept_id} with GIBS imagery."
    else:
        # no collection is provided, but user want to return a map.
        # will still return a map with no layers.
        text = "Rendered interactive map."

    return ToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=PrefabApp(title=spec.title, view=map_card(spec)),
    )
