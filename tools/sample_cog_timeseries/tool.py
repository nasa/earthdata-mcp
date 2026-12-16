"""sample_cog_timeseries MCP tool — HLS COG pixel time series via range reads."""

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_access_token
from langfuse import observe

from models.tools.sample_cog_timeseries import (
    BandParam,
    CollectionParam,
    EndParam,
    LatParam,
    LonParam,
    MaskParam,
    SampleCogTimeseriesInput,
    SampleCogTimeseriesOutput,
    SeriesEntry,
    StartParam,
    TimeseriesSummary,
)
from util.cmr.client import CMRError, search_cmr
from util.cmr.search_tools import format_temporal_range
from util.cog.auth import make_authed_client
from util.cog.fmask import decode_fmask
from util.cog.reader import OutsideFootprint, sample_band_and_fmask
from util.langfuse import trace_update

logger = logging.getLogger(__name__)

# HLS v2.0 collection concept IDs on LPCLOUD
# Verify at https://cmr.earthdata.nasa.gov/search/concepts/C<id>-LPCLOUD.json
_COLLECTION_IDS = {
    "HLSS30": "C2021957295-LPCLOUD",
    "HLSL30": "C2021957657-LPCLOUD",
}

_MAX_GRANULES = 400
_MAX_WORKERS = 8

# TEMPORARY: cap processing at 1 granule to gauge 502 error frequency.
# Remove once retry logic is implemented.
_DEBUG_GRANULE_LIMIT: int | None = 1


def _select_urls(related_urls: list[dict], band: str) -> tuple[str | None, str | None]:
    """Pick the HTTPS band and Fmask URLs from a granule's RelatedUrls list.

    S3 (s3://) URLs are skipped — v1 reads over HTTPS only so the EDL bearer
    token flow works without additional AWS credential exchange.
    """
    band_suffix = f".{band}.tif"
    fmask_suffix = ".Fmask.tif"
    band_url = None
    fmask_url = None

    for entry in related_urls:
        if not isinstance(entry, dict):
            continue
        url = entry.get("URL") or entry.get("URLValue") or ""
        if not url.startswith("https://"):
            continue
        if url.endswith(band_suffix):
            band_url = url
        elif url.endswith(fmask_suffix):
            fmask_url = url

    return band_url, fmask_url


def _process_granule(
    client: httpx.Client,
    granule_ur: str,
    date_str: str,
    band_url: str,
    fmask_url: str | None,
    lon: float,
    lat: float,
    band: str,
    apply_mask: bool,
) -> SeriesEntry:
    """Read one granule's pixel; never raises — returns a masked entry on failure."""
    try:
        raw_band, fmask_byte, scale, offset, nodata = sample_band_and_fmask(
            client, band_url, fmask_url or "", lon, lat
        )
    except OutsideFootprint:
        return None  # caller counts this in outside_footprint
    except Exception as exc:
        logger.warning("COG read error for %s [%s]: %s", granule_ur, type(exc).__name__, exc)
        return SeriesEntry(date=date_str, value=None, reason="read_error", granule=granule_ur)

    if raw_band is None:
        return None  # outside footprint

    # Nodata check
    if raw_band == int(nodata):
        return SeriesEntry(date=date_str, value=None, reason="nodata", granule=granule_ur)

    # Fmask masking
    if apply_mask and fmask_byte is not None:
        reason = decode_fmask(int(fmask_byte))
        if reason:
            return SeriesEntry(date=date_str, value=None, reason=reason, granule=granule_ur)

    value = round(float(raw_band) * scale + offset, 6)
    return SeriesEntry(date=date_str, value=value, granule=granule_ur)


