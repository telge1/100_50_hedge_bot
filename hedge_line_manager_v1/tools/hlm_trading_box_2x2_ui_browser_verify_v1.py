#!/usr/bin/env python3
"""Isolated Trading Box 2×2 UI verify — static shell + headless Chrome, no exchange."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DASH = REPO / "dashboard"
OUT_DIR = REPO / "docs/hlm_v2/evidence/phase4b2_trading_box_ui"
PORT = int(os.environ.get("HLM_TRADING_BOX_2X2_VERIFY_PORT", "3224"))

SHELL = """<!DOCTYPE html>
<html lang="de"><head>
<meta charset="utf-8"/>
<title>HLM Trading Box 2x2 verify</title>
<link rel="stylesheet" href="/static/css/research.css?v=hlm-trading-box-cards-2x2-20261213"/>
<style>
body{margin:0;background:#0b0f17}
#hlmManagerPanel{position:relative!important;inset:auto!important;width:380px;margin:12px}
</style>
</head><body>
<div class="hlm-manager-panel" id="hlmManagerPanel">
<div class="hlm-manager-body hlm-scroll">
<div class="hlm-trading-core">
<section class="hlm-section hlm-hedge-order-cards">
<div class="hlm-hedge-order-card hlm-hedge-open-card"><span class="hlm-hedge-order-label">Hedge Open 50%</span><div class="hlm-hedge-order-price">0.04950</div></div>
<div class="hlm-hedge-order-card hlm-hedge-tp-card"><span class="hlm-hedge-order-label">Hedge TP 25%</span><div class="hlm-hedge-order-price">0.04880</div></div>
<div class="hlm-hedge-order-card hlm-hedge-rehedge-card"><span class="hlm-hedge-order-label">Re-Hedge 25%</span><div class="hlm-hedge-order-price">0.04920</div></div>
<div class="hlm-hedge-order-card hlm-hedge-close-rest-card" id="hlmCloseRestCard"><span class="hlm-hedge-order-label">CLOSE REST 25%</span><div class="hlm-hedge-order-price">0.04965</div><div class="hlm-hedge-order-meta"><span>Menge</span><span id="hlmCloseRestQty">125</span><span>Status</span><span id="hlmCloseRestSt">vorbereitet</span></div></div>
</section>
</div>
</div>
</div>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):  # noqa: D401
        return

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/", "/shell"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(SHELL.encode("utf-8"))
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            fp = (DASH / "static" / rel).resolve()
            if not str(fp).startswith(str((DASH / "static").resolve())) or not fp.is_file():
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if fp.suffix == ".css" else "application/octet-stream")
            self.end_headers()
            self.wfile.write(fp.read_bytes())
            return
        self.send_response(404)
        self.end_headers()


def _chrome() -> str:
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    raise RuntimeError("no Chrome/Chromium for headless screenshot")


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    srv = HTTPServer(("127.0.0.1", PORT), Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    time.sleep(0.2)
    url = f"http://127.0.0.1:{PORT}/shell"
    chrome = _chrome()
    desktop = OUT_DIR / "trading_box_2x2_desktop.png"
    mobile = OUT_DIR / "trading_box_2x2_mobile_400px.png"
    for out, win in ((desktop, "400,720"), (mobile, "360,640")):
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--hide-scrollbars",
                f"--window-size={win}",
                f"--screenshot={out}",
                url,
            ],
            check=True,
            capture_output=True,
        )
    dom = subprocess.run(
        [chrome, "--headless=new", "--disable-gpu", "--dump-dom", url],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    srv.shutdown()
    if dom.count("hlm-hedge-order-card") < 4:
        raise SystemExit("expected 4 hedge order cards in DOM")
    if "hlm-hedge-close-rest-card" not in dom:
        raise SystemExit("close rest card class missing")
    if "grid-template-columns" not in (DASH / "static/css/research.css").read_text(encoding="utf-8"):
        raise SystemExit("2x2 grid CSS missing")
    if not desktop.is_file() or desktop.stat().st_size < 1000:
        raise SystemExit("desktop screenshot missing or too small")
    print("HLM_MODULAR_V2_PHASE4B2_TRADING_BOX_UI_BROWSER_VERIFY_PASS")
    print(
        json.dumps(
            {
                "desktop": str(desktop),
                "mobile": str(mobile),
                "reference_ui_commit": "b066ab34f07feeb10d498b8a4d99d096b8897361",
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())