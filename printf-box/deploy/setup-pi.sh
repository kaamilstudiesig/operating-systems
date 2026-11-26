#!/usr/bin/env bash
# One-shot setup for a fresh Raspberry Pi OS (Lite, 64-bit) box.
# Run from the printf-box folder: sudo ./deploy/setup-pi.sh
set -euo pipefail

apt-get update
apt-get install -y cups cups-bsd printer-driver-gutenprint hplip python3
# Optional: Word/PowerPoint -> PDF conversion (~300 MB). Skip on 1 GB Pis.
# apt-get install -y --no-install-recommends libreoffice-core libreoffice-writer libreoffice-impress

id printfbox >/dev/null 2>&1 || useradd --system --home /opt/printf-box --groups lpadmin printfbox
mkdir -p /opt/printf-box /etc/printfbox /var/lib/printfbox
cp -r printfbox /opt/printf-box/
[ -f /etc/printfbox/printers.json ] || sed 's#"./data"#"/var/lib/printfbox"#; s#"dryrun"#"cups"#' \
    printers.example.json > /etc/printfbox/printers.json
chown -R printfbox: /opt/printf-box /var/lib/printfbox

cp deploy/printfbox.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now cups printfbox

echo
echo "Printers CUPS can see (plug them in first):"
lpinfo -v | grep -E 'usb://|ipp://|socket://|dnssd://' || true
echo
echo "Next:"
echo "  1. Add each printer:  sudo lpadmin -p NAME -E -v <uri from above> -m everywhere"
echo "     (older USB lasers: use -m with the model's driver, see 'lpinfo -m | grep -i <model>')"
echo "  2. Put the queue names in /etc/printfbox/printers.json"
echo "  3. sudo systemctl restart printfbox   and open http://$(hostname -I | awk '{print $1}'):8631"
