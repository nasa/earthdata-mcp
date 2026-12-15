"""Server File - FastMCP server for CMR tools."""

import importlib.metadata
import json
import logging
import os
import sys
from urllib.parse import parse_qs

import uvicorn
from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.server.auth import OAuthProxy
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.utilities.types import Image
from mcp.server.auth.routes import build_resource_metadata_url
from mcp.types import Icon
from pydantic import AnyHttpUrl
from starlette.middleware import Middleware as ASGIMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from loader import load_tools_from_directory
from middleware import get_cors_middleware
from prompts.instructions import MCP_SERVER_INSTRUCTIONS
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

# Loopback patterns always allowed (Claude Desktop/Code, local MCP CLIs).
_LOOPBACK_REDIRECT_URIS = ["http://localhost:*", "http://127.0.0.1:*"]

# IDE clients we don't use these right now because we don't have a hosted MCP client, but we may in the future. These are the redirect URIs for the hosted MCP clients that we know of.
# VSCode MCP extension
# "cursor://*",
# "vscode://*"
_DEFAULT_HTTPS_REDIRECT_URIS = [
    # Claude (hosted surfaces) – allowlist both; claude.com is the planned migration target
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
    # Gemini
    "https://gemini.google.com/customize/connectors",
    # Chatgpt
    "https://chatgpt.com/connector_platform_oauth_redirect",
    "https://cursor.com/oauth/authorize",
]

# Hosted HTTPS MCP clients: comma-separated patterns, "*" wildcard allowed.
# Example: EXTRA_ALLOWED_HTTPS_REDIRECT_URIS="https://claude.ai/api/mcp/auth_callback"
_extra_https = os.environ.get("EXTRA_ALLOWED_HTTPS_REDIRECT_URIS", "").strip()
_EXTRA_HTTPS_REDIRECT_URIS = [u.strip() for u in _extra_https.split(",") if u.strip()]

ALLOWED_CLIENT_REDIRECT_URIS = (
    _LOOPBACK_REDIRECT_URIS + _DEFAULT_HTTPS_REDIRECT_URIS + _EXTRA_HTTPS_REDIRECT_URIS
)

# Get server version from installed package metadata
try:
    server_version = importlib.metadata.version(PACKAGE_NAME)
except importlib.metadata.PackageNotFoundError:
    server_version = "dev"

logger.info(
    "OAuth config: CMR_HOST=%s MCP_PATH=%s ALLOWED_CLIENT_REDIRECT_URIS=%s",
    CMR_HOST,
    MCP_PATH,
    ALLOWED_CLIENT_REDIRECT_URIS,
)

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
    require_authorization_consent=True,
    allowed_client_redirect_uris=ALLOWED_CLIENT_REDIRECT_URIS,
    # Do not forward the resource to the upstream provider EDL does not support RFC 6749 at this time
    # https://urs.earthdata.nasa.gov/documentation/for_users/oauth2
    forward_resource=False,
)

logo = Image(path=os.path.join(os.path.dirname(__file__), "assets", "app-logo.png"))

# Initialize FastMCP server
mcp = FastMCP(
    name=PACKAGE_NAME,
    instructions=MCP_SERVER_INSTRUCTIONS,
    website_url="https://nasa.github.io/earthdata-mcp/",
    version=server_version,
    icons=[
        Icon(
            src=logo.to_data_uri(),
            mimeType="image/png",
            sizes=["50x40"],
        )
    ],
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


class OAuthDebugLogMiddleware:
    """ASGI middleware to log OAuth registration, authorize, and metadata requests."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "")
        path = scope.get("path", "")
        query_string = scope.get("query_string", b"").decode("utf-8", errors="replace")
        is_oauth_path = any(
            seg in path for seg in ("/register", "/authorize", "/token", "/.well-known")
        )

        body_chunks: list[bytes] = []
        body_captured = False

        async def wrapped_receive():
            nonlocal body_captured
            message = await receive()
            if is_oauth_path and method == "POST" and message.get("type") == "http.request":
                body_chunks.append(message.get("body", b""))
                if not message.get("more_body", False) and not body_captured:
                    body_captured = True
                    raw_body = b"".join(body_chunks).decode("utf-8", errors="replace")
                    try:
                        parsed = json.loads(raw_body) if raw_body else {}
                        logger.info(
                            "OAuth POST %s payload: redirect_uris=%s client_name=%s token_endpoint_auth_method=%s application_type=%s grant_types=%s full_keys=%s",
                            path,
                            parsed.get("redirect_uris"),
                            parsed.get("client_name"),
                            parsed.get("token_endpoint_auth_method"),
                            parsed.get("application_type"),
                            parsed.get("grant_types"),
                            list(parsed.keys()) if isinstance(parsed, dict) else type(parsed),
                        )
                    except json.JSONDecodeError:
                        logger.warning("OAuth POST %s non-JSON body: %s", path, raw_body)
            return message

        if is_oauth_path and method == "GET":
            params = parse_qs(query_string)
            logger.info(
                "OAuth GET %s query: client_id=%s redirect_uri=%s response_type=%s code_challenge_method=%s raw_query=%s",
                path,
                params.get("client_id"),
                params.get("redirect_uri"),
                params.get("response_type"),
                params.get("code_challenge_method"),
                query_string,
            )

        status_code: int | None = None

        async def wrapped_send(message):
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = message.get("status")
                if is_oauth_path:
                    logger.info(
                        "OAuth response for %s %s -> status=%s",
                        method,
                        path,
                        status_code,
                    )
            await send(message)

        await self.app(scope, wrapped_receive, wrapped_send)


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

# Wrap outermost ASGI app so we observe requests even before inner middleware
app = OAuthDebugLogMiddleware(app)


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