@observe(name="sample_cog_timeseries")
def sample_cog_timeseries(
    lon: LonParam,
    lat: LatParam,
    start: StartParam,
    end: EndParam,
    collection: CollectionParam = "HLSS30",
    band: BandParam = "B04",
    mask: MaskParam = True,
) -> dict:
    """Sample a single-pixel HLS reflectance time series from remote COGs.

    For each HLS granule that covers the requested point and date range, reads
    one tile (256×256 pixels, ~100 KB) from the band and Fmask COGs via HTTP
    range requests. Returns surface-reflectance values (raw × 0.0001) sorted by
    date with cloudy/masked dates listed as null so gaps are visible.

    Authentication: uses the caller's NASA Earthdata Login OAuth token to follow
    LP DAAC redirects without downloading entire granules.

    Date range is capped at 2 years and 400 granules per call. Narrow the range
    if the tool rejects the request.
    """
    trace_update(
        tags=["cog", "hls", "time-series"],
        metadata={
            "collection": collection,
            "band": band,
            "lon": lon,
            "lat": lat,
            "start": start,
            "end": end,
        },
    )

    try:
        params = SampleCogTimeseriesInput(
            collection=collection,
            lon=lon,
            lat=lat,
            start=start,
            end=end,
            band=band,
            mask=mask,
        )
    except ValueError as exc:
        raise ToolError(f"sample_cog_timeseries ValidationError: {exc}") from exc

    # --- Step 1: CMR search ---
    collection_concept_id = _COLLECTION_IDS[params.collection]
    temporal = format_temporal_range(f"{params.start}T00:00:00Z", f"{params.end}T23:59:59Z")
    point_wkt = f"POINT({params.lon} {params.lat})"

    # Build spatial shapefile payload for POST search
    from util.cmr.search_tools import build_spatial_files

    files = build_spatial_files(point_wkt)
    search_params: dict = {
        "collection_concept_id": collection_concept_id,
        "temporal": temporal,
    }

    try:
        page = next(
            search_cmr(
                concept_type="granule",
                search_params=search_params,
                page_size=_MAX_GRANULES + 1,
                method="POST",
                files=files,
            ),
            None,
        )
    except CMRError as exc:
        raise ToolError(f"sample_cog_timeseries CMRError: {exc}") from exc
    except Exception as exc:
        raise ToolError(f"sample_cog_timeseries InternalError: {exc}") from exc

    if page is None or not page.items:
        return SampleCogTimeseriesOutput(
            collection=params.collection,
            band=params.band,
            location={"lon": params.lon, "lat": params.lat},
            series=[],
            summary=TimeseriesSummary(granules_found=0, valid=0, masked=0, outside_footprint=0),
        ).model_dump()

    if len(page.items) > _MAX_GRANULES:
        raise ToolError(
            f"sample_cog_timeseries TooManyGranules: {page.total_hits} granules match — "
            f"cap is {_MAX_GRANULES}. Narrow the date range or area."
        )

    # --- Step 2: Select band + Fmask URLs per granule ---
    granule_jobs = []
    for item in page.items:
        umm = item.get("umm", {})
        granule_ur = umm.get("GranuleUR") or item.get("meta", {}).get("concept-id", "unknown")

        # Date from temporal extent
        time_start = (
            umm.get("TemporalExtent", {}).get("RangeDateTime", {}).get("BeginningDateTime", "")
        )
        date_str = time_start[:10] if time_start else "unknown"

        related_urls = umm.get("RelatedUrls", [])
        band_url, fmask_url = _select_urls(related_urls, params.band)

        if not band_url:
            logger.debug("No URL for band %s in granule %s", params.band, granule_ur)
            continue

        granule_jobs.append((granule_ur, date_str, band_url, fmask_url))

    if _DEBUG_GRANULE_LIMIT is not None:
        granule_jobs = granule_jobs[:_DEBUG_GRANULE_LIMIT]
        logger.info(
            "DEBUG_GRANULE_LIMIT=%d active — processing %d of %d granules",
            _DEBUG_GRANULE_LIMIT,
            len(granule_jobs),
            len(page.items),
        )

    granules_found = len(page.items)

    if not granule_jobs:
        return SampleCogTimeseriesOutput(
            collection=params.collection,
            band=params.band,
            location={"lon": params.lon, "lat": params.lat},
            series=[],
            summary=TimeseriesSummary(
                granules_found=granules_found,
                valid=0,
                masked=0,
                outside_footprint=0,
                errors=["No matching band URLs found in any granule"],
            ),
        ).model_dump()

    # --- Steps 3–5: Parallel pixel reads ---
    token = get_access_token().token
    client = make_authed_client(token)

    series: list[SeriesEntry] = []
    errors: list[str] = []
    outside_footprint = 0
    masked = 0

    with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
        futures = {
            pool.submit(
                _process_granule,
                client,
                granule_ur,
                date_str,
                band_url,
                fmask_url,
                params.lon,
                params.lat,
                params.band,
                params.mask,
            ): granule_ur
            for (granule_ur, date_str, band_url, fmask_url) in granule_jobs
        }

        for future in as_completed(futures):
            granule_ur = futures[future]
            try:
                entry = future.result()
            except Exception as exc:
                errors.append(f"{granule_ur}: {exc}")
                continue

            if entry is None:
                outside_footprint += 1
                continue

            series.append(entry)
            if entry.value is None and entry.reason == "read_error":
                errors.append(f"{granule_ur}: read_error")
            elif entry.value is None:
                masked += 1

    client.close()

    series.sort(key=lambda e: e.date)
    valid = sum(1 for e in series if e.value is not None)

    return SampleCogTimeseriesOutput(
        collection=params.collection,
        band=params.band,
        location={"lon": params.lon, "lat": params.lat},
        series=series,
        summary=TimeseriesSummary(
            granules_found=granules_found,
            valid=valid,
            masked=masked,
            outside_footprint=outside_footprint,
            errors=errors if errors else [],
        ),
    ).model_dump()
