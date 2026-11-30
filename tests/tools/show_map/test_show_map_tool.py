"""Tests for the show_map tool."""

from tools.show_map.tool import show_map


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


def test_show_map_with_collection_id_text():
    """With a collection ID, text content references the collection."""
    cid = "C1276812859-GES_DISC"
    result = show_map(collection_concept_id=cid)
    assert result.content[0].text == f"Rendered map for collection {cid}."


def test_show_map_returns_structured_content():
    """show_map must return a serialized PrefabApp in structured_content."""
    result = show_map()
    assert isinstance(result.structured_content, dict)
    assert "$prefab" in result.structured_content


def test_show_map_html_contains_terra_map():
    """Embedded iframe HTML must include a terra-map element."""
    assert "terra-map" in _structured_html(show_map())


def test_show_map_html_includes_collection_id_attribute():
    """When a collection ID is given, the iframe HTML must carry the collection-id attribute."""
    cid = "C1276812859-GES_DISC"
    assert f'collection-id="{cid}"' in _structured_html(show_map(collection_concept_id=cid))
