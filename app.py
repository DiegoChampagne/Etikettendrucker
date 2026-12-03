#!/usr/bin/env python3
"""
Etikettendrucker fuer die PTA-Schule
-------------------------------------
Webanwendung (Flask), die ueber den Browser bedient wird – am PC oder auf
Tablets.

Zwei Betriebsarten pro "Raum" (station, siehe config.json):

* print_mode "server"  (Container/NAS, Tablets): Das Programm druckt selbst
  ueber CUPS und den DYMO-Treiber direkt an den Netzwerkdrucker. Auf dem
  Tablet erscheint kein Druckdialog (siehe printing.py).
* print_mode "browser" (einzelner PC): Gedruckt wird ueber den normalen
  Druckdialog des Browsers; der Drucker muss am PC eingerichtet sein.

Mehrere Raeume laufen in EINEM Programm auf unterschiedlichen Ports
(z. B. 8081 = Raum A, 8082 = Raum B). Vorlagen gelten fuer alle Raeume
gemeinsam; aktive Vorlage und Etikettengroesse werden pro Raum eingestellt.

Start (PC):        python app.py
Start (Container): siehe docker/ und INSTALL-TRUENAS.md
"""

import json
import logging
import os
import secrets
import shutil
import threading
import time
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request, session, send_from_directory

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("ETIKETTEN_DATA_DIR", BASE_DIR / "data"))
TEMPLATES_PATH = DATA_DIR / "templates.json"
STATE_PATH = DATA_DIR / "state.json"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("etikettendrucker")

app = Flask(__name__, static_folder="static", template_folder="templates")
# Zufaelliger Secret Key pro Start: Lehrpersonen-Anmeldungen enden mit
# jedem Neustart, gespeicherte Vorlagen bleiben natuerlich erhalten.
app.secret_key = secrets.token_hex(32)
app.config.update(SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_HTTPONLY=True)

_lock = threading.Lock()
PRINT_SERVICE = None


