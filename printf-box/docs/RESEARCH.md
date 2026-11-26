# Is there something to start from?

Short answer: **nothing open-source does the whole thing.** There are good building blocks,
and there are commercial products that prove the demand.

## Open-source projects (checked Nov 2026)

| project | what it is | licence | useful for us |
|---|---|---|---|
| [CUPS / OpenPrinting](https://openprinting.github.io/cups) | the Linux print system | Apache-2.0 | **the foundation.** Drives almost any USB/network printer and does spooling, retries and format conversion. printf-box sits on top of it. |
| [hanxi/cups-web](https://github.com/hanxi/cups-web) | Go + Vue web UI over CUPS: upload, Office→PDF, multi-user, print history | MIT | Most mature "web upload → CUPS" project and still active. Its IPP option handling (`internal/ipp`) and LibreOffice conversion are worth borrowing. It's built for home/office use and has no shop workflow. |
| [scout-kit/fine-print](https://github.com/scout-kit/fine-print) | Go + Svelte photo-printing kiosk for events, Pi-friendly | Apache-2.0 | Multi-printer queue with round-robin, admin approval step, Wi-Fi hotspot/captive portal. Closest in spirit to the box, but photo-only. |
| [nathan17x/print-thing](https://github.com/nathan17x/print-thing) | Next.js UI, driverless `-m everywhere` queues | GPL-3.0 | Good reference for driverless setup. GPL would force printf to open-source anything built from it. |
| [awaisahmad6059/Print-Shop-App](https://github.com/awaisahmad6059/Print-Shop-App) | MERN print-shop order app (QR, pricing, order states) | **no licence** (can't legally reuse) | Basically what printf already is. Doesn't drive printers. |
| [biggerfisch/simple_print_server](https://github.com/biggerfisch/simple_print_server) | Upload → `lpr` | MIT | Too small and abandoned (2016). |

**Decision:** build a thin, dependency-free dispatcher on CUPS (this folder) rather than fork
one of these. None of them has the parts that matter here: orders with owners, finishing
instructions, the ticket sheet, routing by capability and load, and cloud sync. Those parts are
small, and CUPS already does the hard part (talking to printers). If the team prefers Go,
cups-web (MIT) is the best base to port into.

## Commercial landscape

- **PaperCut / Wepa / Princh / Canon Print-in-City.** University-wide pull printing on
  institution-owned machines. Expensive, and built for IT departments, not small shops.
- **India: unattended kiosks.** [Printzy](https://www.oneindia.com/in-the-news/printzy-automates-campus-printing-hyderabad-manohar-makarla-self-service-kiosks-012-8243597.html)
  (Hyderabad, franchise model) and a [cloud kiosk at IIIT Kurnool](https://assets.thehansindia.com/andhra-pradesh/cloud-based-printing-kiosk-introduced-at-iiit-kurnool-hostel-1054128)
  (upload from phone, pay by UPI). These **replace** the shop.
- **[Printster](https://printster.in/print/universities/iit-delhi).** Online print + bind with
  delivery in days.

**Where printf-box fits:** it **augments** the existing xerox shop instead of replacing it.
The shop keeps its printers, its location and its binding/finishing skills, which kiosks can't do.
printf gets something no kiosk player has: the shop's printers wired into the app. That's
also hardware lock-in, so a shop with a box doesn't switch to a competitor's app.

## Hardware notes

- **Raspberry Pi 4/5 (4 GB)** is enough for 3–5 printers. CUPS has to rasterise PDFs for cheap
  host-based USB lasers, and a 100-page job takes seconds, not minutes. Avoid the Pi Zero/3 because
  rasterisation is too slow. Use an SSD or a good SD card and a UPS/power bank, since shops get power cuts.
- An **Intel N100 mini PC** costs a bit more, is much faster and runs LibreOffice comfortably. It's
  the better choice if shops print lots of Word/PPT files.
- **Printer compatibility is the real risk.** Network copiers (Ricoh/Konica/Kyocera/Xerox/Canon iR)
  speak IPP/PCL and just work. Cheap USB GDI lasers (e.g. HP M1005, Canon LBP2900, both very common in
  Indian shops) need specific drivers (`hplip`, `foo2zjs`, `captdriver`). Test those first.
