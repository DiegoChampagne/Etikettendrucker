"""
Serverseitiger Etikettendruck (fuer den Betrieb im Container / auf dem NAS)
------------------------------------------------------------------------

Ablauf eines Druckauftrags:

  Tablet/Browser --(Eingaben als JSON)--> app.py  /api/print
      -> PrintService (ein eigener Arbeits-Thread, Auftraege nacheinander)
      -> Chromium (headless) rendert dieselbe Etikett-Darstellung wie die
         Vorschau (templates/render.html + static/label.js) als PDF in der
         exakten Etikettengroesse
      -> CUPS (lp) mit dem offiziellen DYMO-Treiber (raster2dymolw_v2 +
         lw5xl.ppd)
      -> per Netzwerk (socket://IP:9100) an den LabelWriter 5XL

Auf den Tablets erscheint dadurch kein Druckdialog.

Vor jedem Auftrag wird der Drucker kurz abgefragt (erreichbar? Etiketten
eingelegt?). Ist etwas nicht in Ordnung, wird gar nicht erst gedruckt und
die Eingaben bleiben erhalten. Auftraege, die nicht innerhalb von
print_wait_seconds fertig werden, werden abgebrochen – es soll nie ein
altes Etikett spaeter unerwartet aus dem Drucker kommen.

Wichtig (im Test gefunden): Der DYMO-Treiber darf NICHT mit der
Halftoning-Option "Default" betrieben werden – dabei sendet er keine
Bilddaten und der Drucker wartet endlos. Wir verwenden daher immer die
Treiber-Voreinstellung "ErrorDiffusion".
"""

import logging
import os
import queue
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path

log = logging.getLogger("etikettendrucker.print")

PT_PER_MM = 72.0 / 25.4

DEFAULT_PPD_CANDIDATES = [
    "/usr/share/cups/model/dymo/lw5xl.ppd",
    "/usr/share/ppd/dymo/lw5xl.ppd",
]

# Uebersetzung der CUPS-/DYMO-Zustandsmeldungen in verstaendliche Texte
REASON_TEXTS = {
    "com.dymo.out-of-paper-error": "Keine Etiketten eingelegt, Rolle leer oder Abdeckung offen.",
    "com.dymo.counterfeit-error": "Die eingelegten Etiketten werden nicht erkannt (nur Original-DYMO-Etiketten mit Chip funktionieren).",
    "com.dymo.paper-size-error": "Die eingelegte Etikettengröße passt nicht zum Auftrag.",
    "com.dymo.paper-size-undefine-error": "Die eingelegte Etikettengröße passt nicht zum Auftrag.",
    "com.dymo.head-overheat-error": "Der Druckkopf ist überhitzt – kurz warten.",
    "com.dymo.slot-status-error": "Etikettenstau oder Rolle nicht richtig eingelegt.",
    "com.dymo.busy-error": "Der Drucker ist beschäftigt oder antwortet nicht.",
    "com.dymo.general-error": "Allgemeiner Druckerfehler.",
    "media-empty": "Keine Etiketten eingelegt oder Rolle leer.",
    "media-empty-error": "Keine Etiketten eingelegt oder Rolle leer.",
    "media-jam": "Etikettenstau.",
    "cover-open": "Die Abdeckung des Druckers ist offen.",
    "offline-report": "Der Drucker ist nicht erreichbar (aus? Netzwerkkabel?).",
    "connecting-to-device": "Verbindung zum Drucker wird hergestellt …",
    "paused": "Die Druckwarteschlange ist angehalten.",
}

NOT_PRINTED = "Das Etikett wurde NICHT gedruckt. Die Eingaben bleiben erhalten. Grund: "

# Statusbyte 10 (Etikettenfach) der LW5xx-Statusantwort
BAY_STATUS_TEXTS = {
    1: "Abdeckung/Fach offen",
    2: "Keine Etiketten eingelegt",
    3: "Etiketten nicht richtig eingelegt",
    5: "Etikettenrolle leer",
    9: "Etikettenstau",
    10: "Keine Original-DYMO-Etiketten erkannt",
}


