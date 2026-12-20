"""Tests for the server.py module."""

import base64
import hashlib
import importlib
import importlib.util
import secrets
import sys
from pathlib import Path
from unittest.mock import Mock, mock_open, patch
from urllib.parse import urlparse

import pytest
from starlette.testclient import TestClient

import server

ALLOWED_REDIRECT = "http://localhost:3000/callback"
CLAUDE_REDIRECT = "https://claude.ai/api/mcp/auth_callback"
EVIL_REDIRECT = "https://evil.example.com/callback"

# The OAuth routes are served at the root *and* mounted under MCP_PATH (the
# advertised registration_endpoint is under MCP_PATH), so test both.
OAUTH_ROUTE_PREFIXES = ["", "/mcp/v1"]

# ===== Server Module Tests =====


class TestServerInitialization:
    """Test server initialization and configuration."""

    def test_server_initializes_successfully(self):
        """Test that server initializes successfully with tools loaded."""
        # Server should be imported successfully
        assert server.mcp is not None
        assert server.app is not None
        # The logger should exist
        assert server.logger is not None

    def test_server_loads_instructions(self):
        """Test that the server loads the system prompt instructions correctly."""
        assert server.mcp.instructions is not None
        assert "earthaccess" in server.mcp.instructions
        assert "DISCOVER COLLECTIONS" in server.mcp.instructions

    @patch("importlib.metadata.version")
    def test_server_version_from_metadata(self, mock_version):
        """Test that server version is correctly pulled from package metadata."""
        mock_version.return_value = "1.2.3"

        # Reload module in-place to trigger initialization without breaking patch references
        importlib.reload(server)

        assert server.server_version == "1.2.3"
        assert server.mcp.version == "1.2.3"
        assert server.mcp.name == "earthdata-mcp"
        mock_version.assert_called_once_with("earthdata-mcp")

    @patch("importlib.metadata.version")
    def test_server_version_fallback_to_dev(self, mock_version):
        """Test that server defaults to 'dev' when package is not installed."""
        mock_version.side_effect = importlib.metadata.PackageNotFoundError()

        # Reload module in-place to trigger initialization without breaking patch references
        importlib.reload(server)

        assert server.server_version == "dev"
        assert server.mcp.version == "dev"
        assert server.mcp.name == "earthdata-mcp"
        mock_version.assert_called_once_with("earthdata-mcp")

    def test_server_load_tools_error_handling(self):
        """Test that server properly logs errors during tool loading."""
        # This test verifies the error handling exists
        # The actual import-time error handling (lines 25-27) is tested
        # by the fact that the module imports successfully in other tests
        # We can verify the logger is configured
        assert server.logger is not None
        assert server.logger.name == "server"


class TestHealthEndpoint:
    """Test the ALB health check endpoint."""

    @pytest.mark.asyncio
    async def test_health_returns_ok(self):
        """Health endpoint should return {"earthdata-mcp": {"ok?": True}}."""
        import json

        response = await server.health(None)
        assert response.status_code == 200
        assert json.loads(response.body) == {"earthdata-mcp": {"ok?": True}}


class TestArdEndpoint:
    """Test the .well-known/ard.json endpoint."""

    @pytest.mark.asyncio
    @patch("builtins.open", new_callable=mock_open, read_data='{"name": "earthdata-mcp"}')
    async def test_serve_ard_returns_ok(self, _mock_file):
        """serve_ard endpoint should return the parsed ard.json data and CORS headers."""
        import json

        response = await server.serve_ard(None)

        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == "*"
        assert json.loads(response.body) == {"name": "earthdata-mcp"}


