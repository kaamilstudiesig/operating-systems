"""Turn uploaded files + options into a stored, queued order."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from . import documents
from .models import Order, PrintOptions
from .store import Store

MAX_FILE_BYTES = 100 * 1024 * 1024


def _safe_name(name: str) -> str:
    name = Path(name).name or "file"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[-80:]


def create_order(
    store: Store,
    data_dir: str | Path,
    customer_name: str,
    customer_phone: str,
    files: list[tuple[str, bytes]],
    options: PrintOptions,
    source: str = "local",
    external_id: str = "",
) -> Order:
    customer_name = customer_name.strip()
    if not customer_name:
        raise ValueError("customer name is required")
    if not files:
        raise ValueError("at least one file is required")
    options.validate()
    folder = Path(data_dir) / "files" / uuid.uuid4().hex
    folder.mkdir(parents=True)
    stored: list[str] = []
    pages = 0
    for name, content in files:
        ext = Path(name).suffix.lower()
        if ext not in documents.ALLOWED_EXT:
            raise ValueError(f"{name}: unsupported file type")
        if len(content) > MAX_FILE_BYTES:
            raise ValueError(f"{name}: file too large")
        path = folder / f"{len(stored):02d}_{_safe_name(name)}"
        path.write_bytes(content)
        printable = documents.to_printable(path)
        pages += documents.count_pages(printable)
        stored.append(str(printable))
    return store.create(customer_name, customer_phone.strip(), stored, options, pages, source, external_id)