# ----------------------------------------------------------------------
# PPD: Papiergroessen und bedruckbarer Bereich
# ----------------------------------------------------------------------

def find_ppd(explicit=None):
    candidates = [explicit] if explicit else []
    candidates += [os.environ.get("ETIKETTEN_PPD")] + DEFAULT_PPD_CANDIDATES
    for c in candidates:
        if c and Path(c).exists():
            return str(c)
    return None


def parse_ppd_media(ppd_path):
    """Liefert {media_name: {"paper": (w_pt, h_pt), "imageable": (llx, lly, urx, ury), "text": ...}}."""
    media = {}
    if not ppd_path:
        return media
    rx_dim = re.compile(r'^\*PaperDimension\s+([^/:\s]+)(?:/([^:]*))?:\s*"([\d.]+)\s+([\d.]+)"')
    rx_img = re.compile(r'^\*ImageableArea\s+([^/:\s]+)(?:/([^:]*))?:\s*"([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)"')
    with open(ppd_path, "r", encoding="latin-1") as f:
        for line in f:
            m = rx_dim.match(line)
            if m:
                e = media.setdefault(m.group(1), {})
                e["paper"] = (float(m.group(3)), float(m.group(4)))
                e["text"] = (m.group(2) or m.group(1)).strip()
                continue
            m = rx_img.match(line)
            if m:
                e = media.setdefault(m.group(1), {})
                e["imageable"] = tuple(float(m.group(i)) for i in range(3, 7))
    return {k: v for k, v in media.items() if "paper" in v and "imageable" in v}


def compute_placement(profile, media_entry):
    """Berechnet, wie das Etikett-Layout (width_mm x height_mm aus dem
    Profil) auf das physische Etikett gelegt wird: innerhalb des vom
    Treiber bedruckbaren Bereichs, bei Bedarf um 90 Grad gedreht (z. B.
    Querformat-Layout auf einer Rolle, die hochkant durch den Drucker
    laeuft) und ggf. minimal verkleinert, damit nichts abgeschnitten wird."""
    pw, ph = media_entry["paper"]
    llx, lly, urx, ury = media_entry["imageable"]
    paper_w, paper_h = pw / PT_PER_MM, ph / PT_PER_MM
    img_left = llx / PT_PER_MM
    img_top = (ph - ury) / PT_PER_MM
    img_w = (urx - llx) / PT_PER_MM
    img_h = (ury - lly) / PT_PER_MM

    dw = float(profile["width_mm"])
    dh = float(profile["height_mm"])

    rotation = 0
    if (dw > dh) != (img_w > img_h):
        rotation = int(profile.get("print_rotation", 90)) % 360
        if rotation not in (90, 270):
            rotation = 90
    eff_w, eff_h = (dh, dw) if rotation else (dw, dh)

    if profile.get("center_on_label", True):
        # Mittig auf dem physischen Etikett: Der Drucker kann an den Raendern
        # unterschiedlich viel nicht bedrucken (beim 5XL am Etikettenanfang
        # 5,6 mm, am Ende nur 1,4 mm). Damit der sichtbare Rand ringsum gleich
        # ist, wird an jeder Seite der jeweils groessere Wert freigelassen.
        mx = max(img_left, paper_w - img_left - img_w)
        my = max(img_top, paper_h - img_top - img_h)
        avail_w, avail_h = paper_w - 2 * mx, paper_h - 2 * my
        scale = min(1.0, avail_w / eff_w, avail_h / eff_h)
        out_w, out_h = eff_w * scale, eff_h * scale
        left, top = (paper_w - out_w) / 2, (paper_h - out_h) / 2
    else:
        scale = min(1.0, img_w / eff_w, img_h / eff_h)
        out_w, out_h = eff_w * scale, eff_h * scale
        left, top = img_left + (img_w - out_w) / 2, img_top + (img_h - out_h) / 2
    return {
        "paper_w_mm": round(paper_w, 3),
        "paper_h_mm": round(paper_h, 3),
        "left_mm": round(left, 3),
        "top_mm": round(top, 3),
        "rotation": rotation,
        "scale": round(scale, 4),
        "design_w_mm": dw,
        "design_h_mm": dh,
    }


