"""Live, editable browser preview of EVERY diagram in a workspace folder, all on one port.

    python -I live_preview.py <workspace folder> [--port 8770]

A diagram is <workspace>/<topic>/<topic>.excalidraw. Then open:

    http://127.0.0.1:<port>/         the list of every diagram, most recently edited first
    http://127.0.0.1:<port>/<topic>  that diagram's live canvas

The server reads the folder on every request, so a new diagram shows up without a restart. Only one server is
needed, ever. (VS Code: Ctrl+Shift+P -> "Simple Browser: Show" -> paste the URL.)

Two-way sync, like a dev server:
  * file -> canvas: the page polls the file's mtime (~0.7 s). When Claude (or anything) rewrites the file, the
    canvas swaps in the new scene WITHOUT moving your zoom/scroll.
  * canvas -> file: when YOU draw/move/relabel on the canvas, the page saves the scene back to the file ~0.8 s
    after you stop (atomic write), so Claude's next edit starts from your version.
  * If both happen at once, the file wins (your unsaved in-flight edit is dropped). Pause before asking for a change.

Stdlib only. Excalidraw 0.18.0 + React 18 load from esm.sh (pinned: esm.sh's unpinned latest 404s), so it needs
internet. Binds 127.0.0.1 only, and refuses a save sent from another website's page.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TypedDict
from urllib.parse import urlsplit

# Letters, digits, "-" and "_" only: no dots, slashes or percent signs, so a URL can never leave the workspace.
TOPIC_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

PAGE = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>__NAME__ (live)</title>
<link rel="stylesheet" href="https://esm.sh/@excalidraw/excalidraw@0.18.0/dist/prod/index.css" />
<style>html,body,#app{margin:0;padding:0;height:100%;width:100%;overflow:hidden}
.lp-status{font:12px/1.2 system-ui,sans-serif;padding:6px 10px;border-radius:6px;background:#f1f3f5;color:#495057;white-space:nowrap}
.lp-status.err{background:#ffe3e3;color:#c92a2a}
.lp-link{color:#1e40af;text-decoration:none;margin-right:8px}
.lp-link:hover{background:#e7ecf3}</style>
<script type="importmap">{"imports":{
 "react":"https://esm.sh/react@18.3.1",
 "react/":"https://esm.sh/react@18.3.1/",
 "react-dom":"https://esm.sh/react-dom@18.3.1",
 "react-dom/":"https://esm.sh/react-dom@18.3.1/",
 "@excalidraw/excalidraw":"https://esm.sh/@excalidraw/excalidraw@0.18.0?external=react,react-dom"
}}</script>
</head>
<body>
<div id="app"></div>
<script type="module">
import React from "react";
import { createRoot } from "react-dom/client";
import { Excalidraw, restoreElements } from "@excalidraw/excalidraw";

const SCENE = "__SCENE__";
const h = React.createElement;
let api = null, lastMtime = null, lastSig = null, saveTimer = null, first = true;
let setStatus = () => {};

// Signature of what is ON THE CANVAS, used to tell a user edit from our own scene swap.
const sig = (els) => JSON.stringify((els || []).filter(e => !e.isDeleted).map(e => [e.id, e.version, e.versionNonce]));
const now = () => new Date().toLocaleTimeString();

function Status() {
  const [s, set] = React.useState({ text: "loading...", err: false });
  setStatus = (text, err = false) => set({ text, err });
  return h("span", { className: "lp-status" + (s.err ? " err" : "") }, s.text);
}

async function poll() {
  try {
    const r = await fetch(SCENE, { cache: "no-store" });
    const j = await r.json();
    if (j.error) { setStatus("file unreadable: " + j.error, true); return; }
    if (j.mtime === lastMtime || !api) return;
    lastMtime = j.mtime;
    clearTimeout(saveTimer);                       // file wins over an unsaved in-flight edit
    const elements = restoreElements(j.data.elements || [], null);
    api.updateScene({ elements, appState: { viewBackgroundColor: (j.data.appState || {}).viewBackgroundColor || "#ffffff" } });
    const files = Object.values(j.data.files || {});
    if (files.length) api.addFiles(files);
    lastSig = sig(api.getSceneElements());
    if (first) { first = false; api.scrollToContent(undefined, { fitToContent: true }); }
    setStatus("reloaded " + now());
  } catch (e) { setStatus("server unreachable", true); }
}

function onChange(elements, appState, files) {
  if (!api || lastMtime === null) return;
  const s = sig(elements);
  if (s === lastSig) return;                       // our own updateScene, or a no-op (selection, scroll)
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    const live = api.getSceneElements();
    const body = { type: "excalidraw", version: 2, source: "live_preview",
                   elements: live, appState: { viewBackgroundColor: api.getAppState().viewBackgroundColor },
                   files: api.getFiles() };
    try {
      const r = await fetch(SCENE, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const j = await r.json();
      if (j.error) { setStatus("save failed: " + j.error, true); return; }
      lastMtime = j.mtime; lastSig = sig(live);
      setStatus("saved " + now());
    } catch (e) { setStatus("save failed (server down?)", true); }
  }, 800);
}

createRoot(document.getElementById("app")).render(
  h(Excalidraw, {
    excalidrawAPI: (a) => { api = a; window.__lp = { api, poll }; poll(); },
    onChange,
    renderTopRightUI: () => h(React.Fragment, null,
      h("a", { href: "/", className: "lp-status lp-link" }, "All diagrams"),
      h(Status)),
  })
);
setInterval(poll, 700);
</script>
</body>
</html>
"""

