"""Tests for the sample_cog_timeseries MCP tool."""

import importlib
from unittest.mock import MagicMock

import pytest
from fastmcp.exceptions import ToolError

from util.cmr.client import CMRSearchResponse


def _load_tool():
    return importlib.import_module("tools.sample_cog_timeseries.tool")


def _make_hls_item(granule_ur: str, date: str, band: str = "B04") -> dict:
    """Minimal HLS UMM granule item with band + Fmask RelatedUrls."""
    base = f"https://data.lpdaac.earthdatacloud.nasa.gov/HLSS30/{granule_ur}"
    return {
        "meta": {"concept-id": f"G-{granule_ur}", "parent-collection-id": "C2021957295-LPCLOUD"},
        "umm": {
            "GranuleUR": granule_ur,
            "TemporalExtent": {
                "RangeDateTime": {
                    "BeginningDateTime": f"{date}T00:00:00Z",
                    "EndingDateTime": f"{date}T23:59:59Z",
                }
            },
            "RelatedUrls": [
                {
                    "URLContentType": "DistributionURL",
                    "Type": "GET DATA",
                    "URL": f"{base}.{band}.tif",
                },
                {
                    "URLContentType": "DistributionURL",
                    "Type": "GET DATA",
                    "URL": f"{base}.Fmask.tif",
                },
            ],
        },
    }


def _fake_access_token(token="test-token"):
    mock_token = MagicMock()
    mock_token.token = token
    return mock_token


class TestSampleCogTimeseriesValidation:
    def test_lon_out_of_range_raises(self):
        tool = _load_tool()
        with pytest.raises(ToolError, match="lon"):
            tool.sample_cog_timeseries(lon=200.0, lat=0.0, start="2026-01-01", end="2026-01-31")

    def test_lat_out_of_range_raises(self):
        tool = _load_tool()
        with pytest.raises(ToolError, match="lat"):
            tool.sample_cog_timeseries(lon=0.0, lat=100.0, start="2026-01-01", end="2026-01-31")

    def test_start_after_end_raises(self):
        tool = _load_tool()
        with pytest.raises(ToolError):
            tool.sample_cog_timeseries(lon=0.0, lat=0.0, start="2026-06-01", end="2026-01-01")

    def test_date_range_exceeds_two_years_raises(self):
        tool = _load_tool()
        with pytest.raises(ToolError, match="2 years"):
            tool.sample_cog_timeseries(lon=0.0, lat=0.0, start="2020-01-01", end="2026-01-01")

    def test_invalid_date_format_raises(self):
        tool = _load_tool()
        with pytest.raises(ToolError):
            tool.sample_cog_timeseries(lon=0.0, lat=0.0, start="not-a-date", end="2026-01-31")


class TestSampleCogTimeseriesNoResults:
    def test_empty_cmr_response_returns_empty_series(self, monkeypatch):
        tool = _load_tool()
        page = CMRSearchResponse(items=[], total_hits=0, took_ms=5, search_after=None, page_size=0)

        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([page]))

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-01", end="2026-12-31"
        )

        assert output["series"] == []
        assert output["summary"]["granules_found"] == 0

    def test_no_cmr_page_returns_empty_series(self, monkeypatch):
        tool = _load_tool()
        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([]))

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-01", end="2026-12-31"
        )

        assert output["series"] == []
        assert output["summary"]["granules_found"] == 0


class TestSampleCogTimeseriesHappyPath:
    def _setup_pixel_read(self, monkeypatch, tool, raw_band=221, fmask_byte=0):
        """Monkeypatch CMR + pixel reader for a single-granule happy-path test."""
        item = _make_hls_item("HLS.S30.T56LPN.2026342T235739.v2.0", "2026-12-08")
        page = CMRSearchResponse(
            items=[item], total_hits=1, took_ms=10, search_after=None, page_size=1
        )
        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([page]))
        monkeypatch.setattr(
            "util.cog.reader.sample_band_and_fmask",
            lambda *a, **k: (raw_band, fmask_byte, 0.0001, 0.0, -9999.0),
        )
        monkeypatch.setattr(
            tool,
            "sample_band_and_fmask",
            lambda *a, **k: (raw_band, fmask_byte, 0.0001, 0.0, -9999.0),
        )
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.get_access_token",
            lambda: _fake_access_token(),
        )
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.make_authed_client",
            lambda token: MagicMock(),
        )

    def test_clear_pixel_returned_as_reflectance(self, monkeypatch):
        tool = _load_tool()
        self._setup_pixel_read(monkeypatch, tool, raw_band=221, fmask_byte=0)

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-07", end="2026-12-09"
        )

        assert output["summary"]["granules_found"] == 1
        assert len(output["series"]) == 1
        entry = output["series"][0]
        assert entry["date"] == "2026-12-08"
        assert entry["value"] == pytest.approx(0.0221, abs=1e-6)
        assert entry["reason"] is None

    def test_cloudy_pixel_masked_when_mask_true(self, monkeypatch):
        tool = _load_tool()
        # Fmask byte 0b00000010 = cloud
        self._setup_pixel_read(monkeypatch, tool, raw_band=221, fmask_byte=0b00000010)

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-07", end="2026-12-09", mask=True
        )

        entry = output["series"][0]
        assert entry["value"] is None
        assert entry["reason"] == "cloud"
        assert output["summary"]["masked"] == 1

    def test_cloudy_pixel_not_masked_when_mask_false(self, monkeypatch):
        tool = _load_tool()
        self._setup_pixel_read(monkeypatch, tool, raw_band=221, fmask_byte=0b00000010)

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-07", end="2026-12-09", mask=False
        )

        entry = output["series"][0]
        assert entry["value"] == pytest.approx(0.0221, abs=1e-6)

    def test_nodata_pixel_returned_as_null(self, monkeypatch):
        tool = _load_tool()
        # raw_band == nodata (-9999)
        self._setup_pixel_read(monkeypatch, tool, raw_band=-9999, fmask_byte=0)

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-07", end="2026-12-09"
        )

        entry = output["series"][0]
        assert entry["value"] is None
        assert entry["reason"] == "nodata"

    def test_outside_footprint_counted_in_summary(self, monkeypatch):
        tool = _load_tool()
        item = _make_hls_item("HLS.S30.T56LPN.2026342T235739.v2.0", "2026-12-08")
        page = CMRSearchResponse(
            items=[item], total_hits=1, took_ms=10, search_after=None, page_size=1
        )
        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([page]))
        # sample_band_and_fmask returns (None, None, ...) for outside footprint
        monkeypatch.setattr(
            tool,
            "sample_band_and_fmask",
            lambda *a, **k: (None, None, 0.0001, 0.0, -9999.0),
        )
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.get_access_token",
            lambda: _fake_access_token(),
        )
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.make_authed_client",
            lambda token: MagicMock(),
        )

        output = tool.sample_cog_timeseries(lon=0.0, lat=0.0, start="2026-12-07", end="2026-12-09")

        assert output["series"] == []
        assert output["summary"]["outside_footprint"] == 1


