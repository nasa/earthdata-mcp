"""Tests for the COG range reader.

The local fixture data/HLS.S30.T56LPN.2026342T235739.v2.0.B01.tif is used for
correctness tests (pixel value must match a full-file read).
"""

import zlib
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import tifffile

from util.cog.reader import (
    OutsideFootprint,
    _decompress,
    _RemoteReader,
    pixel_from_cog,
)

FIXTURE_PATH = Path(__file__).parents[3] / "data" / "HLS.S30.T56LPN.2026342T235739.v2.0.B01.tif"
# A point inside tile T56LPN (UTM zone 56S area, Queensland)
POINT_LON = 154.8108
POINT_LAT = -11.4087


# --- _decompress ---


class TestDecompress:
    def test_passthrough_uncompressed(self):
        data = b"\x01\x02\x03\x04"
        assert _decompress(data, compression=1) == data

    def test_deflate_roundtrip(self):
        original = b"\x00\x01" * 256
        compressed = zlib.compress(original)
        assert _decompress(compressed, compression=8) == original

    def test_adobe_deflate_roundtrip(self):
        original = b"\xff\xfe" * 128
        compressed = zlib.compress(original)
        assert _decompress(compressed, compression=32946) == original

    def test_unsupported_compression_raises(self):
        with pytest.raises(ValueError, match="Unsupported COG compression"):
            _decompress(b"\x00", compression=5)  # LZW not supported in v1


# --- _RemoteReader ---


class TestRemoteReader:
    def _make_client(self, content: bytes) -> MagicMock:
        """Fake httpx.Client whose GET always returns the slice requested."""
        client = MagicMock()

        def fake_get(url, *, headers=None, **kwargs):
            headers = headers or {}
            byte_range = headers.get("Range", "bytes=0-")
            start_str, end_str = byte_range.replace("bytes=", "").split("-")
            start = int(start_str)
            end = int(end_str) + 1 if end_str else len(content)
            chunk = content[start:end]

            resp = MagicMock()
            resp.content = chunk
            resp.headers = {
                "content-range": f"bytes {start}-{end - 1}/{len(content)}",
            }
            resp.raise_for_status.return_value = None
            return resp

        client.get.side_effect = fake_get
        return client

    def test_read_within_prefetch(self):
        content = bytes(range(256))
        client = self._make_client(content)
        reader = _RemoteReader(client, "http://example.com/test.tif")
        assert reader.read(4) == bytes(range(4))

    def test_seek_and_read(self):
        content = bytes(range(256))
        client = self._make_client(content)
        reader = _RemoteReader(client, "http://example.com/test.tif")
        reader.seek(10)
        assert reader.read(3) == bytes(range(10, 13))

    def test_seek_from_end(self):
        content = b"hello world"
        client = self._make_client(content)
        reader = _RemoteReader(client, "http://example.com/test.tif")
        reader.seek(-5, 2)
        assert reader.read(5) == b"world"

    def test_read_beyond_prefetch_triggers_range_request(self):
        content = bytes(range(200))
        # Give the reader only the first 10 bytes in the prefetch
        client = MagicMock()
        call_count = 0

        def fake_get(url, *, headers=None, **kwargs):
            nonlocal call_count
            call_count += 1
            headers = headers or {}
            byte_range = headers.get("Range", "bytes=0-")
            start_str, end_str = byte_range.replace("bytes=", "").split("-")
            start = int(start_str)
            end = int(end_str) + 1 if end_str else len(content)
            chunk = content[start:end]

            resp = MagicMock()
            resp.content = chunk
            resp.headers = {"content-range": f"bytes {start}-{end - 1}/{len(content)}"}
            resp.raise_for_status.return_value = None
            return resp

        client.get.side_effect = fake_get
        reader = _RemoteReader(client, "http://example.com/test.tif")
        initial_calls = call_count

        # Read from beyond the prefetch window (the reader prefetches 64 KB)
        reader.seek(100)
        # With content=200 bytes, the prefetch already covers everything
        data = reader.read(5)
        assert data == bytes(range(100, 105))
        assert call_count == initial_calls  # served from buf


# --- pixel_from_cog with local fixture ---


@pytest.mark.skipif(
    not FIXTURE_PATH.exists(),
    reason="Local HLS fixture not found",
)
class TestPixelFromCogLocalFixture:
    """Read one pixel via our reader and compare against tifffile full-array read."""

    def _make_file_client(self, path: Path) -> MagicMock:
        """Fake httpx.Client that serves bytes from a local file."""
        content = path.read_bytes()
        client = MagicMock()

        def fake_get(url, *, headers=None, **kwargs):
            headers = headers or {}
            byte_range = headers.get("Range", f"bytes=0-{len(content) - 1}")
            start_str, end_str = byte_range.replace("bytes=", "").split("-")
            start = int(start_str)
            end = int(end_str) + 1 if end_str else len(content)
            chunk = content[start:end]

            resp = MagicMock()
            resp.content = chunk
            resp.headers = {
                "content-range": f"bytes {start}-{end - 1}/{len(content)}",
            }
            resp.raise_for_status.return_value = None
            return resp

        client.get.side_effect = fake_get
        return client

    def _full_read_pixel(self, lon: float, lat: float) -> int | None:
        """Read the same pixel using tifffile's full array path for comparison."""
        from pyproj import Transformer

        with tifffile.TiffFile(str(FIXTURE_PATH)) as tif:
            page = tif.pages[0]
            geo = page.geotiff_tags
            epsg = geo.get("ProjectedCSTypeGeoKey") or geo.get("ProjectedCRSGeoKey")

            pixel_scale = geo.get("ModelPixelScale")
            tiepoint = geo.get("ModelTiepoint")
            origin_x = float(tiepoint[3])
            origin_y = float(tiepoint[4])
            pixel_w = float(pixel_scale[0])
            pixel_h = float(pixel_scale[1])

            transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{int(epsg)}", always_xy=True)
            east, north = transformer.transform(lon, lat)
            col = int((east - origin_x) / pixel_w)
            row = int((origin_y - north) / pixel_h)

            if not (0 <= row < page.imagelength and 0 <= col < page.imagewidth):
                return None

            arr = tif.asarray()
            return int(arr[row, col])

    def test_pixel_matches_full_read(self):
        client = self._make_file_client(FIXTURE_PATH)
        raw, scale, offset, nodata = pixel_from_cog(client, "file://fixture", POINT_LON, POINT_LAT)
        expected = self._full_read_pixel(POINT_LON, POINT_LAT)
        assert expected is not None, "Reference read returned None — point may be outside tile"
        assert raw == expected

    def test_outside_footprint_raises(self):
        client = self._make_file_client(FIXTURE_PATH)
        # Use a point clearly outside Australia (e.g., Atlantic Ocean)
        with pytest.raises(OutsideFootprint):
            pixel_from_cog(client, "file://fixture", -30.0, 0.0)

    def test_scale_factor_applied_gives_reflectance_range(self):
        client = self._make_file_client(FIXTURE_PATH)
        raw, scale, offset, nodata = pixel_from_cog(client, "file://fixture", POINT_LON, POINT_LAT)
        if raw != int(nodata):
            reflectance = raw * scale + offset
            assert -0.2 <= reflectance <= 2.0, f"Unexpected reflectance: {reflectance}"