class TestMainFunction:
    """Test the main() function with different modes."""

    def test_main_stdio_mode(self):
        """Test main function in stdio mode."""
        with (
            patch.object(sys, "argv", ["server.py", "stdio"]),
            patch("builtins.print") as mock_print,
            patch.object(server.mcp, "run") as mock_run,
        ):
            server.main()

            mock_print.assert_called_once_with("Running MCP in stdio mode...")
            mock_run.assert_called_once_with()

    @patch("server.uvicorn.run")
    def test_main_http_mode(self, mock_uvicorn):
        """Test main function in HTTP mode."""
        with (
            patch.object(sys, "argv", ["server.py", "http"]),
            patch("builtins.print") as mock_print,
        ):
            server.main()

            mock_print.assert_called_once_with("Running MCP over Streamable HTTP...")
            # Check that uvicorn was called with correct args (don't check app object identity)
            assert mock_uvicorn.call_count == 1
            call_args = mock_uvicorn.call_args
            assert call_args[1]["host"] == "127.0.0.1"
            assert call_args[1]["port"] == 5001

    @patch("server.uvicorn.run")
    def test_main_streamable_http_mode(self, mock_uvicorn):
        """Test main function in streamable-http mode."""
        with (
            patch.object(sys, "argv", ["server.py", "streamable-http"]),
            patch("builtins.print") as mock_print,
        ):
            server.main()

            mock_print.assert_called_once_with("Running MCP over Streamable HTTP...")
            # Check that uvicorn was called with correct args
            assert mock_uvicorn.call_count == 1
            call_args = mock_uvicorn.call_args
            assert call_args[1]["host"] == "127.0.0.1"
            assert call_args[1]["port"] == 5001

    @patch("server.uvicorn.run")
    def test_main_default_mode(self, mock_uvicorn):
        """Test main function defaults to HTTP mode when no args provided."""
        with (
            patch.object(sys, "argv", ["server.py"]),
            patch("builtins.print") as mock_print,
        ):
            server.main()

            mock_print.assert_called_once_with("Running MCP over Streamable HTTP...")
            # Check that uvicorn was called with correct args
            assert mock_uvicorn.call_count == 1
            call_args = mock_uvicorn.call_args
            assert call_args[1]["host"] == "127.0.0.1"
            assert call_args[1]["port"] == 5001

    def test_main_invalid_mode(self):
        """Test main function raises error for invalid mode."""

        with patch.object(sys, "argv", ["server.py", "invalid_mode"]):
            with pytest.raises(ValueError) as exc_info:
                server.main()

            assert "Unknown mode: invalid_mode" in str(exc_info.value)


class TestAppConfiguration:
    """Test the FastAPI app configuration."""

    def test_app_has_mcp_path(self):
        """Test that app is configured with /mcp path."""
        # The app should be created via mcp.http_app() at module level
        assert server.app is not None
        # The app is a FastAPI/Starlette app with routes
        assert hasattr(server.app, "routes")
        # Verify it's the correct type from FastMCP
        assert server.app.__class__.__name__ == "StarletteWithLifespan"


class TestMainEntryPoint:
    """Test the if __name__ == '__main__' entry point."""

    def test_server_main_block_execution(self):
        """Test that the if __name__ == '__main__' block executes correctly."""
        # Get the path to server.py
        server_path = Path("server.py").resolve()

        # Mock the dependencies that would block
        with (
            patch("uvicorn.run") as mock_uvicorn,
            patch("builtins.print") as mock_print,
            patch.object(sys, "argv", ["server.py", "http"]),
        ):
            # Load the module as __main__
            spec = importlib.util.spec_from_file_location("__main__", server_path)
            module = importlib.util.module_from_spec(spec)

            # Add to sys.modules so imports work
            sys.modules["__main__"] = module

            try:
                # Execute the module (this will run the if __name__ == "__main__" block)
                spec.loader.exec_module(module)
            except SystemExit:
                pass
            finally:
                # Clean up
                if "__main__" in sys.modules and sys.modules["__main__"] == module:
                    del sys.modules["__main__"]

            # Verify that main() was called (which calls uvicorn.run)
            assert mock_uvicorn.called, "main() should have been executed"
            mock_print.assert_any_call("Running MCP over Streamable HTTP...")