class TestSampleCogTimeseriesFailureIsolation:
    def test_one_read_error_does_not_fail_other_dates(self, monkeypatch):
        tool = _load_tool()
        items = [
            _make_hls_item("HLS.S30.T56LPN.2026340T235739.v2.0", "2026-12-06"),
            _make_hls_item("HLS.S30.T56LPN.2026342T235739.v2.0", "2026-12-08"),
        ]
        page = CMRSearchResponse(
            items=items, total_hits=2, took_ms=10, search_after=None, page_size=2
        )
        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([page]))

        call_count = {"n": 0}

        def selective_fail(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise RuntimeError("Simulated network failure")
            return (221, 0, 0.0001, 0.0, -9999.0)

        monkeypatch.setattr(tool, "sample_band_and_fmask", selective_fail)
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.get_access_token",
            lambda: _fake_access_token(),
        )
        monkeypatch.setattr(
            "tools.sample_cog_timeseries.tool.make_authed_client",
            lambda token: MagicMock(),
        )

        output = tool.sample_cog_timeseries(
            lon=154.8108, lat=-11.4087, start="2026-12-05", end="2026-12-09"
        )

        # One entry with read_error, one with valid reflectance
        values = [e["value"] for e in output["series"]]
        assert None in values  # the failed one
        assert any(v is not None for v in values)  # the successful one


class TestSampleCogTimeseriesCmrError:
    def test_cmr_error_raises_tool_error(self, monkeypatch):
        tool = _load_tool()
        from util.cmr.client import CMRError

        def raise_cmr(**_):
            raise CMRError("CMR unavailable")
            yield

        monkeypatch.setattr(tool, "search_cmr", raise_cmr)

        with pytest.raises(ToolError, match="CMRError"):
            tool.sample_cog_timeseries(
                lon=154.8108, lat=-11.4087, start="2026-12-01", end="2026-12-31"
            )

    def test_too_many_granules_raises_tool_error(self, monkeypatch):
        tool = _load_tool()
        # Return 401 items (> _MAX_GRANULES=400)
        items = [
            _make_hls_item(f"HLS.S30.T56LPN.{i:04d}", f"2026-01-{(i % 28) + 1:02d}")
            for i in range(401)
        ]
        page = CMRSearchResponse(
            items=items, total_hits=401, took_ms=10, search_after=None, page_size=401
        )
        monkeypatch.setattr(tool, "search_cmr", lambda **_: iter([page]))

        with pytest.raises(ToolError, match="TooManyGranules"):
            tool.sample_cog_timeseries(
                lon=154.8108, lat=-11.4087, start="2025-01-01", end="2026-12-31"
            )


class TestSelectUrls:
    def test_selects_correct_band_and_fmask(self):
        tool = _load_tool()
        related_urls = [
            {"URL": "https://example.com/HLS.S30.v2.0.B02.tif", "Type": "GET DATA"},
            {"URL": "https://example.com/HLS.S30.v2.0.B04.tif", "Type": "GET DATA"},
            {"URL": "https://example.com/HLS.S30.v2.0.Fmask.tif", "Type": "GET DATA"},
        ]
        band_url, fmask_url = tool._select_urls(related_urls, "B04")
        assert band_url == "https://example.com/HLS.S30.v2.0.B04.tif"
        assert fmask_url == "https://example.com/HLS.S30.v2.0.Fmask.tif"

    def test_missing_band_returns_none(self):
        tool = _load_tool()
        related_urls = [
            {"URL": "https://example.com/HLS.S30.v2.0.Fmask.tif", "Type": "GET DATA"},
        ]
        band_url, fmask_url = tool._select_urls(related_urls, "B04")
        assert band_url is None
        assert fmask_url is not None

    def test_empty_related_urls_returns_nones(self):
        tool = _load_tool()
        band_url, fmask_url = tool._select_urls([], "B04")
        assert band_url is None
        assert fmask_url is None
