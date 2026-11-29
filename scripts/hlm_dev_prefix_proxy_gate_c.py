#!/usr/bin/env python3
"""Local Apache-style gate for HLM Gate C: strip /developer-charts and forward to dev port."""
from __future__ import annotations

import argparse
import http.server
import urllib.request
import urllib.error

PREFIX = "/developer-charts"


class Handler(http.server.BaseHTTPRequestHandler):
    upstream: str = "http://127.0.0.1:3002"

    def do_GET(self):  # noqa: N802
        self._proxy()

    def do_POST(self):  # noqa: N802
        self._proxy()

    def do_PUT(self):  # noqa: N802
        self._proxy()

    def do_DELETE(self):  # noqa: N802
        self._proxy()

    def log_message(self, format, *args):  # noqa: A003
        return

    def _proxy(self):
        path = self.path
        if path.startswith(PREFIX):
            path = path[len(PREFIX) :] or "/"
        url = self.upstream.rstrip("/") + path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        req = urllib.request.Request(url, data=body, method=self.command)
        for k, v in self.headers.items():
            if k.lower() == "host":
                continue
            req.add_header(k, v)
        req.add_header("X-Forwarded-Prefix", PREFIX)
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                self.send_response(resp.status)
                for k, v in resp.headers.items():
                    if k.lower() in {"transfer-encoding", "connection"}:
                        continue
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(resp.read())
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            self.end_headers()
            self.wfile.write(e.read() or b"")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--listen", default="127.0.0.1:3099")
    p.add_argument("--upstream", default="http://127.0.0.1:3002")
    args = p.parse_args()
    host, port_s = args.listen.rsplit(":", 1)
    Handler.upstream = args.upstream
    httpd = http.server.HTTPServer((host, int(port_s)), Handler)
    print(f"Gate-C proxy {args.listen} -> {args.upstream} (strip {PREFIX})")
    httpd.serve_forever()


if __name__ == "__main__":
    main()