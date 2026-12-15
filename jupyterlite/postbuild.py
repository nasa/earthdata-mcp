"""Patch the built JupyterLite notebooks page. Run after `jupyter lite build`.

JupyterLite's config can't do these, so we edit `_output/notebooks/index.html`:

- Null-origin frames: hosts whose sandbox lacks `allow-same-origin` (e.g. Copilot in
  MCPJam) give the page a "null" origin, and a null-origin page can't start a worker
  from a URL on our server. We load the kernel worker through a same-origin blob: URL
  instead. (Storage falls back to memory via `enableMemoryStorage` in jupyter-lite.json,
  and the server sends CORS headers on /mcp/lab/.)
- Status messages to the embedding MCP App: `{source: "earthdata-jupyterlite", type:
  "loading" | "started"}`, so the app can show "Open in browser" when the notebook
  never starts, however the host broke it.
- NASA branding: loading-screen logo and text, and the top-left logo. The logo is the
  favicon already set in jupyter-lite.json.

Idempotent. Usage (from the repo root): python jupyterlite/postbuild.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).parent
PAGE = HERE / "_output" / "notebooks" / "index.html"
MARKER = "<!-- earthdata-postbuild -->"

_SCRIPT = """
<script>
(() => {
  const embedded = window.parent !== window;
  const post = (type) => {
    if (embedded) window.parent.postMessage({ source: "earthdata-jupyterlite", type }, "*");
  };
  post("loading");

  // Null origin: nothing on our server counts as same-origin, so workers must come
  // from blob: URLs that load the real script (the server allows CORS). Module workers
  // from blob: URLs fail in a null-origin page, so module scripts load with import()
  // from a classic worker, which queues messages until the module has loaded.
  // window.origin is the page's real origin; location.origin only reflects the URL.
  if (window.origin === "null") {
    const NativeWorker = window.Worker;
    // Pyodide refuses classic workers, detecting them by whether importScripts()
    // works; in a module worker it throws, so make it throw here too.
    const moduleLoader = (href) => `
      self.importScripts = () => { throw new TypeError("Module scripts don't support importScripts()."); };
      const queued = [];
      const hold = (event) => queued.push(event);
      self.addEventListener("message", hold);
      import(${JSON.stringify(href)}).then(() => {
        self.removeEventListener("message", hold);
        for (const e of queued) self.dispatchEvent(new MessageEvent("message", { data: e.data, ports: [...e.ports] }));
      }, (error) => setTimeout(() => { throw error; }));`;
    window.Worker = class extends NativeWorker {
      constructor(url, options = {}) {
        const abs = new URL(String(url), document.baseURI);
        if (abs.protocol === "http:" || abs.protocol === "https:") {
          const src = options.type === "module"
            ? moduleLoader(abs.href)
            : `importScripts(${JSON.stringify(abs.href)});`;
          url = URL.createObjectURL(new Blob([src], { type: "text/javascript" }));
          options = { ...options, type: "classic" };
        }
        super(url, options);
      }
    };
  }

  // "started" once the notebook's cells are on screen.
  if (embedded) {
    const started = () => document.querySelector(".jp-Notebook .jp-Cell") && (post("started"), true);
    document.addEventListener("DOMContentLoaded", () => {
      if (started()) return;
      const observer = new MutationObserver(() => started() && observer.disconnect());
      observer.observe(document.body, { childList: true, subtree: true });
    });
  }
})();
</script>
<style>
  #jp-NotebookLogo { width: 40px !important; background: url("__LOGO__") no-repeat center / 32px auto; }
  #jp-NotebookLogo > * { display: none !important; }
</style>
"""


def logo_data_uri() -> str:
    config = json.loads((HERE / "jupyter-lite.json").read_text(encoding="utf-8"))
    return config["jupyter-config-data"]["faviconUrl"]


def patch(html: str, logo: str) -> str:
    if MARKER in html:
        return html
    html = html.replace("<head>", f"<head>\n{MARKER}{_SCRIPT.replace('__LOGO__', logo)}", 1)
    # Loading screen: NASA logo instead of the Jupyter one, and our wording.
    html = re.sub(
        r'(<div id="jupyterlite-main-logo">).*?(</div>)',
        rf'\1<img src="{logo}" alt="NASA" style="width:110px">\2',
        html,
        count=1,
        flags=re.S,
    )
    return html.replace("Loading JupyterLite...", "Loading NASA Earthdata notebook…")


def main() -> None:
    if not PAGE.exists():
        raise SystemExit(f"{PAGE} not found: run `jupyter lite build` first")
    PAGE.write_text(patch(PAGE.read_text(encoding="utf-8"), logo_data_uri()), encoding="utf-8")
    print(f"patched {PAGE.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
