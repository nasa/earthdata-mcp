"""Tests for the get_earthdata_search_link MCP tool."""

import importlib
import types

import pytest
from fastmcp.exceptions import ToolError

from util.earthdata_search import EDSC_BASE, UTM


def _load_tool() -> types.ModuleType:
    return importlib.import_module("tools.get_earthdata_search_link.tool")


def test_home_link_no_args() -> None:
    tool = _load_tool()
    result = tool.get_earthdata_search_link()
    assert result == f"{EDSC_BASE}/?{UTM}"


def test_home_link_explicit_none() -> None:
    tool = _load_tool()
    result = tool.get_earthdata_search_link(collection_concept_id=None)
    assert result == f"{EDSC_BASE}/?{UTM}"


def test_collection_link() -> None:
    tool = _load_tool()
    cid = "C2763266360-LPCLOUD"
    result = tool.get_earthdata_search_link(collection_concept_id=cid)
    assert result == f"{EDSC_BASE}/search/granules?p={cid}&{UTM}"


def test_utm_always_present_no_args() -> None:
    tool = _load_tool()
    result = tool.get_earthdata_search_link()
    assert "utm_source=earthdata-mcp" in result
    assert "utm_medium=mcp" in result


def test_utm_always_present_with_collection() -> None:
    tool = _load_tool()
    result = tool.get_earthdata_search_link(collection_concept_id="C1234567890-PODAAC")
    assert "utm_source=earthdata-mcp" in result
    assert "utm_medium=mcp" in result


def test_invalid_concept_id_raises_tool_error() -> None:
    tool = _load_tool()
    with pytest.raises(ToolError) as exc_info:
        tool.get_earthdata_search_link(collection_concept_id="INVALID")
    assert "Invalid collection concept ID format" in str(exc_info.value)


def test_invalid_concept_id_missing_provider() -> None:
    tool = _load_tool()
    with pytest.raises(ToolError):
        tool.get_earthdata_search_link(collection_concept_id="C1234567890")


def test_invalid_concept_id_injection_attempt() -> None:
    tool = _load_tool()
    with pytest.raises(ToolError):
        tool.get_earthdata_search_link(collection_concept_id="C123-PROV&evil=true")
