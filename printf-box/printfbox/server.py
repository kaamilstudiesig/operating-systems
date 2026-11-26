"""Local HTTP API + operator dashboard (stdlib only)."""

from __future__ import annotations

import json
import logging
from email import policy
from email.parser import BytesParser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import intake, models
from .models import PrintOptions
from .worker import Dispatcher

log = logging.getLogger("printfbox.server")
DASHBOARD = (Path(__file__).parent / "dashboard.html").read_bytes()
TRUE = {"1", "true", "yes", "on"}


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], list[tuple[str, bytes]]]:
    msg = BytesParser(policy=policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body
    )
    fields: dict[str, str] = {}
    files: list[tuple[str, bytes]] = []
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            files.append((filename, payload))
        elif name:
            fields[name] = payload.decode("utf-8", "replace")
    return fields, files


def options_from(fields: dict) -> PrintOptions:
    def flag(k):
        v = fields.get(k, False)
        return v if isinstance(v, bool) else str(v).lower() in TRUE

    return PrintOptions(
        copies=int(fields.get("copies", 1) or 1),
        color=flag("color"),
        duplex=flag("duplex"),
        paper=str(fields.get("paper", "A4") or "A4"),
        page_range=str(fields.get("page_range", "") or "").replace(" ", ""),
        binding=str(fields.get("binding", "none") or "none"),
        notes=str(fields.get("notes", "") or "")[:500],
    )


def make_handler(dispatcher: Dispatcher):
    cfg = dispatcher.cfg
    store = dispatcher.store

    class Handler(BaseHTTPRequestHandler):
        server_version = "printf-box"

        def log_message(self, fmt, *args):
            log.debug("%s " + fmt, self.address_string(), *args)

        def _json(self, obj, status=HTTPStatus.OK):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            if not cfg.api_token:
                return True
            if self.headers.get("Authorization", "") == f"Bearer {cfg.api_token}":
                return True
            self._json({"error": "unauthorized"}, HTTPStatus.UNAUTHORIZED)
            return False

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/":
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(DASHBOARD)))
                self.end_headers()
                self.wfile.write(DASHBOARD)
                return
            if url.path == "/api/health":
                return self._json({"ok": True})
            if not self._authorized():
                return
            if url.path == "/api/printers":
                load = dispatcher.queued_sheets()
                out = []
                for p in cfg.printers:
                    ok, status = dispatcher.backend.printer_ready(p)
                    out.append({**p.__dict__, "online": ok, "status": status, "queued_sheets": load.get(p.name, 0)})
                return self._json(out)
            if url.path == "/api/orders":
                q = parse_qs(url.query).get("status", [""])[0]
                statuses = tuple(s for s in q.split(",") if s in models.STATUSES) or None
                return self._json([o.to_dict() for o in store.list(statuses)])
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

        def do_POST(self):
            if not self._authorized():
                return
            url = urlparse(self.path)
            length = int(self.headers.get("Content-Length", 0))
            if length > intake.MAX_FILE_BYTES * 2:
                return self._json({"error": "request too large"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            body = self.rfile.read(length)
            parts = url.path.strip("/").split("/")
            try:
                if parts == ["api", "orders"]:
                    ctype = self.headers.get("Content-Type", "")
                    if not ctype.startswith("multipart/form-data"):
                        raise ValueError("send multipart/form-data with one or more 'file' fields")
                    fields, files = parse_multipart(ctype, body)
                    order = intake.create_order(
                        store, cfg.data_dir, fields.get("name", ""), fields.get("phone", ""),
                        files, options_from(fields),
                    )
                    return self._json(order.to_dict(), HTTPStatus.CREATED)
                if len(parts) == 4 and parts[:2] == ["api", "orders"] and parts[3] == "action":
                    order = store.get(int(parts[2]))
                    if not order:
                        return self._json({"error": "no such order"}, HTTPStatus.NOT_FOUND)
                    action = json.loads(body or b"{}").get("action", "")
                    return self._json(dispatcher.action(order, action).to_dict())
            except ValueError as e:
                return self._json({"error": str(e)}, HTTPStatus.BAD_REQUEST)
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    return Handler


def make_server(dispatcher: Dispatcher) -> ThreadingHTTPServer:
    host, _, port = dispatcher.cfg.listen.rpartition(":")
    return ThreadingHTTPServer((host or "0.0.0.0", int(port)), make_handler(dispatcher))
