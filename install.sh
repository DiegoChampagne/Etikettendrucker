#!/usr/bin/env bash
# =============================================================================
#  Etikettendrucker – vollautomatische Installation und Aktualisierung
#  fuer einen Ubuntu-24.04-LXC-Container (z. B. TrueNAS SCALE "Instances").
#  Als root ausfuehren.
#
#  Erstinstallation (im Container, als root):
#     cd /root
#     wget -O install-etikettendrucker.sh \
#       https://raw.githubusercontent.com/DiegoChampagne/Etikettendrucker/main/install.sh
#     bash install-etikettendrucker.sh https://github.com/DiegoChampagne/Etikettendrucker.git
#
#  Aktualisieren (neuester Stand von GitHub, Daten bleiben erhalten):
#     etikettendrucker-update
#
#  Optionen:
#     <REPO-URL>          GitHub-Adresse (nur bei der Erstinstallation noetig)
#     --passwort WERT     Lehrpersonen-Passwort setzen (in der config.json)
#     --branch NAME       anderen Git-Branch verwenden (Standard: main)
#     --offline           nicht von GitHub aktualisieren, vorhandenen Stand bauen
#
#  Ergebnis:
#     Programm:       /opt/etikettendrucker            (Git-Klon)
#     Daten/Config:   /var/lib/etikettendrucker        (config.json, Vorlagen)
#     Dienst:         systemctl status etikettendrucker
#     Protokoll:      journalctl -u etikettendrucker -f
#     Druckertest:    etikettendrucker-druckertest
# =============================================================================

set -Eeuo pipefail

APP_DIR="${APP_DIR:-/opt/etikettendrucker}"
DATA_DIR="${DATA_DIR:-/var/lib/etikettendrucker}"
VENV_DIR="${VENV_DIR:-/opt/etikettendrucker-venv}"
BROWSERS_DIR="${BROWSERS_DIR:-/opt/etikettendrucker-browsers}"
BRANCH="${BRANCH:-main}"
REPO_URL="${REPO_URL:-}"
DEFAULT_REPO_URL="https://github.com/DiegoChampagne/Etikettendrucker.git"
PLAYWRIGHT_SPEC="${PLAYWRIGHT_SPEC:-playwright>=1.45,<2.0}"
SERVICE="etikettendrucker"
LOG="/var/log/etikettendrucker-install.log"

PASSWORT=""
OFFLINE=0
NO_PULL=0
ORIG_ARGS=("$@")

while [ $# -gt 0 ]; do
    case "$1" in
        --passwort) PASSWORT="${2:-}"; shift 2 ;;
        --branch)   BRANCH="${2:-main}"; shift 2 ;;
        --offline)  OFFLINE=1; shift ;;
        --no-pull)  NO_PULL=1; shift ;;   # intern: nach Selbst-Aktualisierung
        -h|--help)  sed -n '2,32p' "$0"; exit 0 ;;
        http*://*|git@*|file://*|*.git) REPO_URL="$1"; shift ;;
        *) echo "Unbekannte Option: $1 (Hilfe: --help)"; exit 1 ;;
    esac
done

# ---------------------------------------------------------------------------
# Ausgabe / Protokoll
# ---------------------------------------------------------------------------
mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1

step() { echo; echo "==> $*"; }
info() { echo "    $*"; }
fail() { echo; echo "FEHLER: $*"; echo "Details im Protokoll: $LOG"; exit 1; }
trap 'fail "Abbruch in Zeile $LINENO (Befehl: $BASH_COMMAND)"' ERR

echo
echo "=================================================================="
echo " Etikettendrucker – Installation/Aktualisierung  ($(date '+%d.%m.%Y %H:%M'))"
echo "=================================================================="

# ---------------------------------------------------------------------------
# 1. Voraussetzungen
# ---------------------------------------------------------------------------
step "Pruefe System"
[ "$(id -u)" -eq 0 ] || fail "Bitte als root ausfuehren (z. B. 'sudo -i')."
if [ -r /etc/os-release ]; then
    . /etc/os-release
    info "System: ${PRETTY_NAME:-unbekannt}"
    if [ "${ID:-}" != "ubuntu" ] || [ "${VERSION_ID:-}" != "24.04" ]; then
        info "WARNUNG: getestet ist nur Ubuntu 24.04 – fahre trotzdem fort."
    fi
fi
HAVE_SYSTEMD=0
[ -d /run/systemd/system ] && HAVE_SYSTEMD=1
[ "$HAVE_SYSTEMD" -eq 1 ] || info "WARNUNG: systemd laeuft nicht – der Dienst wird ohne Autostart gestartet."

