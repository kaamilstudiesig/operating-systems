"""Separator / job-ticket sheet printed in front of every order.

This is what removes the "whose printout is this?" problem: each stack
starts with a page showing the pickup code in huge letters, the student's
name, and exactly what finishing work the operator still has to do.

Written with no dependencies: it emits a tiny, valid single-page PDF.
"""

from __future__ import annotations

import time
from pathlib import Path

from .models import Order


def _esc(text: str) -> str:
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def ticket_lines(order: Order) -> list[tuple[int, str]]:
    """(font size, text) pairs, top to bottom."""
    o = order.options
    finishing = []
    if o.binding != "none":
        finishing.append(f"BINDING: {o.binding.upper()}")
    if o.notes.strip():
        finishing.append(f"NOTE: {o.notes.strip()}")
    lines = [
        (96, order.code),
        (28, order.customer_name),
        (16, order.customer_phone),
        (12, ""),
        (14, f"{len(order.files)} file(s), {order.pages} page(s) x {o.copies} cop{'y' if o.copies == 1 else 'ies'}"),
        (14, f"{'Colour' if o.color else 'B/W'} | {'Double' if o.duplex else 'Single'}-sided | {o.paper}"
             + (f" | pages {o.page_range}" if o.page_range else "")),
        (14, f"Printer: {order.printer or '-'}   Order #{order.id}"),
        (12, ""),
    ]
    if finishing:
        lines += [(22, "TO DO BEFORE HANDOVER:")] + [(20, f) for f in finishing]
    else:
        lines.append((22, "No finishing - hand over as is"))
    lines += [(12, ""), (10, time.strftime("%d %b %Y %H:%M", time.localtime(order.created_at or time.time())))]
    return lines


def render_pdf(order: Order, path: str | Path) -> Path:
    width, height = 595, 842  # A4 in points
    y = height - 150
    ops = ["BT"]
    for size, text in ticket_lines(order):
        ops.append(f"/F1 {size} Tf 1 0 0 1 60 {y} Tm ({_esc(text)}) Tj")
        y -= int(size * 1.35) + 4
    ops.append("ET")
    # Thick border so the sheet is easy to spot in a stack.
    ops.append(f"6 w 30 30 {width - 60} {height - 60} re S")
    stream = "\n".join(ops).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width} {height}] "
        f"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>".encode(),
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path = Path(path)
    path.write_bytes(bytes(out))
    return path
