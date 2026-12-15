# Earthdata JupyterLite

Self-hosted JupyterLite (notebooks app), served by the MCP server at `/mcp/lab/` when `_output/`
exists. The deployed image builds it in a Docker stage (`McpServerDockerfile`).

## Build (local)

```bash
cd jupyterlite && uv run --group jupyterlite jupyter lite build && uv run python postbuild.py
```

`postbuild.py` patches the built notebooks page (JupyterLite's config can't do these):
- NASA logo on the loading screen and top-left.
- Works in host frames whose sandbox lacks `allow-same-origin` (the page's origin is then
  "null", e.g. Copilot in MCPJam): loads the kernel worker through a `blob:` URL. Storage
  falls back to memory there (`enableMemoryStorage` and the `*StorageDrivers` lists in
  `jupyter-lite.json`), and the server sends CORS headers on `/mcp/lab/`.
- Tells the embedding MCP App `loading` / `started`, so the app shows "Open in browser"
  when the notebook never starts.

## How generate_notebook uses it

Links are built from `CMR_HOST` (the server's public URL). The notebook opens via
`/mcp/lab/notebooks/index.html?fromURL=/mcp/lab/notebook/<token>/<name>.ipynb`, using the
`jupyterlab-open-url-parameter` extension. If `_output/` doesn't exist, the tool falls back
to the public JupyterLite REPL.

## WebMCP (browser AI assistants)

The `jupyterlite-webmcp` extension registers 22 notebook tools (read cells, insert/update,
run, focus, comments…) with the browser through WebMCP (`document.modelContext`). A browser
with a built-in assistant that supports WebMCP can then read and run the open notebook,
in the same Pyodide kernel the user sees. No server is involved.

- Only in a top-level tab ("Open in browser"), not inside a chat app's iframe.
- Browsers: ChatGPT's in-app browser, or Chrome with WebMCP enabled (`chrome://flags`,
  search "WebMCP"; on the command line `--enable-features=WebMCP`).
- Check in the tab's console: `(await document.modelContext.getTools()).length` → 22.

## Branding

- `jupyter-lite.json`: page title (`appName`) and favicon. The favicon is the NASA logo
  (`util/notebook/assets/nasa-logo.svg`) inlined as a data URI, so the build needs no extra file.
- `overrides.json`: JupyterLab settings (theme, etc.).
- Loading-screen and top-left logos: `postbuild.py` (reuses the favicon from `jupyter-lite.json`).