def _detect_version():
    """Programmstand fuer die Anzeige: Git-Commit und Datum (bei Installation
    aus GitHub), sonst 'unbekannt'."""
    import subprocess
    try:
        out = subprocess.run(
            ["git", "-C", str(BASE_DIR), "log", "-1", "--format=%h %cd", "--date=format:%d.%m.%Y"],
            capture_output=True, text=True, timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unbekannt"


VERSION = _detect_version()  # wird in main() angelegt, falls ein Raum serverseitig druckt

MAX_FIELD_LEN = 2000
MAX_ROWS = 30
MAX_ROW_NAME = 200
MAX_ROW_MENGE = 60
FIELD_KEYS = ("patientName", "abgabehinweise", "ueberschrift", "freitextUnten")


# ----------------------------------------------------------------------
# Konfiguration & Datenhaltung
# ----------------------------------------------------------------------

def load_json(path, default):
    if not path.exists():
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp_path.replace(path)


def config_path():
    """config.json im Datenordner hat Vorrang (Container: /data/config.json).
    Fehlt sie und ist ETIKETTEN_CONFIG_SEED gesetzt, wird sie beim ersten
    Start aus dieser Vorlage angelegt. Sonst gilt config.json im
    Programmordner (Betrieb am einzelnen PC)."""
    p = DATA_DIR / "config.json"
    if p.exists():
        return p
    seed = os.environ.get("ETIKETTEN_CONFIG_SEED")
    if seed and Path(seed).exists():
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(seed, p)
        log.info("Neue Konfiguration aus %s angelegt: %s", seed, p)
        return p
    return BASE_DIR / "config.json"


def get_config():
    cfg = load_json(config_path(), {})
    env_pw = os.environ.get("ETIKETTEN_TEACHER_PASSWORD")
    if env_pw:
        cfg["teacher_password"] = env_pw
    return cfg


def get_stations(cfg):
    stations = cfg.get("stations")
    if stations:
        return stations
    # Alte config.json ohne "stations": ein einzelner PC mit Browserdruck
    return [{
        "id": "lokal",
        "name": cfg.get("station_name", "Etikettendrucker"),
        "port": cfg.get("port", 5000),
        "print_mode": "browser",
    }]


def current_station(cfg=None):
    cfg = cfg or get_config()
    stations = get_stations(cfg)
    port = str(request.environ.get("SERVER_PORT", ""))
    for st in stations:
        if str(st.get("port")) == port:
            return st
    return stations[0]


def get_templates():
    return load_json(TEMPLATES_PATH, [])


def save_templates(templates):
    with _lock:
        save_json(TEMPLATES_PATH, templates)


def _default_station_state():
    return {"active_template_id": None, "active_label_profile_id": None}


def get_state():
    raw = load_json(STATE_PATH, {})
    if "stations" not in raw:
        # Altes Format (nur ein PC) uebernehmen
        legacy = {k: raw.get(k) for k in ("active_template_id", "active_label_profile_id")}
        raw = {"stations": {}, "legacy": legacy}
    return raw


def station_state(station, state=None):
    state = state or get_state()
    st = state["stations"].get(station["id"])
    if st is None:
        st = dict(state.get("legacy") or _default_station_state())
    for k, v in _default_station_state().items():
        st.setdefault(k, v)
    return st


def update_station_state(station, **changes):
    with _lock:
        state = get_state()
        st = station_state(station, state)
        st.update(changes)
        state["stations"][station["id"]] = st
        save_json(STATE_PATH, state)


def empty_fields():
    return {k: {"value": "", "locked": False} for k in FIELD_KEYS}


# Etiketten-Profile (Groessen) ---------------------------------------------

FALLBACK_LABEL_PROFILE = {
    "id": "fallback",
    "name": "Standard",
    "width_mm": 101.6,
    "height_mm": 152.4,
    "media": "w296h452",
    "bestandteile_rows_default": 5,
    "bestandteile_rows_recommended_max": 20,
    "layout": {
        "padding_mm": 5, "column_gap_mm": 4, "field_gap_mm": 2.5,
        "font_pt": 12, "address_font_pt": 8, "logo_mm": 14,
        "menge_col_mm": 20, "row_gap_mm": 0.8, "add_row_font_pt": 8,
        "scale": 2.0,
    },
}


def get_label_profiles(cfg):
    profiles = cfg.get("label_profiles")
    if profiles:
        return profiles
    legacy = cfg.get("label")
    if legacy:
        p = dict(FALLBACK_LABEL_PROFILE)
        p["width_mm"] = legacy.get("width_mm", p["width_mm"])
        p["height_mm"] = legacy.get("height_mm", p["height_mm"])
        return [p]
    return [FALLBACK_LABEL_PROFILE]


def resolve_active_label_profile(cfg, station):
    profiles = get_label_profiles(cfg)
    active_id = station_state(station).get("active_label_profile_id") or station.get("default_label_profile")
    for p in profiles:
        if p.get("id") == active_id:
            return p
    return profiles[0]


def find_template(template_id):
    if not template_id:
        return None
    for t in get_templates():
        if t.get("id") == template_id:
            return t
    return None


# Lehrpersonen-Anmeldung ----------------------------------------------------

def _idle_timeout_seconds(cfg):
    minutes = cfg.get("teacher_idle_timeout_minutes", 15)
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        minutes = 15
    return minutes * 60 if minutes > 0 else None


def is_teacher(refresh=True):
    if not session.get("teacher"):
        return False
    timeout = _idle_timeout_seconds(get_config())
    last = session.get("teacher_seen", 0)
    if timeout and time.time() - last > timeout:
        session.pop("teacher", None)
        session.pop("teacher_seen", None)
        return False
    if refresh:
        session["teacher_seen"] = time.time()
    return True


def require_teacher():
    if not is_teacher():
        return jsonify({"error": "Nicht (mehr) angemeldet"}), 403
    return None


# ----------------------------------------------------------------------
# Seiten
# ----------------------------------------------------------------------

@app.route("/")
def index():
    resp = send_from_directory(BASE_DIR / "templates", "index.html")
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.route("/render")
def render_page():
    """Interne Seite, die der Druckdienst (headless Chromium) zum Erzeugen
    des Druck-PDFs benutzt."""
    return send_from_directory(BASE_DIR / "templates", "render.html")


@app.after_request
def no_cache_api(resp):
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ----------------------------------------------------------------------
# Oeffentliche API (kein Login noetig)
# ----------------------------------------------------------------------

@app.route("/api/health")
def api_health():
    return jsonify({"ok": True, "version": VERSION})


def label_config_payload(cfg, profile):
    """Was die Etikett-Darstellung (static/label.js) braucht."""
    return {
        "label": {"width_mm": profile["width_mm"], "height_mm": profile["height_mm"]},
        "layout": profile.get("layout", {}),
        "school_address_lines": cfg.get("school_address_lines", []),
        "bestandteile_rows_recommended_max": profile.get("bestandteile_rows_recommended_max", 6),
    }


@app.route("/api/config")
def api_config():
    cfg = get_config()
    station = current_station(cfg)
    profiles = get_label_profiles(cfg)
    active = resolve_active_label_profile(cfg, station)
    payload = label_config_payload(cfg, active)
    payload.update({
        "station": {
            "id": station["id"],
            "name": station.get("name", station["id"]),
            "print_mode": station.get("print_mode", "browser"),
        },
        "bestandteile_rows_default": active.get("bestandteile_rows_default", 4),
        "label_profiles": [{"id": p["id"], "name": p["name"]} for p in profiles],
        "active_label_profile_id": active.get("id"),
        "teacher_idle_timeout_minutes": cfg.get("teacher_idle_timeout_minutes", 15),
        "version": VERSION,
    })
    return jsonify(payload)


@app.route("/api/session")
def api_session():
    return jsonify({"teacher": is_teacher()})


def active_form_for(station):
    active = find_template(station_state(station).get("active_template_id"))
    if active is None:
        return {"template_name": None, "fields": empty_fields(), "bestandteile": []}
    return {
        "template_name": active.get("name"),
        "fields": active.get("fields", empty_fields()),
        "bestandteile": active.get("bestandteile", []),
    }


@app.route("/api/active-form")
def api_active_form():
    """Formularzustand, mit dem das Schueler-Formular startet bzw. nach
    jedem Druck wieder zurueckgesetzt wird: leer, oder mit der aktiven
    Vorlage dieses Raums vorbefuellt/gesperrt."""
    return jsonify(active_form_for(current_station()))


@app.route("/api/login", methods=["POST"])
def api_login():
    cfg = get_config()
    data = request.get_json(silent=True) or {}
    password = data.get("password", "")
    expected = cfg.get("teacher_password") or ""
    if password and expected and secrets.compare_digest(password, expected):
        session["teacher"] = True
        session["teacher_seen"] = time.time()
        return jsonify({"ok": True})
    time.sleep(1.0)  # bremst Durchprobieren von Passwoertern
    return jsonify({"ok": False, "error": "Falsches Passwort"}), 401


@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.pop("teacher", None)
    session.pop("teacher_seen", None)
    return jsonify({"ok": True})


# Druck ---------------------------------------------------------------------

def _s(value, limit):
    return str(value if value is not None else "")[:limit]


def clean_label_data(payload, form):
    """Bereinigt die vom Browser gesendeten Eingaben und setzt gesperrte
    Vorlagenfelder serverseitig durch (gesperrt = immer Wert der Vorlage)."""
    payload = payload or {}
    data = {k: _s(payload.get(k), MAX_FIELD_LEN) for k in FIELD_KEYS}
    rows = []
    for r in (payload.get("bestandteile") or [])[:MAX_ROWS]:
        if isinstance(r, dict):
            rows.append({"name": _s(r.get("name"), MAX_ROW_NAME), "menge": _s(r.get("menge"), MAX_ROW_MENGE)})

    fields = form.get("fields") or {}
    for k in FIELD_KEYS:
        f = fields.get(k) or {}
        if f.get("locked"):
            data[k] = _s(f.get("value"), MAX_FIELD_LEN)
    for i, tr in enumerate(form.get("bestandteile") or []):
        if tr.get("locked"):
            locked_row = {"name": _s(tr.get("name"), MAX_ROW_NAME), "menge": _s(tr.get("menge"), MAX_ROW_MENGE)}
            if i < len(rows):
                rows[i] = locked_row
            else:
                rows.append(locked_row)
    data["bestandteile"] = rows
    return data


def _do_server_print(cfg, station, label_data):
    if PRINT_SERVICE is None:
        return {"ok": False, "message": "Serverseitiger Druck ist nicht verfügbar."}, 503
    profile = resolve_active_label_profile(cfg, station)
    if not PRINT_SERVICE.media_ok(profile.get("media", "")):
        return {"ok": False, "message": f"Für die Etikettengröße „{profile.get('name')}“ ist kein gültiges DYMO-Format (media) eingetragen."}, 400
    result = PRINT_SERVICE.submit(
        station, profile, label_data, label_config_payload(cfg, profile),
        title=f"Etikett {station.get('name', station['id'])}",
    )
    return result, (200 if result.get("ok") else 502)


@app.route("/api/print", methods=["POST"])
def api_print():
    cfg = get_config()
    station = current_station(cfg)
    if station.get("print_mode") != "server":
        return jsonify({"ok": False, "message": "In diesem Raum wird über den Browser gedruckt."}), 400
    label_data = clean_label_data(request.get_json(silent=True), active_form_for(station))
    result, code = _do_server_print(cfg, station, label_data)
    return jsonify(result), code


# ----------------------------------------------------------------------
# Geschuetzte API (nur Lehrpersonen-Modus)
# ----------------------------------------------------------------------

@app.route("/api/templates", methods=["GET"])
def api_templates_list():
    err = require_teacher()
    if err:
        return err
    return jsonify([{"id": t["id"], "name": t["name"]} for t in get_templates()])


@app.route("/api/templates/<template_id>", methods=["GET"])
def api_templates_get(template_id):
    err = require_teacher()
    if err:
        return err
    t = find_template(template_id)
    if t:
        return jsonify(t)
    return jsonify({"error": "Vorlage nicht gefunden"}), 404


@app.route("/api/templates", methods=["POST"])
def api_templates_save():
    err = require_teacher()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    name = _s(data.get("name"), 200).strip()
    if not name:
        return jsonify({"error": "Bitte einen Namen fuer die Vorlage angeben"}), 400

    fields_in = data.get("fields") or {}
    fields = {}
    for k in FIELD_KEYS:
        f = fields_in.get(k) or {}
        fields[k] = {"value": _s(f.get("value"), MAX_FIELD_LEN), "locked": bool(f.get("locked"))}
    bestandteile = []
    for r in (data.get("bestandteile") or [])[:MAX_ROWS]:
        if isinstance(r, dict):
            bestandteile.append({
                "name": _s(r.get("name"), MAX_ROW_NAME),
                "menge": _s(r.get("menge"), MAX_ROW_MENGE),
                "locked": bool(r.get("locked")),
            })
    template_id = data.get("id")

    with _lock:
        templates = load_json(TEMPLATES_PATH, [])
        if template_id:
            for t in templates:
                if t["id"] == template_id:
                    t.update({"name": name, "fields": fields, "bestandteile": bestandteile})
                    save_json(TEMPLATES_PATH, templates)
                    return jsonify(t)
            return jsonify({"error": "Vorlage nicht gefunden"}), 404
        new_template = {"id": secrets.token_hex(8), "name": name, "fields": fields, "bestandteile": bestandteile}
        templates.append(new_template)
        save_json(TEMPLATES_PATH, templates)
        return jsonify(new_template)


@app.route("/api/templates/<template_id>", methods=["DELETE"])
def api_templates_delete(template_id):
    err = require_teacher()
    if err:
        return err
    with _lock:
        templates = load_json(TEMPLATES_PATH, [])
        new_templates = [t for t in templates if t["id"] != template_id]
        if len(new_templates) == len(templates):
            return jsonify({"error": "Vorlage nicht gefunden"}), 404
        save_json(TEMPLATES_PATH, new_templates)
        # In allen Raeumen, in denen diese Vorlage aktiv war, zuruecksetzen
        state = get_state()
        for sid, st in state["stations"].items():
            if st.get("active_template_id") == template_id:
                st["active_template_id"] = None
        legacy = state.get("legacy")
        if legacy and legacy.get("active_template_id") == template_id:
            legacy["active_template_id"] = None
        save_json(STATE_PATH, state)
    return jsonify({"ok": True})


@app.route("/api/active-template", methods=["POST"])
def api_set_active_template():
    err = require_teacher()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    template_id = data.get("template_id")  # None = keine Vorlage
    if template_id is not None and find_template(template_id) is None:
        return jsonify({"error": "Vorlage nicht gefunden"}), 404
    update_station_state(current_station(), active_template_id=template_id)
    return jsonify({"ok": True})


@app.route("/api/active-label-profile", methods=["POST"])
def api_set_active_label_profile():
    err = require_teacher()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    profile_id = data.get("profile_id")
    cfg = get_config()
    if not any(p["id"] == profile_id for p in get_label_profiles(cfg)):
        return jsonify({"error": "Etikettengröße nicht gefunden"}), 404
    update_station_state(current_station(cfg), active_label_profile_id=profile_id)
    return jsonify({"ok": True})


@app.route("/api/printer-status")
def api_printer_status():
    err = require_teacher()
    if err:
        return err
    cfg = get_config()
    station = current_station(cfg)
    if station.get("print_mode") != "server":
        return jsonify({"mode": "browser"})
    import printing
    printer = station.get("printer") or {}
    host = (printer.get("host") or "").strip()
    out = {"mode": "server", "station": station.get("name"), "host": host, "port": printer.get("port", 9100)}
    if host:
        out["device"] = printing.query_printer_status(host, int(printer.get("port", 9100)))
    else:
        out["device"] = {"reachable": False, "error": "Keine IP-Adresse in config.json eingetragen."}
    out["queue"] = printing.queue_status(station)
    return jsonify(out)


@app.route("/api/test-print", methods=["POST"])
def api_test_print():
    err = require_teacher()
    if err:
        return err
    cfg = get_config()
    station = current_station(cfg)
    if station.get("print_mode") != "server":
        return jsonify({"ok": False, "message": "Testdruck nur bei serverseitigem Druck."}), 400
    profile = resolve_active_label_profile(cfg, station)
    data = {
        "patientName": "Testetikett",
        "abgabehinweise": f"{station.get('name', station['id'])}\nFormat: {profile.get('name')}\n" + time.strftime("%d.%m.%Y %H:%M"),
        "ueberschrift": "Zusammensetzung",
        "freitextUnten": "Wenn dieses Etikett vollständig und unverzerrt ist, stimmt die Einrichtung.",
        "bestandteile": [{"name": "Bestandteil A", "menge": "10,0 g"}, {"name": "Bestandteil B", "menge": "ad 100,0 g"}],
    }
    result, code = _do_server_print(cfg, station, data)
    return jsonify(result), code


# ----------------------------------------------------------------------
# Start
# ----------------------------------------------------------------------

def main():
    global PRINT_SERVICE
    cfg = get_config()
    stations = get_stations(cfg)
    host = os.environ.get("ETIKETTEN_HOST") or cfg.get("host", "127.0.0.1")
    ports = [int(st["port"]) for st in stations]

    if any(st.get("print_mode") == "server" for st in stations):
        import printing
        PRINT_SERVICE = printing.PrintService(
            render_url=f"http://127.0.0.1:{ports[0]}/render",
            print_options=cfg.get("print_options"),
            wait_seconds=cfg.get("print_wait_seconds", 30),
        )
        threading.Thread(target=PRINT_SERVICE.setup_queues, args=(stations,), daemon=True).start()

    log.info("Etikettendrucker, Programmstand %s", VERSION)
    for st in stations:
        log.info("Raum '%s' -> http://%s:%s  (Druck: %s)", st.get("name"), host, st["port"], st.get("print_mode", "browser"))

    if host in ("127.0.0.1", "localhost") and not os.environ.get("ETIKETTEN_NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{ports[0]}")).start()

    try:
        from waitress import serve
    except ImportError:
        if len(ports) > 1:
            raise SystemExit("Für mehrere Räume/Ports wird 'waitress' benötigt: pip install waitress")
        app.run(host=host, port=ports[0], debug=False)
        return
    listen = " ".join(f"{host}:{p}" for p in ports)
    serve(app, listen=listen, threads=int(os.environ.get("ETIKETTEN_THREADS", "12")), ident="Etikettendrucker")


if __name__ == "__main__":
    main()
