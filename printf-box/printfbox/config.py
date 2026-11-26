"""Box configuration: which printers exist and what they can do."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PrinterConfig:
    name: str  # our friendly name, shown to the operator
    cups_queue: str  # the CUPS queue name (`lpstat -p` shows these)
    color: bool = False
    duplex: bool = False
    papers: list[str] = field(default_factory=lambda: ["A4"])
    ppm: int = 15  # pages per minute, used to estimate wait time
    enabled: bool = True


@dataclass
class Config:
    printers: list[PrinterConfig]
    backend: str = "dryrun"  # "cups" on a real box, "dryrun" for dev/tests
    data_dir: str = "./data"
    listen: str = "0.0.0.0:8631"
    cover_sheet: bool = True
    api_token: str = ""  # if set, required as "Authorization: Bearer <token>"
    cloud_url: str = ""  # printf cloud endpoint to pull orders from (optional)
    cloud_token: str = ""
    poll_seconds: float = 2.0

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        raw = json.loads(Path(path).read_text())
        printers = [PrinterConfig(**p) for p in raw.pop("printers", [])]
        if not printers:
            raise ValueError("config needs at least one printer")
        names = [p.name for p in printers]
        if len(set(names)) != len(names):
            raise ValueError("printer names must be unique")
        return cls(printers=printers, **raw)
