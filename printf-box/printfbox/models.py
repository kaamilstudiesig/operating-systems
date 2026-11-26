"""Order model and the status lifecycle."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

# Lifecycle:
#   queued -> printing -> (finishing ->) ready -> collected
#                     \-> failed (retryable)
QUEUED = "queued"
PRINTING = "printing"
FINISHING = "finishing"  # printed, but needs a human: binding, stapling...
READY = "ready"  # waiting at the counter for pickup
COLLECTED = "collected"
FAILED = "failed"
STATUSES = (QUEUED, PRINTING, FINISHING, READY, COLLECTED, FAILED)

BINDINGS = ("none", "staple", "spiral", "soft", "hard")
PAPERS = ("A4", "A3", "Letter", "Legal")


@dataclass
class PrintOptions:
    copies: int = 1
    color: bool = False
    duplex: bool = False
    paper: str = "A4"
    page_range: str = ""  # CUPS syntax, e.g. "1-5,8"
    binding: str = "none"
    notes: str = ""  # free text: "transparent cover", "print slides 2 per page"

    def validate(self) -> None:
        if not 1 <= self.copies <= 500:
            raise ValueError("copies must be between 1 and 500")
        if self.paper not in PAPERS:
            raise ValueError(f"paper must be one of {PAPERS}")
        if self.binding not in BINDINGS:
            raise ValueError(f"binding must be one of {BINDINGS}")
        if self.page_range and not all(
            c.isdigit() or c in ",-" for c in self.page_range
        ):
            raise ValueError("page_range may only contain digits, ',' and '-'")

    @property
    def needs_finishing(self) -> bool:
        return self.binding != "none" or bool(self.notes.strip())


@dataclass
class Order:
    id: int | None
    code: str  # short human-readable pickup code, e.g. "K7Q2"
    customer_name: str
    customer_phone: str
    files: list[str]  # stored file paths
    options: PrintOptions
    status: str = QUEUED
    printer: str | None = None
    pages: int = 0  # pages per copy (all files)
    cups_job_ids: list[str] = field(default_factory=list)
    error: str = ""
    source: str = "local"  # "local" or "cloud"
    external_id: str = ""  # id in the printf cloud, if any
    created_at: float = 0.0
    updated_at: float = 0.0

    @property
    def sheets_total(self) -> int:
        per_copy = self.pages
        if self.options.duplex:
            per_copy = (per_copy + 1) // 2
        return per_copy * self.options.copies

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sheets_total"] = self.sheets_total
        d["needs_finishing"] = self.options.needs_finishing
        return d

    def options_json(self) -> str:
        return json.dumps(asdict(self.options))
