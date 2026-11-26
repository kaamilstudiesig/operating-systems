# printf-box

A small computer that sits in the xerox shop and runs the printers itself.

Today printf gives the shop a nicer inbox, but someone still has to open
each file, pick a printer, set copies, colour and duplex, and remember
whose stack is whose. printf-box removes that work:

```
 student app / printf cloud ──HTTPS pull──►  printf-box (Raspberry Pi)
 walk-in (pen drive) ──────── dashboard ──►    │  queue  (SQLite)
                                               │  router: pick the right printer
                                               │  CUPS:   lp / lpstat
                                               ▼
                         ┌──────────┬──────────┬──────────┐
                         │ B/W laser│ B/W laser│ colour   │  (USB or network)
                         └──────────┴──────────┴──────────┘
                                   │
         every order comes out as: [ticket sheet] + [document × copies]
                                   │
       operator: binding/stapling if the ticket says so → "Done" → "Collected"
```

What it does:

- **Prints without anyone touching it.** Paid orders go straight to a printer.
- **Picks the printer.** Colour jobs go to the colour printer, double-sided jobs to a
  duplex printer, A3 to whatever can take A3. B/W jobs stay off the colour printer
  (ink costs more), and the load is spread so the job finishes soonest. If a printer
  goes offline, its jobs go to the other printers, or wait in the queue.
- **Prints a job ticket in front of every order.** The ticket shows the pickup code in big
  letters, the student's name and phone, and what is left to do: `BINDING: SPIRAL`,
  `NOTE: transparent cover`. Stacks don't get mixed up.
- **Tracks status:** `queued → printing → needs finishing → ready → collected`. Each
  change goes back to the printf cloud, so the student's app can show
  "ready, code 7YCR".
- **Counter dashboard** on any phone or PC on the shop Wi-Fi. It also takes walk-in
  orders, for students who bring a pen drive.
- **No dependencies.** It needs only the Python 3 standard library and CUPS.

Screens: the dashboard shows one column per stage. The ticket sheet is an A4 page with a thick
border, so you can spot it in a stack.

## Try it (no printer needed)

```bash
cp printers.example.json printers.json        # "backend": "dryrun"
python3 -m printfbox --config printers.json
# open http://localhost:8631, use "Walk-in order", watch it move through the columns
python3 -m unittest discover -s tests        # 17 tests
```

## Put it on a Pi with real printers

```bash
sudo ./deploy/setup-pi.sh          # installs CUPS + drivers, systemd service
lpinfo -v                          # find the printers
sudo lpadmin -p BW1 -E -v 'usb://HP/LaserJet...' -m everywhere
python3 -m printfbox detect        # list queues, put names in /etc/printfbox/printers.json
```

`backend: "cups"` drives the printers through `lp`. Copies, collation, duplex,
colour mode, paper size and page ranges all go to CUPS as standard IPP options.
I tested this end to end against a real CUPS daemon with two virtual printers.

## Layout

| file | what |
|---|---|
| `printfbox/models.py` | order + options, status lifecycle |
| `printfbox/router.py` | printer selection rules |
| `printfbox/backends.py` | CUPS backend (`lp`/`lpstat`/`cancel`) and dry-run backend |
| `printfbox/worker.py` | dispatcher loop, retries, operator actions |
| `printfbox/coversheet.py` | job-ticket PDF (hand-written, no libs) |
| `printfbox/intake.py`, `documents.py` | upload validation, page count, Office → PDF via LibreOffice |
| `printfbox/server.py`, `dashboard.html` | local REST API + counter UI |
| `printfbox/cloud.py` | pull orders from / push status to the printf cloud |
| `docs/RESEARCH.md` | existing projects/competitors and why this approach |
| `docs/CLOUD_API.md` | proposed contract between printf cloud and the box |

## Not done yet (next steps)

- Payment check: the box only prints orders the cloud marks as paid. Walk-ins are trusted.
- Exact page counts need `pypdf` (optional). Without it, the count is a heuristic.
- Binding/stapling are done by the operator. If a copier has a finisher, CUPS can staple
  (`-o finishings=4`), which is an easy add for big Ricoh/Konica/Xerox machines.
- Status pushes to the cloud happen inline. Move them to a retry queue before production.
- A local UPI QR on the dashboard for walk-ins, and a remote admin and OTA updates for a fleet of boxes.
