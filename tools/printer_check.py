#!/usr/bin/env python3
"""
Druckerpruefung fuer die Einrichtung (verbraucht kein Etikett).

Prueft, ob ein LabelWriter im Netzwerk erreichbar ist und fragt seinen
Status ab (Etiketten eingelegt? Original-DYMO-Etiketten erkannt?).

Im Container aufrufen, z. B. in der TrueNAS-Shell:
    docker exec etikettendrucker python3 /app/tools/printer_check.py 192.168.5.223

Ohne Angabe einer Adresse werden alle Drucker aus /data/config.json geprueft.
"""
import json
import os
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from printing import query_printer_status  # noqa: E402

OTHER_PORTS = [80, 443, 515, 631]


def check(host, port=9100):
    print(f"\n=== Drucker {host} ===")
    st = query_printer_status(host, port)
    if st.get("reachable"):
        print(f"  Port {port} (Druckdaten): offen")
        if "status_hex" in st:
            print(f"  Statusantwort: {st['status_hex']}")
        print(f"  Etikettenfach: {st.get('bay_text')}")
        print("  => OK" if st.get("ok") else "  => Drucker meldet ein Problem (siehe oben)")
    else:
        print(f"  Port {port} (Druckdaten): NICHT erreichbar ({st.get('error')})")
        for p in OTHER_PORTS:
            try:
                with socket.create_connection((host, p), timeout=2):
                    print(f"  Port {p}: offen")
            except OSError:
                print(f"  Port {p}: zu")
        print("  => Netzwerk/IP pruefen; ist der Drucker eingeschaltet und per LAN verbunden?")


def main():
    if len(sys.argv) > 1:
        host = sys.argv[1]
        port = int(sys.argv[2]) if len(sys.argv) > 2 else 9100
        check(host, port)
        return
    cfg_path = Path(os.environ.get("ETIKETTEN_DATA_DIR", "/data")) / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    for st in cfg.get("stations", []):
        pr = st.get("printer") or {}
        if pr.get("host"):
            print(f"\nRaum: {st.get('name')} (Port {st.get('port')})")
            check(pr["host"], int(pr.get("port", 9100)))
        else:
            print(f"\nRaum: {st.get('name')}: kein Drucker eingetragen")


if __name__ == "__main__":
    main()