LIST_PAGE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>__TITLE__</title>
<style>
body{font:16px/1.4 system-ui,sans-serif;color:#1f2937;max-width:720px;margin:48px auto;padding:0 24px}
h1{font-size:26px;color:#1e40af;margin:0 0 4px}
p{color:#64748b;margin:0 0 24px}
a{color:#1e40af;text-decoration:none}
a:hover{text-decoration:underline}
ul{list-style:none;margin:0;padding:0}
li{display:flex;justify-content:space-between;gap:24px;padding:12px 0;border-top:1px solid #e5e7eb}
time{color:#64748b;font-size:14px;white-space:nowrap}
</style>
</head>
<body>
__BODY__
</body>
</html>
"""


def diagram_file(root: Path, topic: str) -> Path | None:
    """The file a topic maps to, or None if the name isn't a valid topic. Doesn't check that the file exists."""
    if not TOPIC_RE.fullmatch(topic):
        return None
    return root / topic / f"{topic}.excalidraw"


def list_page(root: Path) -> bytes:
    found = []
    for folder in root.iterdir():
        file = diagram_file(root, folder.name)
        if file is not None and file.is_file():
            found.append((file.stat().st_mtime, folder.name))
    found.sort(reverse=True)
    rows = "\n".join(
        f'<li><a href="/{name}">{name}</a><time>{datetime.fromtimestamp(mtime):%Y-%m-%d %H:%M}</time></li>'
        for mtime, name in found)
    body = (f"<h1>Diagrams</h1>\n<p>{len(found)} in {root.name}, most recently edited first</p>\n<ul>\n{rows}\n</ul>"
            if found else f"<h1>Diagrams</h1>\n<p>No diagrams in {root.name} yet.</p>")
    return LIST_PAGE.replace("__TITLE__", "Diagrams").replace("__BODY__", body).encode("utf-8")


def not_found_page() -> bytes:
    body = '<h1>No diagram here</h1>\n<p>Nothing lives at this address.</p>\n<a href="/">See all diagrams</a>'
    return LIST_PAGE.replace("__TITLE__", "Not found").replace("__BODY__", body).encode("utf-8")


class Reply(TypedDict, total=False):
    """The JSON a scene request gets back: mtime and data on a read, mtime on a save, error when either fails."""

    mtime: int
    data: object
    error: str


def make_handler(root: Path, port: int):
    own_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: Reply, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def _html(self, body: bytes, code: int = 200) -> None:
            self._send(code, body, "text/html; charset=utf-8")

        def _parts(self) -> list[str]:
            return [p for p in urlsplit(self.path).path.split("/") if p]

        def do_GET(self) -> None:  # noqa: N802
            parts = self._parts()
            if not parts:
                self._html(list_page(root))
                return
            target = diagram_file(root, parts[0])
            if target is None or len(parts) > 2 or (len(parts) == 2 and parts[1] != "scene"):
                self._html(not_found_page(), 404)
            elif len(parts) == 1:
                if target.is_file():
                    page = PAGE.replace("__NAME__", target.name).replace("__SCENE__", f"/{parts[0]}/scene")
                    self._html(page.encode("utf-8"))
                else:
                    self._html(not_found_page(), 404)
            else:
                try:
                    mtime = target.stat().st_mtime_ns
                    data = json.loads(target.read_text(encoding="utf-8"))
                    self._json({"mtime": mtime, "data": data})
                except FileNotFoundError:
                    self._json({"error": "file not found"})
                except json.JSONDecodeError as e:  # usually caught mid-write; next poll succeeds
                    self._json({"error": f"invalid JSON ({e.msg})"})

        def do_POST(self) -> None:  # noqa: N802
            parts = self._parts()
            target = diagram_file(root, parts[0]) if len(parts) == 2 and parts[1] == "scene" else None
            if target is None:
                self._send(404, b"not found", "text/plain")
                return
            # Browsers always send Origin on a cross-site POST, so this stops any other website overwriting a diagram.
            origin = self.headers.get("Origin")
            if origin is not None and origin not in own_origins:
                self._json({"error": "save refused: request came from another site"}, 403)
                return
            if not target.is_file():  # saves only update a diagram, they never create folders or files
                self._json({"error": "no such diagram"}, 404)
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                data = json.loads(self.rfile.read(n).decode("utf-8"))
                if data.get("type") != "excalidraw" or not isinstance(data.get("elements"), list):
                    raise ValueError("not an excalidraw scene")
                fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".lp-", suffix=".tmp")
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2, ensure_ascii=False)
                os.replace(tmp, target)
                self._json({"mtime": target.stat().st_mtime_ns})
            except Exception as e:  # report to the page, keep serving
                self._json({"error": str(e)}, 400)

        def log_message(self, format: str, *args: object) -> None:  # quiet: only POSTs (your saves) are interesting
            if self.command == "POST":
                sys.stderr.write(f"[live_preview] {self.path} {format % args}\n")

    return Handler


class Server(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR lets a second server bind the same port silently, and requests then reach either one.
    allow_reuse_address = os.name != "nt"


def main() -> None:
    ap = argparse.ArgumentParser(description="Live, editable browser preview of every diagram in a workspace folder")
    ap.add_argument("workspace", type=Path, help="folder holding <topic>/<topic>.excalidraw")
    ap.add_argument("--port", type=int, default=8770)
    args = ap.parse_args()
    root = args.workspace.resolve()
    if not root.is_dir():
        sys.exit(f"ERROR: pass the workspace folder, not a file or a missing path: {root}")
    try:
        server = Server(("127.0.0.1", args.port), make_handler(root, args.port))
    except OSError as e:
        sys.exit(f"ERROR: port {args.port} busy ({e}). The preview may already be running: "
                 f"try http://127.0.0.1:{args.port}/ or pass --port <other>")
    print(f"live preview of {root}\n  open http://127.0.0.1:{args.port}/   (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