# ---------------------------------------------------------------------------
# 2. Systempakete
# ---------------------------------------------------------------------------
step "Installiere Systempakete (CUPS, Python, Compiler fuer den DYMO-Treiber …)"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends \
    git ca-certificates curl tzdata \
    cups cups-client cups-filters ghostscript poppler-utils libcupsimage2t64 \
    python3 python3-venv python3-cups \
    fonts-liberation fontconfig \
    build-essential autoconf automake libtool \
    libcups2-dev libcupsimage2-dev libboost-dev

if [ ! -e /etc/timezone ] || grep -qE '^(Etc/UTC|UTC)$' /etc/timezone 2>/dev/null; then
    ln -sf /usr/share/zoneinfo/Europe/Berlin /etc/localtime
    echo "Europe/Berlin" > /etc/timezone
    info "Zeitzone auf Europe/Berlin gesetzt"
fi

# ---------------------------------------------------------------------------
# 3. Programm von GitHub holen / aktualisieren
# ---------------------------------------------------------------------------
step "Hole Programm nach $APP_DIR"
SCRIPT_PATH="$(readlink -f "$0" 2>/dev/null || echo "$0")"

if [ -d "$APP_DIR/.git" ]; then
    if [ "$OFFLINE" -eq 1 ] || [ "$NO_PULL" -eq 1 ]; then
        info "Verwende vorhandenen Stand ($(git -C "$APP_DIR" log -1 --format='%h %cd' --date=short))"
    else
        git -C "$APP_DIR" fetch --quiet origin "$BRANCH"
        git -C "$APP_DIR" checkout --quiet "$BRANCH" 2>/dev/null || git -C "$APP_DIR" checkout --quiet -b "$BRANCH" "origin/$BRANCH"
        git -C "$APP_DIR" reset --quiet --hard "origin/$BRANCH"
        info "Stand: $(git -C "$APP_DIR" log -1 --format='%h – %s (%cd)' --date=short)"
        # Hat sich dieses Skript selbst geaendert, mit der neuen Fassung weitermachen
        if ! cmp -s "$SCRIPT_PATH" "$APP_DIR/install.sh"; then
            info "Installationsskript wurde aktualisiert – starte neue Fassung"
            trap - ERR
            exec bash "$APP_DIR/install.sh" --no-pull "${ORIG_ARGS[@]}"
        fi
    fi
elif [ -f "$APP_DIR/app.py" ]; then
    info "Programmordner ohne Git gefunden (z. B. aus Zip) – verwende ihn wie er ist"
else
    if [ -z "$REPO_URL" ]; then
        SCRIPT_DIR="$(dirname "$SCRIPT_PATH")"
        if [ -d "$SCRIPT_DIR/.git" ]; then
            REPO_URL="$(git -C "$SCRIPT_DIR" remote get-url origin 2>/dev/null || true)"
        fi
    fi
    [ -n "$REPO_URL" ] || REPO_URL="$DEFAULT_REPO_URL"
    [ -n "$REPO_URL" ] || fail "Bitte die GitHub-Adresse angeben, z. B.:
    bash $0 https://github.com/DiegoChampagne/Etikettendrucker.git"
    info "Klone $REPO_URL (Branch $BRANCH)"
    git clone --quiet --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
fi
[ -f "$APP_DIR/app.py" ] || fail "$APP_DIR/app.py fehlt – stimmt die Repository-Adresse?"

# ---------------------------------------------------------------------------
# 4. DYMO-Treiber bauen (nur wenn noetig)
# ---------------------------------------------------------------------------
step "DYMO-Treiber (LabelWriter 5xx/5XL)"
DRV_SRC="$APP_DIR/vendor/dymo-lw5xx"
FILTER=/usr/lib/cups/filter/raster2dymolw_v2
PPD_DIR=/usr/share/cups/model/dymo
STAMP=/usr/lib/cups/filter/.raster2dymolw_v2.quelle
SRC_HASH="$(cd "$DRV_SRC" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1)"
if [ -x "$FILTER" ] && [ -f "$STAMP" ] && [ "$(cat "$STAMP")" = "$SRC_HASH" ] && [ -f "$PPD_DIR/lw5xl.ppd" ]; then
    info "Treiber ist aktuell"
else
    BUILD="$(mktemp -d)"
    cp -r "$DRV_SRC/." "$BUILD/"
    BUILD_LOG=/var/log/etikettendrucker-treiberbau.log
    info "Baue Treiber (Compiler-Ausgabe: $BUILD_LOG) …"
    if ! (
        cd "$BUILD"
        autoreconf -fi
        ./configure
        make -C src/lw -j"$(nproc)"
    ) > "$BUILD_LOG" 2>&1; then
        tail -20 "$BUILD_LOG"
        fail "DYMO-Treiber konnte nicht gebaut werden"
    fi
    install -m 755 "$BUILD/src/lw/raster2dymolw_v2" "$FILTER"
    mkdir -p "$PPD_DIR"
    install -m 644 "$DRV_SRC/ppd/lw5xl.ppd" "$PPD_DIR/lw5xl.ppd"
    echo "$SRC_HASH" > "$STAMP"
    rm -rf "$BUILD"
    info "Treiber gebaut und installiert"
