"""Tests for the show_map tool."""

from unittest.mock import patch

import pytest
from fastmcp.exceptions import ToolError

from tools.show_map.tool import show_map

_GIBS_TAG = "edsc.extra.serverless.gibs"
_CID = "C1276812859-GES_DISC"
_PATCH = "tools.show_map.tool.fetch_collection_tags"


def _structured_html(result) -> str:
    """Return the first embedded iframe HTML string from a ToolResult structured_content dict.

    show_map wraps a PrefabApp in ToolResult.structured_content, which serializes
    to a nested dict. The terra-map iframe HTML is stored as a string value under
    an 'html' key inside that structure. This helper walks the dict to find it.
    """
    stack = [result.structured_content]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            if "html" in current and isinstance(current["html"], str):
                return current["html"]
            stack.extend(current.values())
        elif isinstance(current, list):
            stack.extend(current)
    return ""


def test_show_map_no_collection_text():
    """With no collection ID, text content indicates a bare map."""
    result = show_map()
    assert result.content[0].text == "Rendered interactive map."


@patch(_PATCH, return_value={_GIBS_TAG: {}})
def test_show_map_with_gibs_collection(mock_tags):
    """When the collection has a GIBS tag, text confirms GIBS imagery."""
    result = show_map(collection_concept_id=_CID)
    assert "GIBS imagery" in result.content[0].text
    mock_tags.assert_called_once_with(_CID)


@patch(_PATCH, return_value={})
def test_show_map_without_gibs_raises(mock_tags):
    """When the collection has no GIBS tag, a ToolError must be raised."""
    with pytest.raises(ToolError, match="no GIBS imagery"):
        show_map(collection_concept_id=_CID)
    mock_tags.assert_called_once_with(_CID)


@patch(_PATCH, return_value={_GIBS_TAG: {}})
def test_show_map_returns_structured_content(_mock_tags):
    """show_map must return a serialized PrefabApp in structured_content."""
    result = show_map(collection_concept_id=_CID)
    assert isinstance(result.structured_content, dict)
    assert "$prefab" in result.structured_content


def test_show_map_html_contains_terra_map():
    """Embedded iframe HTML must include a terra-map element."""
    assert "terra-map" in _structured_html(show_map())


@patch(_PATCH, return_value={_GIBS_TAG: {}})
def test_show_map_html_includes_collection_id_attribute(_mock_tags):
    """When a collection ID is given, the iframe HTML must carry the collection-id attribute."""
    assert f'collection-id="{_CID}"' in _structured_html(show_map(collection_concept_id=_CID))
