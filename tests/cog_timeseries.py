"""Plot a simple time series of one point from a stack of HLS COG GeoTIFFs.

Usage:
    python cog_timeseries.py LON LAT file1.tif file2.tif ...
    python cog_timeseries.py 153.0 -22.5 "data/*.B01.tif"

Works with local paths or remote URLs (https://, s3://) - for a COG, rasterio
only downloads the small tile containing the point via HTTP range requests.

Requires: pip install rasterio matplotlib
"""

import glob
import re
import sys
from datetime import datetime

import matplotlib.pyplot as plt
import numpy as np
import rasterio
from rasterio.warp import transform


def acquisition_date(path):
    """HLS names look like HLS.S30.T56LPN.2026342T235739.v2.0.B01.tif -> YYYYDDD."""
    m = re.search(r"\.(\d{4})(\d{3})T\d{6}\.", path)
    return datetime.strptime(m.group(1) + m.group(2), "%Y%j")


def sample_point(path, lon, lat):
    """Read a single pixel (scaled to reflectance) at lon/lat; None if nodata/outside."""
    with rasterio.open(path) as src:
        x, y = transform("EPSG:4326", src.crs, [lon], [lat])
        row, col = src.index(x[0], y[0])
        if not (0 <= row < src.height and 0 <= col < src.width):
            return None
        val = src.read(1, window=((row, row + 1), (col, col + 1)), masked=True)[0, 0]
        if np.ma.is_masked(val):
            return None
        return float(val) * src.scales[0] + src.offsets[0]


def main():
    lon, lat = float(sys.argv[1]), float(sys.argv[2])
    paths = sorted(p for arg in sys.argv[3:] for p in (glob.glob(arg) or [arg]))

    points = [(acquisition_date(p), sample_point(p, lon, lat)) for p in paths]
    points = sorted((d, v) for d, v in points if v is not None)
    if not points:
        sys.exit("No valid pixels found at that location.")
    dates, values = zip(*points)

    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(dates, values, marker="o")
    ax.set(
        title=f"HLS reflectance at ({lon:.4f}, {lat:.4f})",
        xlabel="Date",
        ylabel="Surface reflectance",
    )
    ax.grid(alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig("timeseries.png", dpi=150)
    plt.show()


if __name__ == "__main__":
    main()
