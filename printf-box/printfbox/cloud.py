"""Optional link to the printf cloud (printf.college).

The box *pulls* orders over outbound HTTPS, so it works behind any shop
router / college network / mobile hotspot with no port forwarding and no
public IP. It then pushes status changes back so the student's app can
say "printing", "ready for pickup - code K7Q2", etc.

The endpoint contract is a proposal to agree with the printf team; see
docs/CLOUD_API.md.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request
from typing import Callable

from . import intake
from .models import Order
from .server import options_from
from .store import Store

log = logging.getLogger("printfbox.cloud")
MAX_DOWNLOAD = intake.MAX_FILE_BYTES


class CloudClient:
    def __init__(self, base_url: str, token: str, opener: Callable = urllib.request.urlopen):
        self.base = base_url.rstrip("/")
        self.token = token
        self._open = opener

    def _req(self, method: str, path_or_url: str, body: dict | None = None, raw: bool = False):
        url = path_or_url if path_or_url.startswith("http") else self.base + path_or_url
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        with self._open(req, timeout=30) as resp:
            payload = resp.read(MAX_DOWNLOAD + 1)
            if len(payload) > MAX_DOWNLOAD:
                raise ValueError("download too large")
            return payload if raw else json.loads(payload or b"null")

    def pending(self) -> list[dict]:
        return self._req("GET", "/box/v1/orders?status=paid") or []

    def download(self, url: str) -> bytes:
        return self._req("GET", url, raw=True)

    def claim(self, external_id: str, code: str) -> None:
        self._req("POST", f"/box/v1/orders/{external_id}/claim", {"pickup_code": code})

    def push_status(self, order: Order) -> None:
        self._req("POST", f"/box/v1/orders/{order.external_id}/status", {
            "status": order.status, "pickup_code": order.code, "printer": order.printer, "error": order.error,
        })


class CloudSync:
    def __init__(self, client: CloudClient, store: Store, data_dir: str, interval: float = 5.0):
        self.client = client
        self.store = store
        self.data_dir = data_dir
        self.interval = interval
        self._stop = threading.Event()

    def on_status(self, order: Order) -> None:
        if order.source == "cloud" and order.external_id:
            self.client.push_status(order)

    def pull_once(self) -> int:
        new = 0
        for remote in self.client.pending():
            ext = str(remote["id"])
            if self.store.by_external_id(ext):
                continue  # already have it (e.g. claim call failed last time)
            files = [(f["name"], self.client.download(f["url"])) for f in remote["files"]]
            order = intake.create_order(
                self.store, self.data_dir, remote["customer_name"], remote.get("customer_phone", ""),
                files, options_from(remote.get("options", {})), source="cloud", external_id=ext,
            )
            self.client.claim(ext, order.code)
            new += 1
        return new

    def run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                n = self.pull_once()
                if n:
                    log.info("pulled %d new order(s) from cloud", n)
            except Exception as e:
                log.warning("cloud pull failed: %s", e)
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()
