"""SQLite persistence. One file, survives reboots and power cuts."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .models import QUEUED, Order, PrintOptions

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL DEFAULT '',
    files TEXT NOT NULL,
    options TEXT NOT NULL,
    status TEXT NOT NULL,
    printer TEXT,
    pages INTEGER NOT NULL DEFAULT 0,
    cups_job_ids TEXT NOT NULL DEFAULT '[]',
    error TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'local',
    external_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_status ON orders(status);
"""

# No 0/O/1/I so codes are easy to read out loud at the counter.
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class Store:
    def __init__(self, path: str | Path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def _new_code(self) -> str:
        while True:
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
            if not self._db.execute(
                "SELECT 1 FROM orders WHERE code=?", (code,)
            ).fetchone():
                return code

    def create(
        self,
        customer_name: str,
        customer_phone: str,
        files: list[str],
        options: PrintOptions,
        pages: int,
        source: str = "local",
        external_id: str = "",
    ) -> Order:
        options.validate()
        now = time.time()
        with self._lock, self._db:
            code = self._new_code()
            cur = self._db.execute(
                "INSERT INTO orders (code, customer_name, customer_phone, files,"
                " options, status, pages, source, external_id, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    code,
                    customer_name,
                    customer_phone,
                    json.dumps(files),
                    json.dumps(options.__dict__),
                    QUEUED,
                    pages,
                    source,
                    external_id,
                    now,
                    now,
                ),
            )
            return self.get(cur.lastrowid)

    def get(self, order_id: int) -> Order | None:
        row = self._db.execute(
            "SELECT * FROM orders WHERE id=?", (order_id,)
        ).fetchone()
        return _row_to_order(row) if row else None

    def by_external_id(self, external_id: str) -> Order | None:
        row = self._db.execute(
            "SELECT * FROM orders WHERE external_id=? AND source='cloud'",
            (external_id,),
        ).fetchone()
        return _row_to_order(row) if row else None

    def list(self, statuses: tuple[str, ...] | None = None) -> list[Order]:
        if statuses:
            marks = ",".join("?" * len(statuses))
            rows = self._db.execute(
                f"SELECT * FROM orders WHERE status IN ({marks}) ORDER BY id",
                statuses,
            ).fetchall()
        else:
            rows = self._db.execute("SELECT * FROM orders ORDER BY id").fetchall()
        return [_row_to_order(r) for r in rows]

    def update(self, order: Order, **fields) -> Order:
        for k, v in fields.items():
            setattr(order, k, v)
        order.updated_at = time.time()
        with self._lock, self._db:
            self._db.execute(
                "UPDATE orders SET status=?, printer=?, cups_job_ids=?, error=?,"
                " updated_at=? WHERE id=?",
                (
                    order.status,
                    order.printer,
                    json.dumps(order.cups_job_ids),
                    order.error,
                    order.updated_at,
                    order.id,
                ),
            )
        return order


def _row_to_order(row: sqlite3.Row) -> Order:
    return Order(
        id=row["id"],
        code=row["code"],
        customer_name=row["customer_name"],
        customer_phone=row["customer_phone"],
        files=json.loads(row["files"]),
        options=PrintOptions(**json.loads(row["options"])),
        status=row["status"],
        printer=row["printer"],
        pages=row["pages"],
        cups_job_ids=json.loads(row["cups_job_ids"]),
        error=row["error"],
        source=row["source"],
        external_id=row["external_id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
