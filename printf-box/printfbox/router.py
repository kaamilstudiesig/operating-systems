"""Pick which printer an order goes to.

Rules, in order:
1. Hard requirements: printer enabled, online, supports the paper size,
   colour if the order is colour, duplex if the order is double-sided.
2. Don't waste colour printers on B/W jobs unless they're the only option
   (colour pages cost the shop 5-10x more in ink/toner).
3. Among what's left, pick the one that will finish this order soonest
   (sheets already queued on it / its pages-per-minute).
"""

from __future__ import annotations

from .backends import Backend
from .config import PrinterConfig
from .models import Order


class NoPrinterAvailable(Exception):
    pass


def capable(p: PrinterConfig, order: Order) -> bool:
    o = order.options
    return (
        p.enabled
        and o.paper in p.papers
        and (p.color or not o.color)
        and (p.duplex or not o.duplex)
    )


def choose_printer(
    printers: list[PrinterConfig],
    order: Order,
    backend: Backend,
    queued_sheets: dict[str, int],
) -> PrinterConfig:
    candidates = [p for p in printers if capable(p, order)]
    if not candidates:
        raise NoPrinterAvailable(
            "no configured printer can do "
            f"{'colour' if order.options.color else 'B/W'}"
            f"{' duplex' if order.options.duplex else ''} on {order.options.paper}"
        )
    online = [p for p in candidates if backend.printer_ready(p)[0]]
    if not online:
        raise NoPrinterAvailable("all suitable printers are offline: " + ", ".join(p.name for p in candidates))

    def cost(p: PrinterConfig):
        wasted_colour = p.color and not order.options.color
        eta = (queued_sheets.get(p.name, 0) + order.sheets_total) / max(p.ppm, 1)
        return (wasted_colour, eta, p.name)

    return min(online, key=cost)
