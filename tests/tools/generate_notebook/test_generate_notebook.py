"""Tests for the generate_notebook tool and its utilities."""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from fastmcp import Client, FastMCP
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from loader import load_tools_from_directory
from tools.generate_notebook.tool import generate_notebook
from util.jupyterlite_app.notebook import (
    build_ipynb,
    download_url,
    frame_origin,
    notebook_endpoint,
    notebook_url,
)
from util.notebook.app import APP_URI
from util.notebook.script import build_script
from util.notebook.specs import NotebookSpec

import util.jupyterlite_app.notebook as lite


@pytest.fixture(autouse=True)
def _public(monkeypatch, tmp_path):
    """Default: JupyterLite not built -> public REPL fallback."""
    monkeypatch.setattr(lite, "LITE_BUILD_DIR", tmp_path / "missing")


@pytest.fixture
def self_hosted(monkeypatch, tmp_path):
    monkeypatch.setattr(lite, "LITE_BUILD_DIR", tmp_path)
    monkeypatch.setenv("CMR_HOST", "https://cmr.earthdata.nasa.gov")


@pytest.fixture
def full_spec():
    return NotebookSpec(
        collection_ids=["C2036882064-POCLOUD", "C1996881146-POCLOUD"],
        temporal_start="2024-01-01",
        temporal_end="2024-01-31",
        bounding_box=[-162.0, 17.0, -153.0, 23.0],
        short_names=["MUR-JPL-L4-GLOB-v4.1", "GHRSST-MUR-JPL"],
        cloud_hosted=True,
        notebook_title="SST Hawaii",
    )


class TestSpec:
    def test_defaults(self):
        spec = NotebookSpec(collection_ids=["C2036882064-POCLOUD"])
        assert spec.effective_title() == "NASA Earthdata Download Notebook"
        assert spec.suggested_filename() == "C2036882064-POCLOUD.ipynb"

    def test_token_round_trip(self, full_spec):
        assert NotebookSpec.from_token(full_spec.to_token()) == full_spec

    @pytest.mark.parametrize(
        "bad",
        [
            {"collection_ids": []},
            {"collection_ids": ['C1-X"]; import os']},
            {"collection_ids": ["C1-X"], "temporal_start": "2024-01-01\nimport os"},
            {"collection_ids": ["C1-X"], "short_names": ["ok\nimport os"]},
            {"collection_ids": ["C1-X"], "harmony_download_urls": ["javascript:alert(1)"]},
            {"collection_ids": ["C1-X"], "unknown_field": 1},
        ],
    )
    def test_rejects_unsafe_input(self, bad):
        with pytest.raises(ValidationError):
            NotebookSpec(**bad)


class TestScript:
    def test_minimal(self):
        script = build_script(NotebookSpec(collection_ids=["C2036882064-POCLOUD"]))
        assert "%pip install -q 'earthaccess>=1.0'" in script
        assert '["C2036882064-POCLOUD"]' in script
        assert "temporal=" not in script and "bounding_box=" not in script

    def test_filters(self, full_spec):
        script = build_script(full_spec)
        assert 'temporal=("2024-01-01", "2024-01-31")' in script
        assert "bounding_box=(-162.0, 17.0, -153.0, 23.0)" in script
        assert "cloud_hosted=True" in script
        assert "# C2036882064-POCLOUD: MUR-JPL-L4-GLOB-v4.1" in script

    def test_script_is_valid_python(self, full_spec):
        # %pip is IPython syntax; everything else must compile.
        compile(build_script(full_spec).replace("%pip", "#pip"), "<nb>", "exec")


class TestUrls:
    def test_public_fallback_uses_repl(self):
        spec = NotebookSpec(collection_ids=["C1-X"])
        assert notebook_url(spec).startswith("https://jupyterlite.github.io/demo/repl/index.html?")
        assert "C1-X" in unquote(notebook_url(spec))
        assert download_url(spec) is None
        assert frame_origin() == "https://jupyterlite.github.io"

    def test_self_hosted_under_mcp_lab(self, self_hosted, full_spec):
        url = urlparse(notebook_url(full_spec))
        assert f"{url.scheme}://{url.netloc}{url.path}" == (
            "https://cmr.earthdata.nasa.gov/mcp/lab/notebooks/index.html"
        )
        from_url = parse_qs(url.query)["fromURL"][0]  # relative: same origin as the page
        assert from_url == urlparse(download_url(full_spec)).path
        assert from_url.startswith("/mcp/lab/notebook/")  # ALB only forwards /mcp/*
        assert from_url.endswith("/C2036882064-POCLOUD.ipynb")  # extension names the file from this
        assert frame_origin() == "https://cmr.earthdata.nasa.gov"


class TestEndpoint:
    @pytest.fixture
    def client(self):
        return TestClient(Starlette(routes=[Route("/notebook/{token}/{filename}", notebook_endpoint)]))

    def test_serves_notebook(self, client, full_spec):
        res = client.get(f"/notebook/{full_spec.to_token()}/x.ipynb")
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/x-ipynb+json"
        assert res.json() == {**build_ipynb(full_spec), "cells": res.json()["cells"]}

    def test_rejects_bad_token(self, client):
        assert client.get("/notebook/garbage/x.ipynb").status_code == 400
        evil = base64.urlsafe_b64encode(json.dumps({"collection_ids": ['C1-X"]']}).encode())
        assert client.get(f"/notebook/{evil.decode()}/x.ipynb").status_code == 400


class TestTool:
    def test_structured_content(self, self_hosted, full_spec):
        result = generate_notebook(**full_spec.model_dump())
        data = result.structured_content
        assert data["notebook_url"] == notebook_url(full_spec)
        assert data["download_url"] == download_url(full_spec)
        assert json.loads(data["ipynb"])["nbformat"] == 4
        assert data["download_url"] in result.content[0].text


@pytest.mark.asyncio
async def test_app_resource_wired_up(self_hosted):
    mcp = FastMCP("test")
    load_tools_from_directory(mcp)
    async with Client(mcp) as client:
        tool = next(t for t in await client.list_tools() if t.name == "generate_notebook")
        assert tool.meta["ui"]["resourceUri"] == APP_URI

        resource = next(r for r in await client.list_resources() if str(r.uri) == APP_URI)
        csp = resource.meta["ui"]["csp"]
        assert csp["frameDomains"] == ["https://cmr.earthdata.nasa.gov"]
        assert csp["resourceDomains"] == ["https://unpkg.com"]

        html = (await client.read_resource(APP_URI))[0].text
        assert "__" not in html.replace("__name__", "")  # all placeholders filled
        assert "ext-apps@2.0.4" in html and "data:image/svg+xml;base64," in html
