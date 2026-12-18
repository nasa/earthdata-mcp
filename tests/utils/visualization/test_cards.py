"""Tests for the map card renderer."""

from prefab_ui import PrefabApp

from util.visualization.map_card import map_card, map_html
from util.visualization.specs import MapSpec


def _spec(**overrides):
    """Build a minimal MapSpec, merging any overrides."""
    base = {"title": "Test Map"}
    base.update(overrides)
    return MapSpec(**base)


def test_map_html_injects_collection_id():
    """collection-id attribute must appear when a collection_id is set."""
    spec = _spec(collection_id="C1276812859-GES_DISC")
    html = map_html(spec)
    assert 'collection-id="C1276812859-GES_DISC"' in html
    assert "terra-map" in html
    assert "show-layer-picker" in html


def test_map_html_no_collection_omits_attribute():
    """collection-id attribute must be absent when no collection_id is given."""
    html = map_html(_spec())
    assert "collection-id" not in html
    assert "terra-map" in html


def test_map_card_embed_height():
    """Height from MapSpec must appear on the Embed in the rendered card HTML."""
    html = PrefabApp(title="t", view=map_card(_spec(height=600))).html()
    assert "600px" in html


def test_map_card_renders_to_prefab():
    """map_card must produce a Card that renders inside a PrefabApp."""
    card = map_card(_spec(collection_id="C1-GES_DISC"))
    html = PrefabApp(title="t", view=card).html()
    assert "terra-map" in html


def test_map_card_includes_notes():
    """Notes and extra_notes must both appear in the rendered card."""
    card = map_card(_spec(notes=["A caveat"]), extra_notes=["Another"])
    html = PrefabApp(title="t", view=card).html()
    assert "caveat" in html and "Another" in html


def test_map_card_no_notes_when_empty():
    """Card without notes must still include the terra-map element."""
    card = map_card(_spec())
    html = PrefabApp(title="t", view=card).html()
    assert "terra-map" in html


def test_map_html_layer_without_js_key_is_skipped():
    """A layer dict missing 'js' must not generate an addLayer call."""
    spec = _spec(layers=[{"name": "no-js-key"}])
    assert "addLayer" not in map_html(spec)


def test_map_html_layer_with_js_generates_script():
    """A layer dict with 'js' must produce an addLayer call in a <script> block."""
    spec = _spec(layers=[{"js": "new ol.layer.Vector({})", "name": "my-layer"}])
    html = map_html(spec)
    assert "addLayer" in html
    assert "my-layer" in html


def test_time_series_card_renders_to_prefab():
    """time_series_card must produce a Card that renders inside a PrefabApp."""
    from datetime import datetime

    from util.visualization import SeriesSpec, TimeSeriesSpec, time_series_card

    spec = TimeSeriesSpec(
        title="TS",
        series=[SeriesSpec(name="a", points=[(datetime(2023, 1, 1), 1.0)])],
    )
    html = PrefabApp(title="t", view=time_series_card(spec)).html()
    assert "LineChart" in html
