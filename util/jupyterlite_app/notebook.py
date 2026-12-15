"""JupyterLite URLs, the .ipynb builder, and the /notebook/... endpoint.

Self-hosted (jupyterlite/_output built): the server serves JupyterLite at /mcp/lab/
(under /mcp/ so the deployed ALB routes it here). The notebook app opens
/mcp/lab/notebook/<token>/<name>.ipynb via the fromURL parameter
(jupyterlab-open-url-parameter). Nothing is stored: the token encodes the spec and
the notebook is rebuilt on each request.

Not built: falls back to the public JupyterLite REPL with the code in ?code=.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from urllib.parse import quote, urlparse

from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from util.notebook.script import build_cells, build_script
from util.notebook.specs import NotebookSpec

_PUBLIC_REPL = "https://jupyterlite.github.io/demo/repl/index.html"
_APP = "notebooks"  # single-notebook JupyterLite app (lab also works)

LITE_PATH = "/mcp/lab"
LITE_BUILD_DIR = Path(__file__).resolve().parents[2] / "jupyterlite" / "_output"


def _public_url() -> str:
    """This server's public base URL (CMR_HOST, as used for the OAuth base_url)."""
    return os.environ.get("CMR_HOST", "http://localhost:5001").rstrip("/")


def lite_base() -> str | None:
    """Public URL of the self-hosted JupyterLite site, or None if it isn't built."""
    return f"{_public_url()}{LITE_PATH}" if LITE_BUILD_DIR.exists() else None


def frame_origin() -> str:
    """Origin the app page needs to frame (for its CSP)."""
    parsed = urlparse(lite_base() or _PUBLIC_REPL)
    return f"{parsed.scheme}://{parsed.netloc}"


def download_url(spec: NotebookSpec) -> str | None:
    """Public URL of the .ipynb (self-hosted only)."""
    base = lite_base()
    if not base:
        return None
    return f"{base}/notebook/{spec.to_token()}/{spec.suggested_filename()}"


def notebook_url(spec: NotebookSpec) -> str:
    """URL that opens the notebook in JupyterLite."""
    if url := download_url(spec):
        # Same origin as the page, so a relative fromURL keeps the link short.
        return f"{lite_base()}/{_APP}/index.html?fromURL={quote(urlparse(url).path)}"
    return f"{_PUBLIC_REPL}?kernel=python&toolbar=1&execute=0&code={quote(build_script(spec))}"


def build_ipynb(spec: NotebookSpec) -> dict:
    """Return an nbformat-4 notebook; the same file works in JupyterLite and local Jupyter."""
    cells = [_cell(cell_type, source) for cell_type, source in build_cells(spec)]
    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python"},
        },
        "cells": cells,
    }


def build_ipynb_json(spec: NotebookSpec) -> str:
    """Return the notebook as a JSON string."""
    return json.dumps(build_ipynb(spec), indent=1)


async def notebook_endpoint(request: Request) -> Response:
    """GET /notebook/{token}/{filename}: rebuild the notebook from its token."""
    try:
        spec = NotebookSpec.from_token(request.path_params["token"])
    except (ValueError, ValidationError):
        return JSONResponse({"error": "invalid notebook token"}, status_code=400)
    return Response(
        build_ipynb_json(spec),
        media_type="application/x-ipynb+json",
        headers={
            "Content-Disposition": f'attachment; filename="{spec.suggested_filename()}"',
            # JupyterLite fetches this; in hosts whose sandbox lacks allow-same-origin
            # its origin is "null", which makes even this server cross-origin.
            "Access-Control-Allow-Origin": "*",
        },
    )


def allow_any_origin(asgi_app):
    """Wrap an ASGI app serving public files so responses send `Access-Control-Allow-Origin: *`.

    Needed for the same "null" origin case: JupyterLite loads its scripts with
    import(), which requires CORS once the page's origin is null.
    """

    async def wrapped(scope, receive, send):
        async def send_with_cors(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() != b"access-control-allow-origin"]
                message = {**message, "headers": [*headers, (b"access-control-allow-origin", b"*")]}
            await send(message)

        await asgi_app(scope, receive, send_with_cors if scope["type"] == "http" else send)

    return wrapped


def _cell(cell_type: str, source: str) -> dict:
    cell = {
        "cell_type": cell_type,
        "id": uuid.uuid4().hex[:8],
        "metadata": {},
        "source": source.splitlines(keepends=True),
    }
    if cell_type == "code":
        cell |= {"execution_count": None, "outputs": []}
    return cell
