"""Earthdata Search link generation tool."""

import re
from urllib.parse import quote

from fastmcp.exceptions import ToolError
from langfuse import observe

from util.earthdata_search import EDSC_BASE, UTM

_CONCEPT_ID_RE = re.compile(r"^C\d+-\w+$")


@observe(name="get_earthdata_search_link")
def get_earthdata_search_link(collection_concept_id: str | None = None) -> str:
    """Return a tagged Earthdata Search link. Use for ANY request for an Earthdata Search link."""
    if collection_concept_id is not None:
        if not _CONCEPT_ID_RE.match(collection_concept_id):
            raise ToolError(
                f"get_earthdata_search_link ValueError: Invalid collection concept ID format "
                f"'{collection_concept_id}'. Expected format: C<number>-<provider> (e.g. C2763266360-LPCLOUD)."
            )
        safe_id = quote(collection_concept_id, safe="")
        path = f"/search/granules?p={safe_id}&"
    else:
        path = "/?"
    return f"{EDSC_BASE}{path}{UTM}"
