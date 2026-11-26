"""Printer backends.

`CupsBackend` talks to the local CUPS daemon through the standard `lp` /
`lpstat` / `cancel` tools, so any printer CUPS can drive (USB or network,
including driverless IPP Everywhere printers) works without extra code.

`DryRunBackend` pretends to print: it copies files to a folder and marks
jobs done after a delay. Use it for development, demos and tests.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .config import PrinterConfig
from .models import PrintOptions

# Job states we care about (subset of IPP job-state).
PENDING = "pending"
DONE = "completed"
ERROR = "error"


class Backend:
    def submit(
        self, printer: PrinterConfig, path: str, opts: PrintOptions | None, title: str
    ) -> str:
        """Send one file to a printer. Returns a backend job id."""
        raise NotImplementedError

    def job_state(self, printer: PrinterConfig, job_id: str) -> str:
        raise NotImplementedError

    def printer_ready(self, printer: PrinterConfig) -> tuple[bool, str]:
        """(ok, human readable status)."""
        raise NotImplementedError

    def cancel(self, printer: PrinterConfig, job_id: str) -> None:
        raise NotImplementedError


def lp_args(printer: PrinterConfig, path: str, opts: PrintOptions | None, title: str) -> list[str]:
    """Build the `lp` command line. `opts=None` means a plain single sheet."""
    args = ["lp", "-d", printer.cups_queue, "-t", title[:60]]
    if opts is None:
        args += ["-n", "1", "-o", "sides=one-sided", "-o", "print-color-mode=monochrome"]
    else:
        args += ["-n", str(opts.copies), "-o", "collate=true"]
        args += ["-o", "sides=" + ("two-sided-long-edge" if opts.duplex else "one-sided")]
        args += ["-o", "print-color-mode=" + ("color" if opts.color else "monochrome")]
        args += ["-o", "media=" + opts.paper]
        if opts.page_range:
            args += ["-o", "page-ranges=" + opts.page_range]
    args += ["--", path]
    return args


class CupsBackend(Backend):
    REQUEST_ID = re.compile(r"request id is (\S+)")

    def __init__(self, runner=subprocess.run):
        self._run = runner

    def _out(self, args: list[str]) -> str:
        res = self._run(args, capture_output=True, text=True, timeout=30)
        if res.returncode != 0:
            raise RuntimeError((res.stderr or res.stdout).strip() or f"{args[0]} failed")
        return res.stdout

    def submit(self, printer, path, opts, title):
        out = self._out(lp_args(printer, path, opts, title))
        m = self.REQUEST_ID.search(out)
        if not m:
            raise RuntimeError(f"could not parse lp output: {out!r}")
        return m.group(1)

    def job_state(self, printer, job_id):
        active = self._out(["lpstat", "-W", "not-completed", "-o", printer.cups_queue])
        if any(line.split()[:1] == [job_id] for line in active.splitlines()):
            return PENDING
        done = self._out(["lpstat", "-W", "completed", "-o", printer.cups_queue])
        if any(line.split()[:1] == [job_id] for line in done.splitlines()):
            return DONE
        # Not active and not in the completed list: cancelled or aborted.
        return ERROR

    def printer_ready(self, printer):
        try:
            out = self._out(["lpstat", "-p", printer.cups_queue]).strip()
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            return False, str(e)
        first = out.splitlines()[0] if out else ""
        ok = "disabled" not in first
        return ok, out.replace("\n", " ") or "unknown"

    def cancel(self, printer, job_id):
        self._out(["cancel", job_id])


class DryRunBackend(Backend):
    def __init__(self, out_dir: str | Path, delay: float = 1.0):
        self.out_dir = Path(out_dir)
        self.delay = delay
        self.offline: set[str] = set()  # printer names to simulate as broken
        self.submitted: list[tuple[str, str, PrintOptions | None, str]] = []
        self._jobs: dict[str, float] = {}
        self._failed: set[str] = set()
        self._n = 0
        self._lock = threading.Lock()

    def submit(self, printer, path, opts, title):
        if printer.name in self.offline:
            raise RuntimeError(f"{printer.name} is offline")
        with self._lock:
            self._n += 1
            job_id = f"{printer.cups_queue}-{self._n}"
            self._jobs[job_id] = time.time() + self.delay
            self.submitted.append((printer.name, path, opts, title))
        dest = self.out_dir / printer.name
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy(path, dest / f"{job_id}_{Path(path).name}")
        return job_id

    def fail_job(self, job_id: str) -> None:
        self._failed.add(job_id)

    def job_state(self, printer, job_id):
        if job_id in self._failed:
            return ERROR
        return DONE if time.time() >= self._jobs.get(job_id, 0) else PENDING

    def printer_ready(self, printer):
        if printer.name in self.offline:
            return False, "offline (simulated)"
        return True, "idle (dry run)"

    def cancel(self, printer, job_id):
        self._failed.add(job_id)
