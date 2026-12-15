"""Tool: generate an earthaccess notebook and open it in JupyterLite (low-level MCP App)."""

from __future__ import annotations

from fastmcp.exceptions import ToolError
from fastmcp.tools.base import ToolResult
from mcp.types import TextContent
from pydantic import ValidationError

from models.tools.generate_notebook import (
    BoundingBoxParam,
    CloudHostedParam,
    CollectionIdsParam,
    HarmonyDownloadUrlsParam,
    NotebookTitleParam,
    ShortNamesParam,
    TemporalEndParam,
    TemporalStartParam,
)
from util.jupyterlite_app.notebook import build_ipynb_json, download_url, notebook_url
from util.notebook.app import APP_URI, app_config, app_html
from util.notebook.specs import NotebookSpec


def register_resources(mcp) -> None:
    """Serve the app page the tool's manifest points at (APP_URI)."""
    mcp.resource(APP_URI, app=app_config())(app_html)


def generate_notebook(
    collection_ids: CollectionIdsParam,
    temporal_start: TemporalStartParam = None,
    temporal_end: TemporalEndParam = None,
    bounding_box: BoundingBoxParam = None,
    short_names: ShortNamesParam = None,
    cloud_hosted: CloudHostedParam = None,
    harmony_download_urls: HarmonyDownloadUrlsParam = None,
    notebook_title: NotebookTitleParam = None,
) -> ToolResult:
    """Generate an exploratory earthaccess notebook for the given collections.

    Opens it in JupyterLite, which runs in the user's browser via WebAssembly (not on
    the server), and offers the .ipynb for download. Mostly metadata exploration; its
    final data-download section needs Earthdata Login and only works in local Jupyter.
    """
    try:
        spec = NotebookSpec(
            collection_ids=collection_ids,
            temporal_start=temporal_start,
            temporal_end=temporal_end,
            bounding_box=bounding_box,
            short_names=short_names,
            cloud_hosted=cloud_hosted,
            harmony_download_urls=harmony_download_urls,
            notebook_title=notebook_title,
        )
    except ValidationError as exc:
        raise ToolError(f"generate_notebook InvalidInput: {exc}") from exc

    url = notebook_url(spec)
    download = download_url(spec)
    lines = [
        f"Generated an exploratory notebook for {len(spec.collection_ids)} collection(s): "
        "granule counts, sizes, coverage, browse images and collection details. It runs in "
        "the user's browser via WebAssembly (no server compute). Its last section downloads "
        "data with earthaccess, which needs Earthdata Login and only works after downloading "
        "the notebook and running it in local Jupyter.",
        f"[Open the notebook]({url})",
    ]
    if download:
        lines.append(f"[Download the notebook ({spec.suggested_filename()})]({download})")

    return ToolResult(
        content=[TextContent(type="text", text="\n".join(lines))],
        structured_content={
            "title": spec.effective_title(),
            "notebook_url": url,
            "download_url": download,
            # Our JupyterLite build reports loading/started to the app (postbuild.py);
            # the public fallback site doesn't.
            "self_hosted": download is not None,
            "filename": spec.suggested_filename(),
            "ipynb": build_ipynb_json(spec),
        },
    )
