# Handoff: continuing printf-box locally

Context for a new Claude Code session (paste "read printf-box/HANDOFF.md" to start).

## Goal
Automate printing in college xerox shops that use printf (printf.college). It's a cheap box
(Raspberry Pi 4/5 or N100 mini PC) next to the shop's printers. The box pulls paid orders,
picks a printer, prints a ticket sheet (pickup code, name, binding/notes) before each order,
and tracks status until pickup. The plan is to pitch it to the printf team and build it with them.

## State (as of this handoff)
- Prototype lives in `printf-box/` (Python stdlib + CUPS only). See README.md.
- 17 unit tests pass: `cd printf-box && python3 -m unittest discover -s tests`
- Tested end to end against a real CUPS daemon with two virtual cups-pdf printers. B/W and colour
  orders went to the right printer, tickets printed first, and statuses moved through to ready/finishing.
- NOT tested on physical printers yet.
- Research on existing projects and competitors: docs/RESEARCH.md. Proposed cloud contract: docs/CLOUD_API.md.
- printf.college could not be fetched from the cloud sandbox (DNS failure), so the real printf
  API and flow are still unknown.

## Next steps
1. Test on real printers, starting with the common USB lasers (HP M1005 → hplip/foo2zjs,
   Canon LBP2900 → captdriver) and one network copier. On Linux/Pi: `sudo ./deploy/setup-pi.sh`.
2. Agree the cloud API with the printf team and replace the proposed endpoints in printfbox/cloud.py.
3. Move status pushes to a retry queue (they currently run inline in the dispatcher).
4. Exact page counts (`pypdf`), UPI QR for walk-ins, copier stapling via `-o finishings=4`,
   and fleet management/OTA updates.

## Git
Branch: claude/printf-printing-automation-75d4vx (repo kaamilstudiesig/operating-systems).
The push from the cloud session failed (Claude GitHub App lacked access), so push it from your laptop.