# ----------------------------------------------------------------------
# Direkte Statusabfrage beim Drucker (fuer "Druckerstatus pruefen")
# ----------------------------------------------------------------------

def query_printer_status(host, port=9100, timeout=4.0):
    """Fragt den LabelWriter direkt per Netzwerk nach seinem Status
    (Kommando ESC A 0, Antwort 32 Bytes). Verbraucht kein Etikett."""
    result = {"reachable": False, "host": host, "port": port}
    try:
        with socket.create_connection((host, port), timeout=timeout) as s:
            result["reachable"] = True
            s.settimeout(timeout)
            s.sendall(b"\x1bA\x00")
            data = b""
            deadline = time.time() + timeout
            while len(data) < 32 and time.time() < deadline:
                chunk = s.recv(32 - len(data))
                if not chunk:
                    break
                data += chunk
            if len(data) == 32:
                bay = data[10] & 0x0F
                result["status_hex"] = data.hex(" ")
                result["bay_code"] = bay
                result["bay_text"] = BAY_STATUS_TEXTS.get(bay, "Etiketten bereit")
                result["ok"] = bay not in BAY_STATUS_TEXTS
            else:
                result["ok"] = None
                result["bay_text"] = "Drucker erreichbar, aber keine Statusantwort erhalten."
    except OSError as e:
        result["error"] = str(e)
        result["ok"] = False
    return result


# ----------------------------------------------------------------------
# CUPS-Hilfen
# ----------------------------------------------------------------------

