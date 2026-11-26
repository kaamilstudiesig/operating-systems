"""File handling: page counting, conversion to printable formats."""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

PDF_EXT = {".pdf"}
IMAGE_EXT = {".jpg", ".jpeg", ".png"}
OFFICE_EXT = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".odp", ".txt"}
ALLOWED_EXT = PDF_EXT | IMAGE_EXT | OFFICE_EXT

_PAGE = re.compile(rb"/Type\s*/Page(?![s\w])")
_COUNT = re.compile(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", re.S)


def count_pages(path: str | Path) -> int:
    """Best-effort page count. Exact if `pypdf` is installed."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return 1
    if ext != ".pdf":
        return 0
    try:
        from pypdf import PdfReader  # optional dependency

        return len(PdfReader(str(path)).pages)
    except ImportError:
        pass
    except Exception:
        pass
    data = path.read_bytes()
    counts = [int(m) for m in _COUNT.findall(data)]
    if counts:
        return max(counts)  # root /Pages node holds the total
    return len(_PAGE.findall(data))


def to_printable(path: Path) -> Path:
    """Convert office documents to PDF with LibreOffice (if installed).

    CUPS can print PDF and images directly; Word/PowerPoint need converting
    first, which also makes the page count (and so the price) exact.
    """
    ext = path.suffix.lower()
    if ext in PDF_EXT | IMAGE_EXT:
        return path
    if ext not in OFFICE_EXT:
        raise ValueError(f"unsupported file type: {ext}")
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise ValueError(f"{ext} files need LibreOffice on the box (apt install libreoffice-core)")
    subprocess.run(
        [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(path.parent), str(path)],
        check=True,
        capture_output=True,
        timeout=180,
    )
    out = path.with_suffix(".pdf")
    if not out.exists():
        raise ValueError(f"conversion of {path.name} failed")
    return out
