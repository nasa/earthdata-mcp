"""Tests for the get_events MCP tool."""

import importlib
import types
from collections.abc import Generator
from unittest.mock import ANY, MagicMock, patch

import pytest
from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult

from util.eonet.client import EONETError


def _load_tool() -> types.ModuleType:
    """Load the tool module dynamically to avoid circular imports."""
    return importlib.import_module("tools.get_events.tool")


@pytest.fixture
def mock_events_endpoint() -> Generator[MagicMock]:
    """Mock tools.get_events.tool.events."""
    with patch("tools.get_events.tool.events") as mock_events:
        yield mock_events


TEST_PARAMS = {
    "source": None,
    "category": None,
    "status": "all",
    "limit": 5,
    "days": None,
    "start": None,
    "end": None,
    "mag_id": None,
    "mag_min": None,
    "mag_max": None,
    "bbox": None,
}


def _reset_test_params():
    global TEST_PARAMS
    TEST_PARAMS = {
        "source": None,
        "category": None,
        "status": "all",
        "limit": 5,
        "days": None,
        "start": None,
        "end": None,
        "mag_id": None,
        "mag_min": None,
        "mag_max": None,
        "bbox": None,
    }


@patch("tools.get_events.tool.Path.read_bytes")
@patch("tools.get_events.tool.geojson_layer")
def test_get_events_returns_event(
    mock_geojson_layer: MagicMock,
    mock_read_bytes: MagicMock,
    mock_events_endpoint: MagicMock
) -> None:
    """Test that get_events can return 1 result successfully."""
    tool = _load_tool()

    mock_geojson_layer.return_value = {
        "name": "mock_layer_name",
        "js": "mock_js"
    }
    mock_read_bytes.return_value = b"<svg>mock_icon</svg>"
    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0, 0], [0, 1], [1, 1], [1, 0], [0, 0]]]
                },
                "properties": {"id": "EONET-123", "title": "Mock Event"}
            }
        ]
    }

    TEST_PARAMS["limit"] = 1
    TEST_PARAMS["category"] = "floods"

    tool.get_events(**TEST_PARAMS)

    assert mock_events_endpoint.called
    assert mock_geojson_layer.called

    _reset_test_params()


@patch("tools.get_events.tool.Path.read_bytes")
@patch("tools.get_events.tool.geojson_layer")
def test_get_events_returns_multiple_events(
    mock_geojson_layer: MagicMock,
    mock_read_bytes: MagicMock,
    mock_events_endpoint: MagicMock
) -> None:
    """Test that get_events can return multiple results successfully."""
    tool = _load_tool()

    mock_geojson_layer.return_value = {
        "name": "mock_layer_name",
        "js": "mock_js"
    }
    mock_read_bytes.return_value = b"<svg>mock_icon</svg>"
    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [0, 0]
                },
                "properties": {"id": "EONET-123", "title": "Mock Event 1"}
            },
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [0, 1]
                },
                "properties": {"id": "EONET-456", "title": "Mock Event 2"}
            }
        ]
    }

    TEST_PARAMS["limit"] = 2
    TEST_PARAMS["category"] = "wildfires"

    tool.get_events(**TEST_PARAMS)

    assert mock_events_endpoint.called
    mock_geojson_layer.assert_any_call(ANY, ANY, "EONET-123", False, name="EONET-123-layer")
    mock_geojson_layer.assert_any_call(ANY, ANY, "EONET-456", False, name="EONET-456-layer")

    _reset_test_params()


def test_get_events_returns_error_for_invalid_category() -> None:
    """Test that get_events returns an error if an unsupported category is passed from params."""
    tool = _load_tool()

    TEST_PARAMS["category"] = "fakecategory"

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "get_events ValidationError" in str(e)

    _reset_test_params()


def test_get_events_returns_error_for_invalid_status() -> None:
    """Test that get_events rejects a status value outside open/closed/all."""
    tool = _load_tool()

    TEST_PARAMS["status"] = "bogus"

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "get_events ValidationError" in str(e)

    _reset_test_params()


def test_get_events_returns_error_for_out_of_range_limit() -> None:
    """Test that get_events rejects a limit outside the 1-50 range."""
    tool = _load_tool()

    TEST_PARAMS["limit"] = 0

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "get_events ValidationError" in str(e)

    _reset_test_params()

    TEST_PARAMS["limit"] = 51

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "get_events ValidationError" in str(e)

    _reset_test_params()


def test_get_events_returns_error_on_bad_request_wrong_type() -> None:
    """Test that get_events returns an error if a request receives the wrong type for a param."""
    tool = _load_tool()

    TEST_PARAMS["source"] = 123

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "get_events ValidationError" in str(e)

    _reset_test_params()


def test_get_events_returns_error_for_bad_eonet_connection(mock_events_endpoint: MagicMock) -> None:
    """Test that get_events returns an error if it can't reach the EONET API."""
    tool = _load_tool()

    mock_events_endpoint.side_effect = EONETError("Failed to fetch events from EONET")

    TEST_PARAMS["limit"] = 1

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "Failed to fetch events from EONET" in str(e)

    _reset_test_params()