fi
if ldd "$FILTER" | grep -q "not found"; then
    fail "Dem DYMO-Treiber fehlen Bibliotheken: $(ldd "$FILTER" | grep 'not found' | tr -s ' ')"
fi

# ---------------------------------------------------------------------------
# 5. Python-Umgebung + Chromium
# ---------------------------------------------------------------------------
step "Python-Umgebung und Chromium (fuer die Druckausgabe)"
[ -x "$VENV_DIR/bin/python" ] || python3 -m venv --system-site-packages "$VENV_DIR"
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet "flask>=3.0,<4.0" "waitress>=3.0,<4.0" "$PLAYWRIGHT_SPEC"
export PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR"
if ! "$VENV_DIR/bin/playwright" install --with-deps --only-shell chromium > /var/log/etikettendrucker-chromium.log 2>&1; then
    tail -15 /var/log/etikettendrucker-chromium.log
    fail "Chromium konnte nicht installiert werden (Internetzugang zu cdn.playwright.dev?)"
fi
"$VENV_DIR/bin/python" -c "import flask, waitress, cups, playwright" \
    || fail "Python-Module fehlen"
info "Python: $("$VENV_DIR/bin/python" --version), Playwright $("$VENV_DIR/bin/python" -c 'import importlib.metadata as m; print(m.version("playwright"))')"

# ---------------------------------------------------------------------------
# 6. CUPS
# ---------------------------------------------------------------------------
step "Druckdienst CUPS"
if [ "$HAVE_SYSTEMD" -eq 1 ]; then
    systemctl enable --quiet --now cups
    # Kein automatisches Einbinden fremder Netzwerkdrucker
    if systemctl list-unit-files cups-browsed.service >/dev/null 2>&1; then
        systemctl disable --quiet --now cups-browsed 2>/dev/null || true
    fi
else
    pgrep -x cupsd >/dev/null || /usr/sbin/cupsd
fi
for i in $(seq 1 40); do lpstat -r >/dev/null 2>&1 && break; sleep 0.25; done
lpstat -r | grep -q "is running" || fail "CUPS laeuft nicht"
info "CUPS laeuft"

# ---------------------------------------------------------------------------
# 7. Daten und Konfiguration
# ---------------------------------------------------------------------------
step "Daten und Konfiguration in $DATA_DIR"
mkdir -p "$DATA_DIR"
CONFIG="$DATA_DIR/config.json"
NEW_PASSWORT=""
if [ ! -f "$CONFIG" ]; then
    cp "$APP_DIR/config.docker.json" "$CONFIG"
    info "Neue config.json angelegt (Raum A: Drucker 192.168.5.223)"
    if [ -z "$PASSWORT" ]; then
        # Das Standardpasswort steht im (oeffentlichen) Repository – daher bei
        # der Erstinstallation ein zufaelliges Passwort erzeugen.
        PASSWORT="$(python3 -c "import secrets,string; a=string.ascii_lowercase+string.digits; a=a.translate(str.maketrans('','','l1o0')); print('-'.join(''.join(secrets.choice(a) for _ in range(4)) for _ in range(3)))")"
        NEW_PASSWORT="$PASSWORT"
    fi
else
    info "Vorhandene config.json bleibt unveraendert"
fi
if [ -n "$PASSWORT" ]; then
    "$VENV_DIR/bin/python" - "$CONFIG" "$PASSWORT" <<'PY'
