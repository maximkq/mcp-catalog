"""Local graph UI + JSON API.  python serve.py"""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from catalog import ensure_db, get_item, graph_payload, rank_for_task, search, tops

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
HOST, PORT = "127.0.0.1", 8765


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {fmt % args}")

    def _json(self, payload, code: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path, content_type: str) -> None:
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        con = ensure_db()
        if parsed.path in ("/", "/index.html"):
            self._file(WEB / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/api/graph":
            domain = (qs.get("domain") or [None])[0]
            self._json(graph_payload(con, domain))
            return
        if parsed.path == "/api/rank":
            task = (qs.get("task") or [""])[0]
            self._json(rank_for_task(con, task))
            return
        if parsed.path == "/api/tops":
            domain = (qs.get("domain") or [None])[0]
            task = (qs.get("task") or [None])[0]
            k = int((qs.get("k") or ["3"])[0] or 3)
            self._json(tops(con, domain=domain, task=task, k=k))
            return
        if parsed.path == "/api/search":
            self._json(search(con, (qs.get("q") or [""])[0], (qs.get("kind") or [None])[0]))
            return
        if parsed.path.startswith("/api/item/"):
            item = get_item(con, parsed.path.removeprefix("/api/item/"))
            self._json(item or {"error": "not found"}, 200 if item else 404)
            return
        self._json({"error": "not found"}, 404)


def main() -> None:
    ensure_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Graph UI  http://{HOST}:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
