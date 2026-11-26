"""The dispatcher loop: queued -> printing -> finishing/ready."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from . import coversheet, models
from .backends import DONE, ERROR, Backend
from .config import Config, PrinterConfig
from .models import Order
from .router import NoPrinterAvailable, choose_printer
from .store import Store

log = logging.getLogger("printfbox.worker")

StatusHook = Callable[[Order], None]


class Dispatcher:
    def __init__(self, cfg: Config, store: Store, backend: Backend, on_status: StatusHook | None = None):
        self.cfg = cfg
        self.store = store
        self.backend = backend
        self.on_status = on_status or (lambda order: None)
        self._printers = {p.name: p for p in cfg.printers}
        self._stop = threading.Event()
        self.tickets_dir = Path(cfg.data_dir) / "tickets"
        self.tickets_dir.mkdir(parents=True, exist_ok=True)

    # -- helpers -----------------------------------------------------------
    def _set(self, order: Order, **fields) -> Order:
        before = order.status
        self.store.update(order, **fields)
        if order.status != before:
            log.info("order %s (%s): %s -> %s", order.id, order.code, before, order.status)
            try:
                self.on_status(order)
            except Exception:  # never let a webhook/cloud failure stop printing
                log.exception("status hook failed for order %s", order.id)
        return order

    def queued_sheets(self) -> dict[str, int]:
        load: dict[str, int] = {}
        for o in self.store.list((models.PRINTING,)):
            if o.printer:
                load[o.printer] = load.get(o.printer, 0) + o.sheets_total
        return load

    # -- one pass ----------------------------------------------------------
    def tick(self) -> None:
        self._poll_printing()
        self._dispatch_queued()

    def _poll_printing(self) -> None:
        for order in self.store.list((models.PRINTING,)):
            printer = self._printers.get(order.printer or "")
            if not printer:
                self._set(order, status=models.FAILED, error=f"unknown printer {order.printer}")
                continue
            try:
                states = [self.backend.job_state(printer, j) for j in order.cups_job_ids]
            except Exception as e:
                log.warning("could not poll %s: %s", printer.name, e)
                continue
            if ERROR in states:
                self._set(order, status=models.FAILED, error=f"job cancelled/aborted on {printer.name}")
            elif all(s == DONE for s in states):
                nxt = models.FINISHING if order.options.needs_finishing else models.READY
                self._set(order, status=nxt, error="")

    def _dispatch_queued(self) -> None:
        for order in self.store.list((models.QUEUED,)):
            try:
                printer = choose_printer(self.cfg.printers, order, self.backend, self.queued_sheets())
            except NoPrinterAvailable as e:
                if order.error != str(e):
                    self.store.update(order, error=str(e))  # stay queued, retry next tick
                continue
            self._submit(order, printer)

    def _submit(self, order: Order, printer: PrinterConfig) -> None:
        order.printer = printer.name
        job_ids: list[str] = []
        try:
            if self.cfg.cover_sheet:
                ticket = coversheet.render_pdf(order, self.tickets_dir / f"{order.id}.pdf")
                job_ids.append(self.backend.submit(printer, str(ticket), None, f"{order.code} ticket"))
            for i, f in enumerate(order.files, 1):
                title = f"{order.code} {order.customer_name} ({i}/{len(order.files)})"
                job_ids.append(self.backend.submit(printer, f, order.options, title))
        except Exception as e:
            log.error("submit of order %s to %s failed: %s", order.id, printer.name, e)
            for j in job_ids:  # don't leave half an order on the printer
                try:
                    self.backend.cancel(printer, j)
                except Exception:
                    pass
            self.store.update(order, printer=None, error=f"{printer.name}: {e}")
            return
        self._set(order, status=models.PRINTING, printer=printer.name, cups_job_ids=job_ids, error="")

    # -- operator actions --------------------------------------------------
    def action(self, order: Order, action: str) -> Order:
        transitions = {
            "finished": ({models.FINISHING}, models.READY),
            "collected": ({models.READY, models.FINISHING}, models.COLLECTED),
            "retry": ({models.FAILED}, models.QUEUED),
            "reprint": ({models.READY, models.FINISHING, models.COLLECTED}, models.QUEUED),
        }
        if action == "cancel":
            printer = self._printers.get(order.printer or "")
            if order.status == models.PRINTING and printer:
                for j in order.cups_job_ids:
                    try:
                        self.backend.cancel(printer, j)
                    except Exception as e:
                        log.warning("cancel %s failed: %s", j, e)
            return self._set(order, status=models.FAILED, error="cancelled by operator")
        if action not in transitions:
            raise ValueError(f"unknown action {action!r}")
        allowed, target = transitions[action]
        if order.status not in allowed:
            raise ValueError(f"cannot {action} an order that is {order.status}")
        return self._set(order, status=target, printer=None if target == models.QUEUED else order.printer,
                         cups_job_ids=[] if target == models.QUEUED else order.cups_job_ids, error="")

    # -- loop --------------------------------------------------------------
    def run_forever(self) -> None:
        log.info("dispatcher started with %d printer(s)", len(self.cfg.printers))
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("dispatcher tick failed")
            self._stop.wait(self.cfg.poll_seconds)

    def stop(self) -> None:
        self._stop.set()