import json, sys
path, pw = sys.argv[1], sys.argv[2]
cfg = json.load(open(path, encoding="utf-8"))
cfg["teacher_password"] = pw
json.dump(cfg, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
PY
    info "Lehrpersonen-Passwort gesetzt"
fi
chmod 600 "$CONFIG"
if grep -q '"teacher_password": "lehrkraft2026"' "$CONFIG"; then
    info "WARNUNG: Es gilt noch das (oeffentlich bekannte) Standardpasswort. Aendern mit:"
    info "         etikettendrucker-update --passwort NEUES-PASSWORT"
fi

# ---------------------------------------------------------------------------
# 8. Dienst und Hilfsbefehle
# ---------------------------------------------------------------------------
step "Dienst einrichten"
ENV_LINES="Environment=ETIKETTEN_DATA_DIR=$DATA_DIR
Environment=ETIKETTEN_CONFIG_SEED=$APP_DIR/config.docker.json
Environment=ETIKETTEN_HOST=0.0.0.0
Environment=ETIKETTEN_NO_BROWSER=1
Environment=PLAYWRIGHT_BROWSERS_PATH=$BROWSERS_DIR
Environment=PYTHONUNBUFFERED=1"

cat > /usr/local/bin/etikettendrucker-update <<EOF
#!/bin/sh
# Holt den neuesten Stand von GitHub, baut neu und startet den Dienst neu.
# (Arbeitet mit einer Kopie des Skripts, weil es sich beim Update selbst
#  aendern kann.)
tmp="\$(mktemp /tmp/etikettendrucker-install.XXXXXX)"
cp "$APP_DIR/install.sh" "\$tmp"
exec bash "\$tmp" "\$@"
EOF
cat > /usr/local/bin/etikettendrucker-druckertest <<EOF
#!/bin/sh
# Prueft die Drucker aus der config.json (verbraucht kein Etikett).
ETIKETTEN_DATA_DIR="$DATA_DIR" exec "$VENV_DIR/bin/python" "$APP_DIR/tools/printer_check.py" "\$@"
EOF
chmod 755 /usr/local/bin/etikettendrucker-update /usr/local/bin/etikettendrucker-druckertest

if [ "$HAVE_SYSTEMD" -eq 1 ]; then
    cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Etikettendrucker (PTA-Schule BS 06)
After=network-online.target cups.service
Wants=network-online.target cups.service

[Service]
Type=simple
WorkingDirectory=$APP_DIR
$ENV_LINES
ExecStart=$VENV_DIR/bin/python $APP_DIR/app.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
    systemctl enable --quiet "$SERVICE"
    systemctl restart "$SERVICE"
    info "Dienst '$SERVICE' gestartet und fuer den Systemstart aktiviert"
else
    pkill -f "$APP_DIR/app.py" 2>/dev/null || true
    ( export ETIKETTEN_DATA_DIR="$DATA_DIR" ETIKETTEN_CONFIG_SEED="$APP_DIR/config.docker.json" \
             ETIKETTEN_HOST=0.0.0.0 ETIKETTEN_NO_BROWSER=1 PLAYWRIGHT_BROWSERS_PATH="$BROWSERS_DIR" PYTHONUNBUFFERED=1
      cd "$APP_DIR" && nohup "$VENV_DIR/bin/python" "$APP_DIR/app.py" >> /var/log/etikettendrucker.log 2>&1 & )
    info "Programm im Hintergrund gestartet (ohne systemd, kein Autostart)"
fi

# ---------------------------------------------------------------------------
# 9. Abschlusspruefung
# ---------------------------------------------------------------------------
step "Pruefe, ob das Programm antwortet"
PORTS="$("$VENV_DIR/bin/python" -c "import json; c=json.load(open('$CONFIG', encoding='utf-8')); print(' '.join(str(s['port']) for s in c.get('stations', [])))")"
FIRST_PORT="${PORTS%% *}"
OK=0
for i in $(seq 1 60); do
    if curl -fs "http://127.0.0.1:$FIRST_PORT/api/health" >/dev/null 2>&1; then OK=1; break; fi
    sleep 1
done
[ "$OK" -eq 1 ] || fail "Programm antwortet nicht. Protokoll: journalctl -u $SERVICE -n 50"
info "Programm laeuft"

step "Druckerpruefung (verbraucht kein Etikett)"
trap - ERR
/usr/local/bin/etikettendrucker-druckertest || true

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
echo "=================================================================="
echo " FERTIG. Adressen fuer Browser und Tablets:"
"$VENV_DIR/bin/python" - "$CONFIG" "${IP:-<IP-des-Containers>}" <<'PY'
import json, sys
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
for st in cfg.get("stations", []):
    host = (st.get("printer") or {}).get("host") or "noch kein Drucker eingetragen"
    print(f"   {st.get('name', st['id']):<12} http://{sys.argv[2]}:{st['port']}   (Drucker: {host})")
PY
echo
if [ -n "$NEW_PASSWORT" ]; then
    echo " Lehrpersonen-Passwort (bitte notieren!):  $NEW_PASSWORT"
    echo "    aendern: etikettendrucker-update --passwort NEUES-PASSWORT"
    echo
fi
echo " Konfiguration:  $CONFIG"
echo "                 (nach Aenderungen: systemctl restart $SERVICE)"
echo " Aktualisieren:  etikettendrucker-update"
echo " Druckertest:    etikettendrucker-druckertest"
echo " Protokoll:      journalctl -u $SERVICE -f"
echo "=================================================================="
