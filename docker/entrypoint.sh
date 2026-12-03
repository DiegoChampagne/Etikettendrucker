#!/bin/sh
# Startskript im Container: CUPS starten, dann das Programm.
# Die Druckerwarteschlangen legt das Programm beim Start selbst anhand von
# /data/config.json an (IP-Adressen der Drucker pro Raum).
set -e

mkdir -p /data /run/cups
# Reste eines frueheren Laufs entfernen (z. B. nach Stromausfall)
rm -f /run/cups/cupsd.pid /run/cups/cups.sock

/usr/sbin/cupsd

# kurz warten, bis CUPS antwortet
i=0
while [ $i -lt 40 ]; do
    if lpstat -r >/dev/null 2>&1; then break; fi
    i=$((i + 1))
    sleep 0.25
done

exec /opt/venv/bin/python /app/app.py
