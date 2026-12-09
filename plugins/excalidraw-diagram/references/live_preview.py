"""Live, editable preview of ONE .excalidraw file in a browser tab (VS Code Simple Browser or Chrome).

    python -I live_preview.py <file.excalidraw> [--port 8770]

Then open http://127.0.0.1:<port>/  (VS Code: Ctrl+Shift+P -> "Simple Browser: Show" -> paste the URL).

Two-way sync, like a dev server:
  * file -> canvas: the page polls the file's mtime (~0.7 s). When Claude (or anything) rewrites the file, the
    canvas swaps in the new scene WITHOUT moving your zoom/scroll.
  * canvas -> file: when YOU draw/move/relabel on the canvas, the page saves the scene back to the file ~0.8 s
    after you stop (atomic write), so Claude's next edit starts from your version.
  * If both happen at once, the file wins (your unsaved in-flight edit is dropped). Pause before asking for a change.

Stdlib only. Excalidraw 0.18.0 + React 18 load from esm.sh (pinned: esm.sh's unpinned latest 404s), so it needs
internet. Binds 127.0.0.1 only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<title>__NAME__ (live)</title>
<link rel="stylesheet" href="https://esm.sh/@excalidraw/excalidraw@0.18.0/dist/prod/index.css" />
<style>html,body,#app{margin:0;padding:0;height:100%;width:100%;overflow:hidden}
.lp-status{font:12px/1.2 system-ui,sans-serif;padding:6px 10px;border-radius:6px;background:#f1f3f5;color:#495057;white-space:nowrap}
.lp-status.err{background:#ffe3e3;color:#c92a2a}</style>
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
    const r = await fetch("/scene", { cache: "no-store" });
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
      const r = await fetch("/scene", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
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
    renderTopRightUI: () => h(Status),
  })
);
setInterval(poll, 700);
</script>
</body>
</html>
"""


def make_handler(target: Path):
    page = PAGE.replace("__NAME__", target.name).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj: dict, code: int = 200) -> None:
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/index.html"):
                self._send(200, page, "text/html; charset=utf-8")
            elif self.path.startswith("/scene"):
                try:
                    mtime = target.stat().st_mtime_ns
                    data = json.loads(target.read_text(encoding="utf-8"))
                    self._json({"mtime": mtime, "data": data})
                except FileNotFoundError:
                    self._json({"error": "file not found (yet)"})
                except json.JSONDecodeError as e:  # usually caught mid-write; next poll succeeds
                    self._json({"error": f"invalid JSON ({e.msg})"})
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if not self.path.startswith("/scene"):
                self._send(404, b"not found", "text/plain")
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

        def log_message(self, fmt: str, *args) -> None:  # quiet: only POSTs (your saves) are interesting
            if self.command == "POST":
                sys.stderr.write(f"[live_preview] saved canvas edit -> {target.name}\n")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="Live, editable browser preview of one .excalidraw file")
    ap.add_argument("file", type=Path)
    ap.add_argument("--port", type=int, default=8770)
    args = ap.parse_args()
    target = args.file.resolve()
    if not target.parent.is_dir():
        sys.exit(f"ERROR: folder does not exist: {target.parent}")
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(target))
    except OSError as e:
        sys.exit(f"ERROR: port {args.port} busy ({e}); pass --port <other>")
    print(f"live preview of {target}\n  open http://127.0.0.1:{args.port}/   (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
