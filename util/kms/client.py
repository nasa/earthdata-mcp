"""NASA KMS (Keyword Management System) API client."""

import logging
import os
from urllib.parse import quote

import requests

logger = logging.getLogger(__name__)

CMR_URL = os.environ.get("CMR_URL", "https://cmr.earthdata.nasa.gov")
KMS_BASE_URL = f"{CMR_URL}/kms"


def search_kms_pattern(
    query: str,
    scheme: str | None = None,
    page_size: int = 10,
    page_num: int = 1
) -> tuple[list[dict], int]:
    """
    Search KMS across all schemes or a specific scheme using a pattern match.

    This performs a live, un-cached query against the KMS REST API.
    The pattern endpoints perform substring matching by default.

    Args:
        query: The substring pattern to search for (e.g., 'moisture').
        scheme: Optional KMS scheme (e.g., 'sciencekeywords') to restrict results.
        page_size: The number of keywords to return in a page.
        page_num: The page number to start at for pagination purposes.

    Returns:
        List of matching concept dictionaries containing uuid, prefLabel,
        definitions, and scheme. Returns an empty list if no matches found.

    Raises:
        requests.RequestException: If the KMS API request fails.
    """
    encoded_query = quote(query, safe="")

    # Handle page_size=0 by setting page_size to 1 and not returning any data.
    # This is needed because KMS returns an error if page_size is 0.
    page_size_zero = False
    if page_size == 0:
        page_size = 1
        page_size_zero = True

    if scheme:
        encoded_scheme = quote(scheme, safe="")
        url = f"{KMS_BASE_URL}/concepts/concept_scheme/{encoded_scheme}/pattern/{encoded_query}?page_size={page_size}&page_num={page_num}"
    else:
        url = f"{KMS_BASE_URL}/concepts/pattern/{encoded_query}?page_size={page_size}&page_num={page_num}"

    response = requests.get(url, params={"format": "json"}, timeout=10)
    response.raise_for_status()
    data = response.json()

    # The API includes a 'hits' field at the top level
    total_hits = data.get("hits", 0)

    if total_hits == 0:
        return [], 0

    if page_size_zero:
        return [], total_hits
    else:
        return data.get("concepts", []), total_hits
