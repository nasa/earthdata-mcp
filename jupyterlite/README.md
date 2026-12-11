# Earthdata JupyterLite

Self-hosted JupyterLite (notebooks app), served by the MCP server at `/mcp/lab/` when `_output/`
exists. The deployed image builds it in a Docker stage (`McpServerDockerfile`).

## Build (local)

```bash
cd jupyterlite && uv run --group jupyterlite jupyter lite build
```

## How generate_notebook uses it

Links are built from `CMR_HOST` (the server's public URL). The notebook opens via
`/mcp/lab/notebooks/index.html?fromURL=/mcp/lab/notebook/<token>/<name>.ipynb`, using the
`jupyterlab-open-url-parameter` extension. If `_output/` doesn't exist, the tool falls back
to the public JupyterLite REPL.

## Branding

- `jupyter-lite.json`: page title (`appName`) and favicon. The favicon is the NASA logo
  (`util/notebook/assets/nasa-logo.svg`) inlined as a data URI, so the build needs no extra file.
- `overrides.json`: JupyterLab settings (theme, etc.).
- A logo *inside* the REPL needs a small JupyterLab extension: the only logo there is the
  JupyterLite icon, and settings can hide it but not replace it.