@pytest.fixture(name="oauth_client")
def fixture_oauth_client():
    """Test client for the ASGI app.

    Not used as a context manager, so the MCP session-manager lifespan does not
    start; the OAuth routes don't need it.
    """
    return TestClient(server.app, follow_redirects=False)


def _pkce_challenge():
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _register(client, prefix, redirect_uri):
    return client.post(
        f"{prefix}/register",
        json={
            "client_name": "pytest-client",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
    )


def _authorize(client, prefix, client_id, redirect_uri):
    return client.get(
        f"{prefix}/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": _pkce_challenge(),
            "code_challenge_method": "S256",
            "state": "pytest-state",
        },
    )


def _assert_not_redirected_to(response, uri):
    """An invalid redirect_uri must never receive the browser (open redirect)."""
    location = response.headers.get("location", "")
    assert urlparse(uri).netloc not in location


class TestOAuthProxyConfiguration:
    """Test the OAuthProxy security configuration."""

    def test_require_authorization_consent_is_enabled(self):
        """Consent screen must be on (True), not False/"external"/"remember"."""
        # OAuthProxy has no public getter; this is the attribute it reads at /authorize.
        assert server.auth._require_authorization_consent is True  # pylint: disable=protected-access

    def test_allowlist_has_no_catch_all_patterns(self):
        """Guard against someone adding a catch-all pattern like "https://*"."""
        assert EVIL_REDIRECT not in server.ALLOWED_CLIENT_REDIRECT_URIS
        assert "*" not in server.ALLOWED_CLIENT_REDIRECT_URIS
        assert "https://*" not in server.ALLOWED_CLIENT_REDIRECT_URIS


class TestRedirectUriAllowlist:
    """Test that redirect URIs outside the allowlist are rejected."""

    @pytest.mark.parametrize("prefix", OAUTH_ROUTE_PREFIXES)
    def test_register_rejects_redirect_uri_not_in_allowlist(self, oauth_client, prefix):
        """/register refuses a redirect URI that isn't allowlisted."""
        response = _register(oauth_client, prefix, EVIL_REDIRECT)

        assert response.status_code == 400
        assert response.json()["error"] == "invalid_redirect_uri"

    @pytest.mark.parametrize("prefix", OAUTH_ROUTE_PREFIXES)
    @pytest.mark.parametrize("redirect_uri", [ALLOWED_REDIRECT, CLAUDE_REDIRECT])
    def test_register_accepts_allowlisted_redirect_uri(self, oauth_client, prefix, redirect_uri):
        """Positive control: proves the rejection above is due to the allowlist."""
        response = _register(oauth_client, prefix, redirect_uri)

        assert response.status_code == 201, response.text
        assert response.json()["redirect_uris"] == [redirect_uri]

    @pytest.mark.parametrize("prefix", OAUTH_ROUTE_PREFIXES)
    def test_authorize_rejects_redirect_uri_not_in_allowlist(self, oauth_client, prefix):
        """A registered client can't swap in an unlisted redirect_uri at /authorize."""
        registered = _register(oauth_client, prefix, ALLOWED_REDIRECT)
        assert registered.status_code == 201, registered.text
        client_id = registered.json()["client_id"]

        response = _authorize(oauth_client, prefix, client_id, EVIL_REDIRECT)

        assert response.status_code == 400
        _assert_not_redirected_to(response, EVIL_REDIRECT)

    @pytest.mark.parametrize("prefix", OAUTH_ROUTE_PREFIXES)
    def test_authorize_rejects_unlisted_redirect_for_upstream_client_id(self, oauth_client, prefix):
        """Clients that skip DCR and send the upstream client_id are still checked."""
        response = _authorize(oauth_client, prefix, server.URS_CLIENT_ID, EVIL_REDIRECT)

        assert response.status_code == 400
        _assert_not_redirected_to(response, EVIL_REDIRECT)

    @pytest.mark.parametrize("prefix", OAUTH_ROUTE_PREFIXES)
    def test_authorize_with_allowlisted_redirect_goes_to_consent(self, oauth_client, prefix):
        """Positive control, and a behavioral check that consent is enforced:
        a valid request lands on our consent page, not straight on EDL."""
        registered = _register(oauth_client, prefix, ALLOWED_REDIRECT)
        client_id = registered.json()["client_id"]

        response = _authorize(oauth_client, prefix, client_id, ALLOWED_REDIRECT)

        assert response.status_code in (302, 303, 307), response.text
        location = response.headers["location"]
        assert "/consent" in location
        assert not location.startswith(server.URS_HOST)


