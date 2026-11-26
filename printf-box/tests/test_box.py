import json
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

from printfbox import coversheet, documents, models
from printfbox.backends import CupsBackend, DryRunBackend, lp_args
from printfbox.cloud import CloudSync
from printfbox.config import Config, PrinterConfig
from printfbox.intake import create_order
from printfbox.models import PrintOptions
from printfbox.router import NoPrinterAvailable, choose_printer
from printfbox.server import make_server
from printfbox.store import Store
from printfbox.worker import Dispatcher


def fake_pdf(pages: int) -> bytes:
    kids = " ".join(f"{i + 3} 0 R" for i in range(pages))
    objs = [b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj",
            f"2 0 obj << /Type /Pages /Kids [{kids}] /Count {pages} >> endobj".encode()]
    objs += [f"{i + 3} 0 obj << /Type /Page /Parent 2 0 R >> endobj".encode() for i in range(pages)]
    return b"%PDF-1.4\n" + b"\n".join(objs) + b"\n%%EOF"


PRINTERS = [
    PrinterConfig("bw1", "Q_BW1", color=False, duplex=True, ppm=20),
    PrinterConfig("bw2", "Q_BW2", color=False, duplex=False, ppm=10),
    PrinterConfig("col", "Q_COL", color=True, duplex=False, papers=["A4", "A3"], ppm=8),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cfg = Config(printers=[PrinterConfig(**p.__dict__) for p in PRINTERS],
                          data_dir=str(self.dir), poll_seconds=0.05)
        self.store = Store(self.dir / "t.db")
        self.backend = DryRunBackend(self.dir / "out", delay=0)
        self.events = []
        self.d = Dispatcher(self.cfg, self.store, self.backend, on_status=lambda o: self.events.append((o.id, o.status)))

    def tearDown(self):
        self.tmp.cleanup()

    def order(self, pages=3, **opts):
        return create_order(self.store, self.dir, "Asha R", "98450", [("notes.pdf", fake_pdf(pages))], PrintOptions(**opts))


class TestDocuments(Base):
    def test_page_count(self):
        p = self.dir / "a.pdf"
        p.write_bytes(fake_pdf(7))
        self.assertEqual(documents.count_pages(p), 7)

    def test_coversheet_is_pdf_with_code(self):
        o = self.order(binding="spiral", notes="transparent cover")
        pdf = coversheet.render_pdf(o, self.dir / "c.pdf").read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(o.code.encode(), pdf)
        self.assertIn(b"BINDING: SPIRAL", pdf)
        self.assertEqual(documents.count_pages(self.dir / "c.pdf"), 1)

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            create_order(self.store, self.dir, "X", "", [("virus.exe", b"MZ")], PrintOptions())
        with self.assertRaises(ValueError):
            self.order(binding="glue-gun")
        with self.assertRaises(ValueError):
            self.order(page_range="1-3; rm -rf /")


class TestRouting(Base):
    def test_bw_avoids_colour_printer(self):
        o = self.order()
        self.assertIn(choose_printer(self.cfg.printers, o, self.backend, {}).name, {"bw1", "bw2"})

    def test_colour_and_a3(self):
        self.assertEqual(choose_printer(self.cfg.printers, self.order(color=True), self.backend, {}).name, "col")
        self.assertEqual(choose_printer(self.cfg.printers, self.order(paper="A3"), self.backend, {}).name, "col")

    def test_duplex_needs_duplex_printer(self):
        self.assertEqual(choose_printer(self.cfg.printers, self.order(duplex=True), self.backend, {}).name, "bw1")

    def test_load_balancing(self):
        o = self.order()
        self.assertEqual(choose_printer(self.cfg.printers, o, self.backend, {}).name, "bw1")
        self.assertEqual(choose_printer(self.cfg.printers, o, self.backend, {"bw1": 500}).name, "bw2")

    def test_offline_failover(self):
        self.backend.offline.add("bw1")
        self.assertEqual(choose_printer(self.cfg.printers, self.order(), self.backend, {}).name, "bw2")
        self.backend.offline.update({"bw2", "col"})
        with self.assertRaises(NoPrinterAvailable):
            choose_printer(self.cfg.printers, self.order(), self.backend, {})


class TestLifecycle(Base):
    def test_plain_order_goes_to_ready(self):
        o = self.order(copies=2)
        self.d.tick()
        o = self.store.get(o.id)
        self.assertEqual(o.status, models.PRINTING)
        self.assertEqual(len(o.cups_job_ids), 2)  # ticket + document
        self.d.tick()
        self.assertEqual(self.store.get(o.id).status, models.READY)
        self.assertEqual(self.backend.submitted[0][2], None)  # ticket printed first
        self.assertEqual(self.backend.submitted[1][2].copies, 2)

    def test_binding_goes_to_finishing_then_collected(self):
        o = self.order(binding="spiral")
        self.d.tick(); self.d.tick()
        o = self.store.get(o.id)
        self.assertEqual(o.status, models.FINISHING)
        o = self.d.action(o, "finished")
        self.assertEqual(o.status, models.READY)
        o = self.d.action(o, "collected")
        self.assertEqual(o.status, models.COLLECTED)
        self.assertEqual([s for _, s in self.events], ["printing", "finishing", "ready", "collected"])

    def test_waits_when_all_printers_offline_then_resumes(self):
        self.backend.offline.update({"bw1", "bw2", "col"})
        o = self.order()
        self.d.tick()
        o = self.store.get(o.id)
        self.assertEqual(o.status, models.QUEUED)
        self.assertIn("offline", o.error)
        self.backend.offline.clear()
        self.d.tick()
        self.assertEqual(self.store.get(o.id).status, models.PRINTING)

    def test_failed_job_and_retry(self):
        o = self.order()
        self.d.tick()
        o = self.store.get(o.id)
        self.backend.fail_job(o.cups_job_ids[-1])
        self.d.tick()
        o = self.store.get(o.id)
        self.assertEqual(o.status, models.FAILED)
        o = self.d.action(o, "retry")
        self.assertEqual(o.status, models.QUEUED)
        self.d.tick(); self.d.tick()
        self.assertEqual(self.store.get(o.id).status, models.READY)

    def test_illegal_transition(self):
        o = self.order()
        with self.assertRaises(ValueError):
            self.d.action(o, "collected")


class TestCups(unittest.TestCase):
    def test_lp_args(self):
        p = PRINTERS[0]
        args = lp_args(p, "/x.pdf", PrintOptions(copies=3, duplex=True, page_range="1-4"), "K7Q2 Asha")
        self.assertEqual(args[:3], ["lp", "-d", "Q_BW1"])
        for want in ["sides=two-sided-long-edge", "print-color-mode=monochrome", "media=A4", "page-ranges=1-4"]:
            self.assertIn(want, args)
        self.assertEqual(args[args.index("-n") + 1], "3")
        self.assertEqual(args[-2:], ["--", "/x.pdf"])

    def test_parses_lp_and_lpstat(self):
        class R:
            def __init__(self, out): self.returncode, self.stdout, self.stderr = 0, out, ""
        outputs = {
            "lp": "request id is Q_BW1-42 (1 file(s))\n",
            "not-completed": "Q_BW1-42   kiosk  1024  Thu 26 Nov\n",
            "completed": "",
        }
        def run(args, **kw):
            if args[0] == "lp": return R(outputs["lp"])
            return R(outputs[args[2]])
        b = CupsBackend(runner=run)
        p = PRINTERS[0]
        job = b.submit(p, "/x.pdf", PrintOptions(), "t")
        self.assertEqual(job, "Q_BW1-42")
        self.assertEqual(b.job_state(p, job), "pending")
        outputs["not-completed"], outputs["completed"] = "", "Q_BW1-42 kiosk 1024 done\n"
        self.assertEqual(b.job_state(p, job), "completed")
        outputs["completed"] = ""
        self.assertEqual(b.job_state(p, job), "error")


class FakeCloud:
    def __init__(self):
        self.orders = [{"id": "c-1", "customer_name": "Ravi", "customer_phone": "9",
                        "options": {"copies": 1, "binding": "staple"},
                        "files": [{"name": "lab.pdf", "url": "https://x/lab.pdf"}]}]
        self.claimed, self.statuses = [], []
    def pending(self): return [o for o in self.orders if o["id"] not in {c for c, _ in self.claimed}]
    def download(self, url): return fake_pdf(2)
    def claim(self, ext, code): self.claimed.append((ext, code))
    def push_status(self, order): self.statuses.append(order.status)


class TestCloud(Base):
    def test_pull_print_report(self):
        cloud = FakeCloud()
        sync = CloudSync(cloud, self.store, str(self.dir))
        self.d.on_status = sync.on_status
        self.assertEqual(sync.pull_once(), 1)
        self.assertEqual(sync.pull_once(), 0)  # no duplicates
        self.d.tick(); self.d.tick()
        self.assertEqual(cloud.statuses, ["printing", "finishing"])
        self.assertEqual(len(cloud.claimed[0][1]), 4)


class TestHttp(Base):
    def test_upload_and_list(self):
        self.cfg.listen = "127.0.0.1:0"
        srv = make_server(self.d)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            boundary = "XyZ"
            parts = []
            for k, v in {"name": "Meera", "phone": "1", "copies": "2", "duplex": "1", "binding": "soft"}.items():
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="rec.pdf"\r\n'
                         f'Content-Type: application/pdf\r\n\r\n'.encode() + fake_pdf(5) + b"\r\n")
            body = b"".join(parts) + f"--{boundary}--\r\n".encode()
            req = urllib.request.Request(base + "/api/orders", data=body, method="POST",
                                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            created = json.loads(urllib.request.urlopen(req).read())
            self.assertEqual(created["pages"], 5)
            self.assertEqual(created["sheets_total"], 6)  # 3 sheets duplex x 2 copies
            self.assertTrue(created["needs_finishing"])
            listed = json.loads(urllib.request.urlopen(base + "/api/orders?status=queued").read())
            self.assertEqual([o["code"] for o in listed], [created["code"]])
            printers = json.loads(urllib.request.urlopen(base + "/api/printers").read())
            self.assertEqual(len(printers), 3)
            self.assertIn(b"printf-box", urllib.request.urlopen(base + "/").read())
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
