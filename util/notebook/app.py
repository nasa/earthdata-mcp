"""Low-level MCP App for generate_notebook: our own HTML page (no Prefab).

The host renders notebook_app.html in its sandboxed iframe; the page frames
JupyterLite and receives the tool result via the ext-apps SDK.
"""

from __future__ import annotations

import base64
from functools import cache
from pathlib import Path

from fastmcp.apps import AppConfig, ResourceCSP

from util.jupyterlite_app.notebook import frame_origin

APP_URI = "ui://earthdata/notebook.html"

_SDK_ORIGIN = "https://unpkg.com"
_SDK_URL = f"{_SDK_ORIGIN}/@modelcontextprotocol/ext-apps@2.0.4/dist/src/app-with-deps.js"
_ASSETS = Path(__file__).parent / "assets"


@cache
def app_html() -> str:
    """The app page with the SDK URL and NASA logo filled in."""
    logo = base64.b64encode((_ASSETS / "nasa-logo.svg").read_bytes()).decode("ascii")
    return (
        (_ASSETS / "notebook_app.html")
        .read_text(encoding="utf-8")
        .replace("__SDK_URL__", _SDK_URL)
        .replace("__LOGO__", f"data:image/svg+xml;base64,{logo}")
    )


def app_config() -> AppConfig:
    """CSP for the app page: load the SDK, frame JupyterLite."""
    return AppConfig(
        csp=ResourceCSP(resource_domains=[_SDK_ORIGIN], frame_domains=[frame_origin()]),
    )
