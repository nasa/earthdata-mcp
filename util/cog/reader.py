"""Range-request COG pixel reader: tifffile + httpx + pyproj (no GDAL)."""

import io
import logging
import xml.etree.ElementTree as ET
import zlib

import numpy as np
import tifffile

# Used for CRS transformation from lon/lat to file CRS
from pyproj import Transformer

logger = logging.getLogger(__name__)

_HEADER_PREFETCH = 65536  # 64 KB covers HLS IFD + tile offset arrays


class OutsideFootprint(Exception):
    """Point does not fall within the raster extent."""


class _RemoteReader(io.RawIOBase):
    """Seekable byte stream over HTTP range requests with header prefetch.

    Prefetches the first 64 KB on construction (covers the COG IFD).
    Reads beyond the prefetch window trigger single targeted range requests.
    """

    def __init__(self, client, url: str):
        self._client = client
        self._url = url
        self._pos = 0

        resp = client.get(url, headers={"Range": f"bytes=0-{_HEADER_PREFETCH - 1}"})
        resp.raise_for_status()
        self._buf = resp.content

        content_range = resp.headers.get("content-range", "")
        if "/" in content_range:
            self._size = int(content_range.split("/")[-1])
        else:
            # Server didn't return Content-Range; fall back to response length
            self._size = len(self._buf)

    def _fetch(self, start: int, length: int) -> bytes:
        if length <= 0:
            return b""
        end = min(start + length, self._size)
        if start >= self._size:
            return b""
        # Serve from prefetch buffer when possible
        if end <= len(self._buf):
            return self._buf[start:end]
        resp = self._client.get(self._url, headers={"Range": f"bytes={start}-{end - 1}"})
        resp.raise_for_status()
        return resp.content

    def readinto(self, b):
        data = self._fetch(self._pos, len(b))
        n = len(data)
        b[:n] = data
        self._pos += n
        return n

    def read(self, n=-1):
        if n < 0:
            n = max(0, self._size - self._pos)
        data = self._fetch(self._pos, n)
        self._pos += len(data)
        return data

    def seek(self, pos: int, whence: int = 0) -> int:
        if whence == 0:
            self._pos = pos
        elif whence == 1:
            self._pos += pos
        elif whence == 2:
            self._pos = self._size + pos
        return self._pos

    def tell(self) -> int:
        return self._pos

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True


def _epsg_from_page(page: tifffile.TiffPage) -> int:
    """Extract the EPSG code from a TiffPage's GeoTIFF tags."""
    geo = page.geotiff_tags
    # GeoTIFF 1.0: ProjectedCSTypeGeoKey (3072) holds the EPSG code for projected CRS
    epsg = geo.get("ProjectedCSTypeGeoKey") or geo.get("ProjectedCRSGeoKey")
    if epsg and epsg != 32767:  # 32767 = user-defined
        return int(epsg)

    # Geographic CRS fallback
    epsg = geo.get("GeographicTypeGeoKey") or geo.get("GeodeticCRSGeoKey")
    if epsg and epsg != 32767:
        return int(epsg)

    raise ValueError(f"Cannot determine CRS EPSG from GeoTIFF tags: {dict(geo)}")


def _geotransform_from_page(page: tifffile.TiffPage) -> tuple[float, float, float, float]:
    """Return (origin_x, origin_y, pixel_width, pixel_height) from TIFF tags."""
    geo = page.geotiff_tags

    pixel_scale = geo.get("ModelPixelScale")
    tiepoint = geo.get("ModelTiepoint")

    if pixel_scale is None or tiepoint is None:
        raise ValueError("Missing ModelPixelScale or ModelTiepoint TIFF tags")

    # pixel_scale: (ScaleX, ScaleY, ScaleZ); ScaleY is positive, Y decreases south
    pixel_width = float(pixel_scale[0])
    pixel_height = float(pixel_scale[1])

    # tiepoint: (I, J, K, X, Y, Z) for first (usually only) tiepoint
    origin_x = float(tiepoint[3])
    origin_y = float(tiepoint[4])

    return origin_x, origin_y, pixel_width, pixel_height