def test_get_events_returns_error_for_malformed_event_results(mock_events_endpoint: MagicMock) -> None:
    """Test that get_events returns an error if results are malformed."""
    tool = _load_tool()

    mock_events_endpoint.return_value = {}

    TEST_PARAMS["limit"] = 1

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert "Unexpected response shape: 'features' and/or 'type' keys missing." in str(e)

    _reset_test_params()


def test_get_events_defaults_status_to_all(mock_events_endpoint: MagicMock) -> None:
    """Test that get_events forwards status='all' to the EONET client by default."""
    tool = _load_tool()

    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": [],
    }

    # Calling tool without explicit status
    tool.get_events()

    sent_params = mock_events_endpoint.call_args.args[0]
    assert sent_params["status"] == "all"


def test_get_events_generic_error_handling(mock_events_endpoint: MagicMock) -> None:
    """Test that get_events can handle unexpected errors."""
    tool = _load_tool()

    mock_events_endpoint.return_value = []

    TEST_PARAMS["limit"] = 1

    mock_events_endpoint.side_effect = EONETError(
        f"Non-JSON response for event request with params '{list(TEST_PARAMS)}'"
    )

    with pytest.raises(ToolError) as e:
        tool.get_events(**TEST_PARAMS)

    assert f"Non-JSON response for event request with params '{list(TEST_PARAMS)}'" in str(e)

    _reset_test_params()


def test_get_events_returns_no_events_message(mock_events_endpoint: MagicMock) -> None:
    """Test that get_events returns a specific ToolResult when no events are found."""
    tool = _load_tool()

    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": []
    }

    TEST_PARAMS["limit"] = 5
    TEST_PARAMS["category"] = "wildfires"

    result: ToolResult = tool.get_events(**TEST_PARAMS)         # Specify ToolResult type to explicitly access returned text

    assert len(result.content) == 1
    assert result.content[0].text == "No events were found."    # check `content`

    components = result.structured_content["view"]
    result_content = components["children"][0]["children"]      # Card header and content
    card_content = result_content[1]["children"]                # Card content should contain a single H3 component

    assert len(card_content) == 1
    assert card_content[0]["type"] == "H3" and \
        card_content[0]["content"] == "No results were found!"  # Check `structured_content`

    _reset_test_params()


@patch("tools.get_events.tool.Path.read_bytes")
@patch("tools.get_events.tool.geojson_layer")
def test_get_events_builds_polygon_layer(
    mock_geojson_layer: MagicMock,
    mock_read_bytes: MagicMock,
    mock_events_endpoint: MagicMock
) -> None:
    """Test that get_events creates a polygon geojson layer with the correct arguments."""
    tool = _load_tool()

    mock_geojson_layer.return_value = {
        "name": "mock_layer_name",
        "js": "mock_js"
    }
    mock_read_bytes.return_value = b"<svg>mock_flood_icon</svg>"
    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]]]
                },
                "properties": {"id": "EONET-POLY-123", "title": "Mock Flood"}
            }
        ]
    }

    TEST_PARAMS["limit"] = 1
    TEST_PARAMS["category"] = "floods"

    tool.get_events(**TEST_PARAMS)

    assert mock_geojson_layer.called

    args, kwargs = mock_geojson_layer.call_args     # pylint: disable=unused-variable
    feature_arg = args[0]
    cat_icon_arg = args[1]
    event_id_arg = args[2]
    is_linestring_arg = args[3]

    assert (feature_arg["properties"]["id"] == "EONET-POLY-123") and \
        (feature_arg["properties"]["title"] == "Mock Flood")
    assert event_id_arg == "EONET-POLY-123"
    assert is_linestring_arg is False
    assert "data:image/svg+xml;base64," in cat_icon_arg

    _reset_test_params()


@patch("tools.get_events.tool.Path.read_bytes")
@patch("tools.get_events.tool.geojson_layer")
def test_get_events_aggregates_points_into_linestring(
    mock_geojson_layer: MagicMock,
    mock_read_bytes: MagicMock,
    mock_events_endpoint: MagicMock
) -> None:
    """Test that get_events processes and aggregates multiple point features with the same event ID."""
    tool = _load_tool()

    mock_geojson_layer.return_value = {
        "name": "mock_layer_name",
        "js": "mock_js"
    }
    mock_read_bytes.return_value = b"<svg>mock_storm_icon</svg>"
    mock_events_endpoint.return_value = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [0.0, 0.0]},
                "properties": {"id": "EONET-789", "title": "Severe Storm"}
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [1.0, 1.0]},
                "properties": {"id": "EONET-789", "title": "Severe Storm"}
            }
        ]
    }

    TEST_PARAMS["limit"] = 2
    TEST_PARAMS["category"] = "severeStorms"

    tool.get_events(**TEST_PARAMS)

    assert mock_geojson_layer.called

    args, kwargs = mock_geojson_layer.call_args     # pylint: disable=unused-variable
    assert args[0]["geometry"]["type"] == "LineString"
    assert "data:image/svg+xml;base64," in args[1]
    assert args[2] == "EONET-789"
    assert args[3]
    assert kwargs["name"] == "EONET-789-layer"

    _reset_test_params()
