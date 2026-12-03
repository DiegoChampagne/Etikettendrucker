#!/usr/bin/env python3
"""
Simulierter DYMO LabelWriter 5XL (nur zum Testen ohne echten Drucker).

Lauscht auf einem TCP-Port (Standard 9100, wie ein netzwerkfaehiger
LabelWriter), beantwortet die Statusabfragen (ESC A) des DYMO-Treibers mit
"alles in Ordnung", nimmt die Rasterdaten entgegen und speichert jedes
empfangene Etikett als PNG-Bild. So laesst sich die gesamte Druckkette
(Programm -> CUPS -> DYMO-Treiber -> Netzwerk) pruefen, ohne Etiketten zu
verbrauchen.

Aufruf:
    python3 tools/fake_dymo_printer.py --port 9100 --out /tmp/etiketten

Optional mit --bay-status N einen Fehlerzustand simulieren
(z. B. 2 = keine Etiketten, 10 = keine Original-DYMO-Etiketten).
"""

import argparse
import socket
import struct
import threading
import time
from pathlib import Path

ESC = 0x1B

# Laenge der Argumente je Kommando (Bytes nach ESC + Kommandobuchstabe)
ARG_LEN = {
    ord("s"): 4,   # Job-Start mit Job-ID
    ord("Q"): 0,   # Job-Ende
    ord("n"): 2,   # Etikett-Index
    ord("E"): 0,   # Vorschub bis Abrisskante
    ord("G"): 0,   # kurzer Vorschub
    ord("c"): 0, ord("d"): 0, ord("e"): 0, ord("g"): 0,  # Druckdichte
    ord("h"): 0, ord("i"): 0,  # Druckqualitaet Text/Grafik
    ord("T"): 1,   # Geschwindigkeit
    ord("M"): 8,   # Medientyp
    ord("L"): 2,   # Etikettenlaenge
    ord("A"): 1,   # Statusabfrage (0/1=Lock/2)
    ord("C"): 1,   # Druckdichte als Duty
    ord("U"): 0,   # NFC-Daten
}


def status_bytes(bay_status):
    s = bytearray(32)
    s[10] = bay_status & 0x0F
    return bytes(s)


def save_label(out_dir, counter, lines, dots, data, log):
    try:
        from PIL import Image
    except ImportError:
        log(f"  (Pillow fehlt – Etikett {counter} nicht als Bild gespeichert)")
        return
    bpl = dots // 8
    # Bild so speichern, wie die Seite gerendert wurde: jede Rasterzeile ist
    # eine Bildzeile (Zeile 0 = Seitenanfang), das hoechstwertige Bit des
    # ersten Bytes ist der linke Bildrand, 1 = schwarz.
    img = Image.new("1", (dots, lines), 1)
    px = img.load()
    for ln in range(lines):
        row = data[ln * bpl:(ln + 1) * bpl]
        for b_idx, byte in enumerate(row):
            if not byte:
                continue
            for bit in range(8):
                if byte & (0x80 >> bit):
                    px[b_idx * 8 + bit, ln] = 0
    path = out_dir / f"etikett_{counter:03d}.png"
    img.save(path)
    log(f"  Etikett gespeichert: {path} ({lines} Zeilen x {dots} Punkte)")


def handle(conn, addr, args, counter_box, log):
    log(f"Verbindung von {addr}")
    buf = bytearray()
    conn.settimeout(30)
    label_header = None
    stalled = False
    try:
        while True:
            # Daten lesen, bis ein vollstaendiges Kommando vorliegt
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                log("  Timeout, Verbindung wird geschlossen")
                break
            if not chunk:
                break
            buf.extend(chunk)
            while True:
                if label_header is not None:
                    lines, dots = label_header
                    need = lines * (dots // 8)
                    if len(buf) < need:
                        break
                    data = bytes(buf[:need])
                    del buf[:need]
                    counter_box[0] += 1
                    save_label(args.out, counter_box[0], lines, dots, data, log)
                    label_header = None
                    if args.stall and not getattr(args, "stalled_once", False):
                        args.stalled_once = True  # nur beim ersten Auftrag haengen
                        stalled = True
                        log("  (--stall: ab jetzt keine Antworten mehr)")
                    continue
                if len(buf) < 2:
                    break
                if buf[0] != ESC:
                    log(f"  Unerwartetes Byte 0x{buf[0]:02X} – wird verworfen")
                    del buf[0]
                    continue
                cmd = buf[1]
                if cmd == ord("D"):
                    if len(buf) < 12:
                        break
                    bpp, align = buf[2], buf[3]
                    lines, dots = struct.unpack("<II", bytes(buf[4:12]))
                    log(f"  ESC D bpp={bpp} align={align} Zeilen={lines} Punkte={dots}")
                    del buf[:12]
                    label_header = (lines, dots)
                    continue
                n = ARG_LEN.get(cmd)
                if n is None:
                    log(f"  Unbekanntes Kommando ESC 0x{cmd:02X}")
                    del buf[:2]
                    continue
                if len(buf) < 2 + n:
                    break
                argb = bytes(buf[2:2 + n])
                del buf[:2 + n]
                name = chr(cmd)
                log(f"  ESC {name} {argb.hex(' ')}".rstrip())
                if cmd == ord("A") and not stalled:
                    conn.sendall(status_bytes(args.bay_status))
    finally:
        conn.close()
        log(f"Verbindung von {addr} beendet")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--out", type=Path, default=Path("fake_printer_out"))
    ap.add_argument("--bay-status", type=int, default=0)
    ap.add_argument("--stall", action="store_true",
                    help="nach dem ersten Etikett nicht mehr antworten (haengender Drucker)")
    ap.add_argument("--log", type=Path, default=None)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    lock = threading.Lock()
    logf = open(args.log, "a", encoding="utf-8") if args.log else None

    def log(msg):
        line = time.strftime("%H:%M:%S ") + msg
        with lock:
            print(line, flush=True)
            if logf:
                logf.write(line + "\n")
                logf.flush()

    counter_box = [0]
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.host, args.port))
    srv.listen(5)
    log(f"Simulierter LabelWriter 5XL lauscht auf {args.host}:{args.port}")
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle, args=(conn, addr, args, counter_box, log), daemon=True).start()


if __name__ == "__main__":
    main()
