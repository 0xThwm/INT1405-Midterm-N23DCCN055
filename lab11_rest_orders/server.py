"""Vỏ HTTP (http.server của stdlib) bọc quanh Api. In trace theo định dạng slide."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
from app import Api


def make_handler(api: Api):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _run(self):
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 <= length <= 1_000_000:                  # header hỏng / body quá lớn
                self.close_connection = True
                self.send_response(400)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = self.rfile.read(length) if length else b""
            r = api.handle(self.command, self.path, dict(self.headers.items()), body)
            payload = b"" if r.body is None else json.dumps(r.body, ensure_ascii=False).encode()
            self.send_response(r.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            for k, v in r.headers.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)

        # PATCH/OPTIONS/HEAD cũng đi qua Api để trả 405 + Allow (thay vì 501 mặc định của http.server)
        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _run

        def log_message(self, *args):          # tắt log mặc định, đã có trace riêng
            pass

    return Handler


def start(api: Api | None = None, host: str = config.HOST, port: int = 0):
    """Chạy server ở thread nền. port=0 -> hệ điều hành chọn cổng trống. Trả (server, api, base_url)."""
    api = api or Api()
    srv = ThreadingHTTPServer((host, port), make_handler(api))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, api, f"http://{host}:{srv.server_address[1]}"