def _run(cmd, timeout=30):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def cups_running():
    try:
        r = _run(["lpstat", "-r"], timeout=10)
        return "is running" in r.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def ensure_cupsd():
    if cups_running():
        return True
    cupsd = shutil.which("cupsd") or "/usr/sbin/cupsd"
    if not Path(cupsd).exists():
        log.error("CUPS (cupsd) ist nicht installiert – serverseitiger Druck nicht moeglich.")
        return False
    log.info("Starte CUPS ...")
    subprocess.Popen([cupsd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        time.sleep(0.25)
        if cups_running():
            return True
    log.error("CUPS konnte nicht gestartet werden.")
    return False


def queue_name_for(station):
    return "etikett_" + re.sub(r"[^A-Za-z0-9_]", "_", station["id"])


def ensure_queue(station, ppd_path):
    """Legt die CUPS-Warteschlange fuer den Drucker dieses Raums an bzw.
    aktualisiert sie (IP/Port aus config.json)."""
    printer = station.get("printer") or {}
    host = (printer.get("host") or "").strip()
    if not host:
        return False, "Für diesen Raum ist noch kein Drucker (IP-Adresse) eingetragen."
    if not ppd_path:
        return False, "DYMO-Treiber (lw5xl.ppd) nicht gefunden."
    uri = f"socket://{host}:{int(printer.get('port', 9100))}"
    name = queue_name_for(station)
    cmd = [
        "lpadmin", "-p", name, "-E", "-v", uri, "-P", ppd_path,
        "-D", f"Etikettendrucker {station.get('name', station['id'])}",
        "-o", "printer-error-policy=abort-job",
        "-o", "printer-is-shared=false",
    ]
    r = _run(cmd)
    if r.returncode != 0:
        return False, f"CUPS-Warteschlange konnte nicht angelegt werden: {r.stderr.strip()}"
    _run(["cupsenable", name])
    _run(["cupsaccept", name])
    log.info("CUPS-Warteschlange %s -> %s eingerichtet", name, uri)
    return True, uri


def clear_stale_driver_lock(station):
    """Der DYMO-Treiber schuetzt jeden Drucker mit einer Sperre
    (/dev/shm/sem.<Warteschlange>). Wird ein Auftrag mitten im Druck
    abgebrochen, kann diese Sperre stehen bleiben – danach scheitern alle
    weiteren Auftraege ("Unable to get synchronization lock"). Laeuft gerade
    kein Auftrag fuer diesen Drucker, ist eine vorhandene Sperre verwaist
    und wird entfernt."""
    name = queue_name_for(station)
    lock = Path("/dev/shm") / f"sem.{name}"
    if not lock.exists():
        return
    try:
        conn = _cups_conn()
        jobs = conn.getJobs(which_jobs="not-completed", requested_attributes=["job-id", "job-printer-uri", "job-state"])
        busy = any(
            str(a.get("job-printer-uri", "")).endswith("/" + name) and a.get("job-state") == 5
            for a in jobs.values()
        )
        if not busy:
            lock.unlink()
            log.debug("DYMO-Treibersperre %s zurueckgesetzt", lock)
    except Exception as e:  # noqa: BLE001
        log.warning("Konnte Treibersperre %s nicht pruefen: %s", lock, e)


def _cups_conn():
    import cups  # pycups
    return cups.Connection()


_NOISE = re.compile(r"(exited with no errors|^cfFilter|^PID |^Ready to print|^Spooling|^Sending data|^Connected to printer|system bus|^Waiting for printer)", re.I)

# Typische (englische) Meldungen des CUPS-Netzwerk-Backends
MESSAGE_TEXTS = [
    (re.compile(r"may not exist or is unavailable|unable to locate|connection refused|no route to host|"
                r"network is unreachable|host is down|not responding|unable to connect", re.I),
     "Der Drucker ist nicht erreichbar (ausgeschaltet, Netzwerkkabel getrennt oder falsche IP-Adresse?). "
     "Der Auftrag wird automatisch gedruckt, sobald er wieder erreichbar ist."),
]


def describe_reasons(reasons, message=""):
    """Macht aus CUPS-/DYMO-Zustaenden einen verstaendlichen Satz. Reine
    Fortschritts-/Debugmeldungen von CUPS werden nicht angezeigt."""
    texts = []
    unknown = False
    for r in reasons or []:
        if r in ("none", "cups-waiting-for-job-completed"):
            continue
        base = re.sub(r"-(report|warning|error)$", "", r)
        for key in (r, base):
            if key in REASON_TEXTS:
                if REASON_TEXTS[key] not in texts:
                    texts.append(REASON_TEXTS[key])
                break
        else:
            unknown = True
    for rx, text in MESSAGE_TEXTS:
        if message and rx.search(message):
            texts = [text]  # Erreichbarkeit ist dann die eigentliche Ursache
            break
    else:
        if not texts and unknown and message and not _NOISE.search(message):
            texts.append(message)
    return " ".join(texts)


def queue_status(station):
    name = queue_name_for(station)
    info = {"queue": name}
    try:
        conn = _cups_conn()
        attrs = conn.getPrinterAttributes(name)
        state = attrs.get("printer-state")
        info["state"] = {3: "bereit", 4: "druckt", 5: "angehalten"}.get(state, str(state))
        reasons = [r for r in attrs.get("printer-state-reasons", []) if r != "none"]
        info["reasons"] = reasons
        info["message"] = attrs.get("printer-state-message", "")
        info["reason_text"] = describe_reasons(reasons, info["message"])
        jobs = conn.getJobs(which_jobs="not-completed", requested_attributes=["job-id", "job-printer-uri"])
        info["pending_jobs"] = sum(
            1 for a in jobs.values() if str(a.get("job-printer-uri", "")).endswith("/" + name)
        )
    except Exception as e:  # noqa: BLE001 – Diagnosezwecke
        info["error"] = str(e)
    return info


# ----------------------------------------------------------------------
# Druckdienst
# ----------------------------------------------------------------------

class PrintJob:
    def __init__(self, station, profile, label_data, config_payload, title):
        self.station = station
        self.profile = profile
        self.label_data = label_data
        self.config_payload = config_payload
        self.title = title
        self.done = threading.Event()
        self.result = None


class PrintService:
    """Nimmt Druckauftraege entgegen und arbeitet sie nacheinander in einem
    eigenen Thread ab (Chromium/Playwright wird nur in diesem Thread
    benutzt)."""

    def __init__(self, render_url, print_options=None, wait_seconds=20, ppd_path=None):
        self.render_url = render_url
        self.print_options = dict(print_options or {})
        self.wait_seconds = wait_seconds
        self.ppd_path = find_ppd(ppd_path)
        self.media = parse_ppd_media(self.ppd_path)
        self._q = queue.Queue()
        self._pw = None
        self._browser = None
        self._ready_queues = set()
        self._thread = threading.Thread(target=self._worker, name="print-worker", daemon=True)
        self._thread.start()

    # --- oeffentliche Methoden ------------------------------------------

    def setup_queues(self, stations):
        if not ensure_cupsd():
            return
        for st in stations:
            if st.get("print_mode") == "server":
                ok, msg = ensure_queue(st, self.ppd_path)
                if ok:
                    self._ready_queues.add(queue_name_for(st))
                else:
                    log.warning("Raum %s: %s", st.get("id"), msg)

    def media_ok(self, media_name):
        return media_name in self.media

    def placement_for(self, profile):
        entry = self.media.get(profile.get("media", ""))
        if not entry:
            return None
        return compute_placement(profile, entry)

    def submit(self, station, profile, label_data, config_payload, title="Etikett", timeout=90):
        job = PrintJob(station, profile, label_data, config_payload, title)
        self._q.put(job)
        if not job.done.wait(timeout):
            return {"ok": False, "message": "Zeitüberschreitung beim Erstellen des Druckauftrags."}
        return job.result

    # --- intern -----------------------------------------------------------

    def _get_browser(self):
        if self._browser is not None and self._browser.is_connected():
            return self._browser
        from playwright.sync_api import sync_playwright
        if self._pw is None:
            self._pw = sync_playwright().start()
        exe = os.environ.get("ETIKETTEN_CHROMIUM") or None
        self._browser = self._pw.chromium.launch(
            executable_path=exe,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--font-render-hinting=none"],
        )
        return self._browser

    def _render_pdf(self, job, placement, out_path):
        browser = self._get_browser()
        page = browser.new_page()
        try:
            page.goto(self.render_url, wait_until="load", timeout=30000)
            page.evaluate(
                "args => window.renderForPrint(args)",
                {"data": job.label_data, "config": job.config_payload, "placement": placement},
            )
            page.wait_for_function("window.__renderDone === true", timeout=15000)
            page.pdf(
                path=str(out_path),
                width=f"{placement['paper_w_mm']}mm",
                height=f"{placement['paper_h_mm']}mm",
                print_background=True,
                margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                prefer_css_page_size=True,
            )
        finally:
            page.close()

    def _worker(self):
        while True:
            job = self._q.get()
            try:
                job.result = self._process(job)
            except Exception as e:  # noqa: BLE001
                log.exception("Druckauftrag fehlgeschlagen")
                job.result = {"ok": False, "message": f"Interner Fehler beim Drucken: {e}"}
                # Browser bei Fehlern neu starten
                try:
                    if self._browser:
                        self._browser.close()
                except Exception:  # noqa: BLE001
                    pass
                self._browser = None
            finally:
                job.done.set()

    def _process(self, job):
        station, profile = job.station, job.profile
        media_name = profile.get("media", "")
        placement = self.placement_for(profile)
        if placement is None:
            return {"ok": False, "message": f"Etikettenformat '{media_name}' ist im DYMO-Treiber nicht bekannt (config.json prüfen)."}

        qname = queue_name_for(station)
        if qname not in self._ready_queues:
            if not ensure_cupsd():
                return {"ok": False, "message": "Druckdienst (CUPS) läuft nicht."}
            ok, msg = ensure_queue(station, self.ppd_path)
            if not ok:
                return {"ok": False, "message": msg}
            self._ready_queues.add(qname)

        problem = self._preflight(station)
        if problem:
            return {"ok": False, "message": NOT_PRINTED + problem}
        clear_stale_driver_lock(station)

        with tempfile.TemporaryDirectory(prefix="etikett_") as tmp:
            pdf = Path(tmp) / "etikett.pdf"
            t0 = time.time()
            self._render_pdf(job, placement, pdf)
            log.info("Etikett gerendert in %.1fs (%s, Drehung %s, Skalierung %s)",
                     time.time() - t0, media_name, placement["rotation"], placement["scale"])

            options = {
                "media": media_name,
                "PageSize": media_name,
                "print-scaling": "none",
                "DymoHalftoning": "ErrorDiffusion",
                "DymoPrintQuality": "Graphics",
                "DymoPrintDensity": "Normal",
            }
            options.update({k: str(v) for k, v in self.print_options.items()})
            if options.get("DymoHalftoning") == "Default":
                options["DymoHalftoning"] = "ErrorDiffusion"  # siehe Hinweis oben

            conn = _cups_conn()
            job_id = conn.printFile(qname, str(pdf), job.title[:60] or "Etikett", options)
            # Die Datei wird von CUPS beim Annehmen kopiert; danach darf das
            # temporaere Verzeichnis geloescht werden.

        return self._wait_for_job(conn, job_id, station)

    def _preflight(self, station):
        """Kurze Statusabfrage beim Drucker, bevor ein Auftrag entsteht.
        Liefert eine Fehlerbeschreibung oder None (= drucken)."""
        printer = station.get("printer") or {}
        host = (printer.get("host") or "").strip()
        if not host:
            return "Für diesen Raum ist noch kein Drucker eingetragen."
        _run(["cupsenable", queue_name_for(station)])  # falls die Warteschlange angehalten wurde
        if printer.get("preflight", True) is False:
            return None  # Vorabpruefung in config.json abgeschaltet
        st = query_printer_status(host, int(printer.get("port", 9100)), timeout=3.0)
        if not st.get("reachable"):
            return ("Der Drucker ist nicht erreichbar (ausgeschaltet, Netzwerkkabel getrennt "
                    "oder falsche IP-Adresse?).")
        if st.get("ok") is False:
            return st.get("bay_text", "Der Drucker meldet einen Fehler.") + "."
        return None

    def _wait_for_job(self, conn, job_id, station):
        deadline = time.time() + self.wait_seconds
        while time.time() < deadline:
            try:
                attrs = conn.getJobAttributes(job_id)
            except Exception:  # noqa: BLE001
                break
            state = attrs.get("job-state")
            if state == 9:  # completed
                return {"ok": True, "printed": True, "job_id": job_id, "message": "Etikett wurde gedruckt."}
            if state in (6, 7, 8):  # angehalten / abgebrochen / fehlgeschlagen
                break
            time.sleep(0.5)

        # Nicht (rechtzeitig) gedruckt: Auftrag abbrechen, damit er nicht
        # spaeter unerwartet doch noch aus dem Drucker kommt.
        qs = queue_status(station)
        try:
            conn.cancelJob(job_id, purge_job=False)
            # warten, bis CUPS den Auftrag (und den DYMO-Treiber) wirklich beendet hat
            end = time.time() + 15
            while time.time() < end and conn.getJobAttributes(job_id).get("job-state") not in (7, 8, 9):
                time.sleep(0.5)
        except Exception:  # noqa: BLE001
            pass
        clear_stale_driver_lock(station)
        hint = qs.get("reason_text") or "Der Drucker hat den Auftrag nicht rechtzeitig abgeschlossen."
        return {"ok": False, "printed": False, "job_id": job_id, "message": NOT_PRINTED + hint}
