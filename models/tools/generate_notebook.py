"""Pydantic input params for the generate_notebook tool."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field


# ── input param type aliases ───────────────────────────────────────────────

CollectionIdsParam = Annotated[
    list[str],
    Field(
        description=(
            "CMR collection concept IDs to include in the notebook, e.g. "
            '["C2036882064-POCLOUD"]. Pass all concept IDs from the prior '
            "get_collections / get_granules search."
        ),
        min_length=1,
    ),
]

TemporalStartParam = Annotated[
    str | None,
    Field(
        default=None,
        description='ISO 8601 start date used in the prior search, e.g. "2024-01-01".',
    ),
]

TemporalEndParam = Annotated[
    str | None,
    Field(
        default=None,
        description='ISO 8601 end date used in the prior search, e.g. "2024-01-31".',
    ),
]

BoundingBoxParam = Annotated[
    list[float] | None,
    Field(
        default=None,
        description=(
            "Bounding box [west, south, east, north] from the prior search. "
            "Maps directly to earthaccess bounding_box parameter."
        ),
        min_length=4,
        max_length=4,
    ),
]

ShortNamesParam = Annotated[
    list[str] | None,
    Field(
        default=None,
        description=(
            "Optional short_name for each collection_id (same order). "
            "Included as inline code comments to improve readability."
        ),
    ),
]

CloudHostedParam = Annotated[
    bool | None,
    Field(
        default=None,
        description=(
            "Pass True if the collections are cloud-hosted (NASA Earthdata Cloud). "
            "Omit if unknown or mixed."
        ),
    ),
]

HarmonyDownloadUrlsParam = Annotated[
    list[str] | None,
    Field(
        default=None,
        description=(
            "Direct download URLs returned by get_transformation_job_status. "
            "When provided, a second download cell is added for Harmony-transformed files."
        ),
    ),
]

NotebookTitleParam = Annotated[
    str | None,
    Field(
        default=None,
        description="Optional title for the generated notebook.",
        max_length=200,
    ),
]
