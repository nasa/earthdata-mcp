"""Direct KMS keyword search tool."""

import logging

import requests
from fastmcp.exceptions import ToolError
from langfuse import observe

from models.pagination import (
    CursorParam,
    LimitParam,
)
from models.tools.cmr_search import SearchStatus
from models.tools.get_keywords import GetKeywordsInput, GetKeywordsOutput, KeywordResult
from util.kms.client import search_kms_pattern
from util.langfuse import trace_update
from util.pagination import apply_field_filter, encode_cursor, resolve_cursor

logger = logging.getLogger(__name__)

_MANDATORY_FIELDS = frozenset({"uuid"})


@observe(name="get_keywords")
def get_keywords(  # pylint: disable=too-many-return-statements
    query: str,
    scheme: str | None = None,
    limit: LimitParam = 10,
    cursor: CursorParam = None,
    fields: list[str] | None = None,
) -> dict:
    """Search NASA's Keyword Management System (KMS) for vocabulary terms.

    This tool performs a live pattern search against the KMS API and extracts
    the preferred labels and definitions. These terms are highly useful for
    constructing accurate searches using the get_collections tool.

    Pagination: KMS returns all matching concepts in one response; slicing is
    performed in-memory. total_hits always reflects the full result count.
    Pass the returned next_cursor into cursor to advance to the next page.
    Cursors are query-scoped: they lock in the original search parameters and cannot be reused
    across different tools or different queries. To change search parameters, start a new search
    without a cursor.
    """
    trace_update(
        tags=["kms", "keywords"],
        metadata={
            "query": query,
            "scheme": scheme,
        },
    )

    try:
        params = GetKeywordsInput(
            query=query,
            scheme=scheme,
            limit=limit,
            cursor=cursor,
            fields=fields or [],
        )
    except (ValueError, TypeError) as exc:
        logger.warning("get_keywords input validation failed: %s", exc)
        raise ToolError(f"get_keywords {type(exc).__name__}: {str(exc)}") from exc

    offset = 0
    page_num = 1
    query = params.query
    scheme = params.scheme
    if params.cursor:
        try:
            cursor_value = resolve_cursor(params.cursor, "kms")
            offset = cursor_value.get("offset", 0)
            cursor_limit = cursor_value.get("limit", 10)
            cursor_query = cursor_value.get("query")
            cursor_scheme = cursor_value.get("scheme")

            if (cursor_query and cursor_query != params.query) or (cursor_scheme != params.scheme) or (cursor_limit != params.limit):
                raise ToolError(
                    "get_keywords CursorScopeError: Cursor parameters are query-scoped. "
                    "You cannot change search parameters or limits when paginating."
                )

            if not isinstance(offset, int) or not isinstance(cursor_limit, int) or offset < 0 or cursor_limit <= 0:
                raise ValueError("Cursor offset must be a non-negative integer and limit must be a positive integer.")
 
            page_num = offset // cursor_limit + 1
            query = cursor_query or params.query
            scheme = cursor_scheme or params.scheme

        except ValueError as exc:
            raise ToolError(f"get_keywords {type(exc).__name__}: {str(exc)}") from exc

    try:
        raw_concepts, total_hits = search_kms_pattern(query, scheme, limit, page_num)
    except requests.RequestException as exc:
        logger.error("Failed to fetch KMS keywords: %s", exc)
        raise ToolError(f"get_keywords RequestException: Failed to communicate with KMS API: {exc}") from exc
    except (ValueError, TypeError) as exc:
        logger.warning("KMS keyword fetch failed: %s", exc)
        raise ToolError(f"get_keywords {type(exc).__name__}: {str(exc)}") from exc
    except Exception as exc:  # pylint: disable=broad-exception-caught
        logger.exception("Unexpected error in get_keywords for query '%s': %s", params.query, exc)
        raise ToolError(
            "get_keywords InternalError: An unexpected error occurred while processing "
            "KMS keywords."
        ) from exc

    if total_hits == 0:
        return GetKeywordsOutput(
            status=SearchStatus.NO_RESULTS,
            total_hits=0,
            next_cursor=None,
            error_message=None,
            keywords=[],
        ).model_dump()

    next_cursor = (
        encode_cursor("kms", {"limit":params.limit, "offset": offset + params.limit, "query": query, "scheme": scheme})
        if params.limit > 0 and offset + params.limit < total_hits
        else None
    )

    keywords = []
    for concept in raw_concepts:
        definition_text = None
        if (
            concept.get("definitions")
            and isinstance(concept["definitions"], list)
            and isinstance(concept["definitions"][0], dict)
        ):
            definition_text = concept["definitions"][0].get("text")

        concept_scheme = concept.get("scheme", {})
        if not isinstance(concept_scheme, dict):
            concept_scheme = {}

        keywords.append(
            KeywordResult(
                uuid=concept.get("uuid", ""),
                prefLabel=concept.get("prefLabel", ""),
                scheme=concept_scheme,
                definition=definition_text,
            )
        )

    response_dict = GetKeywordsOutput(
        status=SearchStatus.SUCCESS,
        total_hits=total_hits,
        next_cursor=next_cursor,
        error_message=None,
        keywords=keywords,
    ).model_dump()

    if params.fields:
        apply_field_filter(response_dict["keywords"], params.fields, _MANDATORY_FIELDS)

    return response_dict