def _extract_gdal_meta(tags: dict) -> tuple[float, float, float]:
    """Parse GDAL XML metadata tag for scale_factor, add_offset, and nodata.

    Returns (scale_factor, add_offset, nodata). Falls back to HLS v2.0 defaults
    if the tag is absent or the XML cannot be parsed.
    """
    HLS_SCALE = 0.0001
    HLS_OFFSET = 0.0
    HLS_NODATA = -9999.0

    gdal_meta_tag = tags.get(42112)
    if gdal_meta_tag is None:
        return HLS_SCALE, HLS_OFFSET, HLS_NODATA

    try:
        root = ET.fromstring(gdal_meta_tag.value)
        items = {item.get("name"): item.text for item in root.iter("Item")}
        scale = float(items.get("scale_factor") or HLS_SCALE)
        offset = float(items.get("add_offset") or HLS_OFFSET)
        nodata = float(items.get("_FillValue") or HLS_NODATA)
        return scale, offset, nodata
    except Exception:  # pragma: no cover – parsing best-effort
        return HLS_SCALE, HLS_OFFSET, HLS_NODATA


def _decompress(data: bytes, compression: int) -> bytes:
    """Decompress a raw TIFF tile segment.

    HLS v2.0 uses DEFLATE (8) or ADOBE_DEFLATE (32946). Uncompressed (1) is
    passed through. Other codecs are not supported in v1.
    """
    if compression == 1:  # No compression
        return data
    if compression in (8, 32946):  # DEFLATE / ADOBE_DEFLATE
        return zlib.decompress(data)
    raise ValueError(f"Unsupported COG compression: {compression}")


def pixel_from_cog(client, url: str, lon: float, lat: float) -> tuple[int, float, float, float]:
    """Read a single raw pixel from a remote COG at (lon, lat).

    Returns (raw_pixel, scale_factor, add_offset, nodata).
    Raises OutsideFootprint when the point falls outside the raster extent.
    """
    reader = _RemoteReader(client, url)

    with tifffile.TiffFile(reader) as tif:
        page = tif.pages[0]

        epsg = _epsg_from_page(page)
        origin_x, origin_y, pixel_width, pixel_height = _geotransform_from_page(page)
        scale_factor, add_offset, nodata = _extract_gdal_meta(page.tags)

        tile_w = page.tilewidth
        tile_h = page.tilelength
        img_w = page.imagewidth
        img_h = page.imagelength
        dtype = page.dtype
        compression = page.compression

        raw_offsets = page.tags.get(324)
        raw_bytecounts = page.tags.get(325)
        if raw_offsets is None or raw_bytecounts is None:
            raise ValueError("Missing TileOffsets or TileByteCounts tags")

        tile_offsets = raw_offsets.value
        tile_bytecounts = raw_bytecounts.value
        if isinstance(tile_offsets, int):
            tile_offsets = (tile_offsets,)
        if isinstance(tile_bytecounts, int):
            tile_bytecounts = (tile_bytecounts,)

    # Transform lon/lat to file CRS
    transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    east, north = transformer.transform(lon, lat)

    # Pixel coordinates (origin at upper-left)
    col = int((east - origin_x) / pixel_width)
    row = int((origin_y - north) / pixel_height)

    if not (0 <= row < img_h and 0 <= col < img_w):
        raise OutsideFootprint(f"({lon}, {lat}) maps to ({row}, {col}), outside ({img_h}, {img_w})")

    # Find which tile contains this pixel
    tiles_across = (img_w + tile_w - 1) // tile_w
    tile_col = col // tile_w
    tile_row = row // tile_h
    tile_index = tile_row * tiles_across + tile_col

    tile_offset = tile_offsets[tile_index]
    tile_bytecount = tile_bytecounts[tile_index]

    # Fetch and decode just this tile
    compressed = reader._fetch(tile_offset, tile_bytecount)
    raw_bytes = _decompress(compressed, compression)
    arr = np.frombuffer(raw_bytes, dtype=dtype).reshape(tile_h, tile_w)

    px_row = row % tile_h
    px_col = col % tile_w
    raw_value = int(arr[px_row, px_col])

    return raw_value, scale_factor, add_offset, nodata


def sample_band_and_fmask(
    client, band_url: str, fmask_url: str, lon: float, lat: float
) -> tuple[int | None, str | None, float, float, float]:
    """Read band pixel and Fmask byte at (lon, lat) from a granule's two COGs.

    Returns (raw_band_value, fmask_byte, scale_factor, add_offset, nodata).
    Returns (None, None, ...) when the point is outside the raster footprint.
    """
    try:
        raw_band, scale, offset, nodata = pixel_from_cog(client, band_url, lon, lat)
    except OutsideFootprint:
        return None, None, 0.0001, 0.0, -9999.0

    try:
        raw_fmask, _, _, _ = pixel_from_cog(client, fmask_url, lon, lat)
        fmask_byte = raw_fmask
    except OutsideFootprint:
        fmask_byte = None

    return raw_band, fmask_byte, scale, offset, nodata