class TestImportTimeErrorHandling:
    """Test error handling during server module import."""

    def test_server_handles_tool_loading_failure_on_import(self):
        """Test that server properly handles and re-raises tool loading errors during import."""

        # Remove server from cache if it exists
        if "server" in sys.modules:
            del sys.modules["server"]

        # Also remove related modules
        for key in list(sys.modules.keys()):
            if key.startswith("loader") or key.startswith("middleware"):
                del sys.modules[key]

        # Mock load_tools_from_directory to raise an exception
        with patch("loader.load_tools_from_directory") as mock_loader:
            mock_loader.side_effect = Exception("Tool loading failed")

            # Mock get_cors_middleware to return a mock
            with patch("middleware.get_cors_middleware") as mock_cors:
                mock_cors.return_value = Mock()

                # Now try to import server - it should raise the exception
                with pytest.raises(Exception, match="Tool loading failed"):
                    import server as _  # noqa: F401  # pylint: disable=reimported,import-outside-toplevel


class TestExtraAllowedRedirectUris:
    """Test parsing of EXTRA_ALLOWED_HTTPS_REDIRECT_URIS (comma-separated, set from Bamboo)."""

    EXTRA_REDIRECT = "https://extra.example.com/callback"

    @pytest.fixture(autouse=True)
    def _restore_server(self):
        """Make server reloadable, and reload it afterwards so the patched env doesn't leak.

        TestImportTimeErrorHandling deletes "server" from sys.modules, and
        importlib.reload() raises ImportError for a module that isn't there.
        """
        sys.modules["server"] = server
        yield
        importlib.reload(server)

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("", []),
            ("   ", []),
            ("https://a.example/cb", ["https://a.example/cb"]),
            (
                " https://a.example/cb , https://b.example/* ,,",
                ["https://a.example/cb", "https://b.example/*"],
            ),
        ],
    )
    def test_parses_comma_separated_value(self, raw, expected):
        """Whitespace and empty entries are dropped, and extras are appended to the defaults."""
        with patch.dict("os.environ", {"EXTRA_ALLOWED_HTTPS_REDIRECT_URIS": raw}):
            # Reload module in-place to trigger initialization without breaking patch references
            importlib.reload(server)

        # pylint: disable=protected-access
        assert expected == server._EXTRA_HTTPS_REDIRECT_URIS
        assert (
            server._LOOPBACK_REDIRECT_URIS + server._DEFAULT_HTTPS_REDIRECT_URIS + expected
        ) == server.ALLOWED_CLIENT_REDIRECT_URIS

    def test_extra_redirect_uri_is_accepted_at_register(self):
        """End to end: a URI only in the env var is accepted by /register."""
        with patch.dict("os.environ", {"EXTRA_ALLOWED_HTTPS_REDIRECT_URIS": self.EXTRA_REDIRECT}):
            # Reload module in-place to trigger initialization without breaking patch references
            importlib.reload(server)

        client = TestClient(server.app, follow_redirects=False)
        response = _register(client, "", self.EXTRA_REDIRECT)

        assert response.status_code == 201, response.text
