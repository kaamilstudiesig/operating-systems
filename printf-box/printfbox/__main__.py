"""Entry point: `python -m printfbox --config printers.json`."""

from __future__ import annotations

import argparse
import logging
import shutil
import subprocess
import threading
from pathlib import Path

from .backends import CupsBackend, DryRunBackend
from .config import Config
from .server import make_server
from .store import Store
from .worker import Dispatcher


def detect() -> None:
    """Print the CUPS queues on this machine to help write printers.json."""
    if not shutil.which("lpstat"):
        print("CUPS not installed: sudo apt install cups")
        return
    print(subprocess.run(["lpstat", "-e"], capture_output=True, text=True).stdout or "no CUPS queues found")
    print("Add USB/network printers with: sudo lpadmin -p NAME -E -v <uri> -m everywhere")
    print("Find URIs with: lpinfo -v")


def main() -> None:
    ap = argparse.ArgumentParser(prog="printfbox")
    ap.add_argument("--config", default="printers.json")
    ap.add_argument("command", nargs="?", default="run", choices=["run", "detect"])
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    if args.command == "detect":
        return detect()

    cfg = Config.load(args.config)
    data = Path(cfg.data_dir)
    data.mkdir(parents=True, exist_ok=True)
    store = Store(data / "printfbox.db")
    backend = CupsBackend() if cfg.backend == "cups" else DryRunBackend(data / "dryrun", delay=3)

    sync = None
    if cfg.cloud_url:
        from .cloud import CloudClient, CloudSync
        sync = CloudSync(CloudClient(cfg.cloud_url, cfg.cloud_token), store, cfg.data_dir)

    dispatcher = Dispatcher(cfg, store, backend, on_status=sync.on_status if sync else None)
    threading.Thread(target=dispatcher.run_forever, daemon=True, name="dispatcher").start()
    if sync:
        threading.Thread(target=sync.run_forever, daemon=True, name="cloud").start()

    server = make_server(dispatcher)
    logging.info("printf-box %s backend, dashboard on http://%s", cfg.backend, cfg.listen)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        dispatcher.stop()
        if sync:
            sync.stop()


if __name__ == "__main__":
    main()
