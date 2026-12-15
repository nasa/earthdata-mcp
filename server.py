"""Server File - FastMCP server for CMR tools."""

import importlib.metadata
import json
import logging
import os
import sys

import uvicorn
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth import OAuthProxy
from fastmcp.server.auth.providers.jwt import JWTVerifier
from mcp.server.auth.routes import build_resource_metadata_url
from pydantic import AnyHttpUrl
from starlette.middleware import Middleware as ASGIMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from loader import load_tools_from_directory
from middleware import get_cors_middleware
from prompts.instructions import MCP_SERVER_INSTRUCTIONS
from util.jupyterlite_app.notebook import (
    LITE_BUILD_DIR,
    LITE_PATH,
    allow_any_origin,
    notebook_endpoint,
)
from util.stepup import StepUpAuth

load_dotenv()

# Initialize logging
logger = logging.getLogger(__name__)
log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, log_level, logging.INFO),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

PACKAGE_NAME = "earthdata-mcp"

URS_HOST = os.environ.get("URS_HOST", "https://sit.urs.earthdata.nasa.gov")
URS_CLIENT_ID = os.environ.get("URS_CLIENT_ID", "fake_client_id")
URS_CLIENT_SECRET = os.environ.get("URS_CLIENT_SECRET", "fake_client_secret")
URS_JWKS_PATH = os.environ.get("URS_JWKS_PATH", "/.well-known/edl_sit_jwks.json")
CMR_HOST = os.environ.get("CMR_HOST", "http://localhost:5001")
MCP_PATH = "/mcp/v1"

# Get server version from installed package metadata
try:
    server_version = importlib.metadata.version(PACKAGE_NAME)
except importlib.metadata.PackageNotFoundError:
    server_version = "dev"

# Configure token verification for your provider
# See the Token Verification guide for provider-specific setups
token_verifier = JWTVerifier(
    jwks_uri=URS_HOST + URS_JWKS_PATH,
    issuer=URS_HOST,
)

# Create the OAuth proxy
auth = OAuthProxy(
    # Provider's OAuth endpoints (from their documentation)
    upstream_authorization_endpoint=URS_HOST + "/oauth/authorize",
    upstream_token_endpoint=URS_HOST + "/oauth/token",
    # Your registered app credentials
    upstream_client_id=URS_CLIENT_ID,
    upstream_client_secret=URS_CLIENT_SECRET,
    # Token validation (see Token Verification guide)
    token_verifier=token_verifier,
    # Your FastMCP server's public URL
    base_url=CMR_HOST + MCP_PATH,
    resource_base_url=CMR_HOST,
    # EDL handles the consent
    require_authorization_consent="external",
    # Do not forward the resource to the upstream provider
    forward_resource=False,
)

# Initialize FastMCP server
mcp = FastMCP(
    PACKAGE_NAME,
    instructions=MCP_SERVER_INSTRUCTIONS,
    version=server_version,
)
cors = get_cors_middleware()

try:
    # Load tool plugins
    result = load_tools_from_directory(mcp)
    manifests = result.get("manifests", [])
    logger.info("Successfully loaded tools from directory")
except Exception as e:
    logger.error("Failed to load tools: %s", e)
    raise


# Health check endpoint for ALB (matches CMR health format)
async def health(_request):
    """Health check endpoint for load balancer."""
    return JSONResponse({"earthdata-mcp": {"ok?": True}})


middleware = list(auth.get_middleware())

metadata_url = build_resource_metadata_url(AnyHttpUrl(f"{CMR_HOST}{MCP_PATH}"))

middleware.append(
    ASGIMiddleware(StepUpAuth, tool_manifests=manifests, resource_metadata_url=metadata_url)
)
middleware.append(cors)


# Serve ard.json from .well-known path
async def serve_ard(_request):
    """Serve ard.json registry entry document with CORS headers."""
    ard_path = os.path.join(os.path.dirname(__file__), "ard.json")
    try:
        with open(ard_path, encoding="utf-8") as f:
            ard_data = json.load(f)
        response = JSONResponse(ard_data)
    except FileNotFoundError:
        response = JSONResponse({"error": "ard.json not found"}, status_code=404)
    except json.JSONDecodeError:
        response = JSONResponse({"error": "Invalid ard.json format"}, status_code=500)

    response.headers["Access-Control-Allow-Origin"] = "*"
    return response


# Build the app with middleware and the intended path
app = mcp.http_app(path=MCP_PATH, middleware=middleware)

auth_routes = auth.get_routes(mcp_path=MCP_PATH)

well_known = [route for route in auth_routes if route.path.startswith("/.well-known")]
operational = [route for route in auth_routes if not route.path.startswith("/.well-known")]

app.routes.extend(auth_routes)

# Mount the well-known OAuth authorization server route with the MCP path
as_metadata = next(
    route for route in well_known if route.path == "/.well-known/oauth-authorization-server"
)
app.routes.append(
    Route(
        "/.well-known/oauth-authorization-server" + MCP_PATH,
        as_metadata.endpoint,
        methods=["GET", "OPTIONS"],
    )
)

# Mount the operational routes under the MCP_PATH
app.routes.append(Mount(MCP_PATH, routes=operational))

# Add health check route
app.routes.append(Route("/mcp/health", health))

# Add .well-known/ard.json route
app.routes.append(Route("/.well-known/ard.json", serve_ard))


# generate_notebook: .ipynb rebuilt from the URL token (nothing stored), then the
# self-hosted JupyterLite site. Under /mcp/ so the deployed ALB routes it here;
# the endpoint goes first so the static mount doesn't shadow it.
app.routes.append(Route(LITE_PATH + "/notebook/{token}/{filename}", notebook_endpoint))
if LITE_BUILD_DIR.exists():
    app.routes.append(
        Mount(
            LITE_PATH,
            # Public static files, so any origin may load them (see allow_any_origin).
            app=allow_any_origin(StaticFiles(directory=LITE_BUILD_DIR, html=True)),
            name="jupyterlite",
        )
    )


def main():
    """
    Run the MCP server in the appropriate mode based on command-line arguments.

    The server can run in these modes:
    - stdio: Run as standard I/O process (useful for subprocess communication)
    - http: Run as HTTP server with Streamable HTTP transport (default)
    """

    mode = sys.argv[1] if len(sys.argv) > 1 else "http"

    if mode == "stdio":
        print("Running MCP in stdio mode...")
        mcp.run()

    elif mode in ("http", "streamable-http"):
        print("Running MCP over Streamable HTTP...")
        logger.info("Using Streamable HTTP transport (default)")
        uvicorn.run(app, host="127.0.0.1", port=5001)

    else:
        raise ValueError(f"Unknown mode: {mode}")


if __name__ == "__main__":
    main()
