# Etikettendrucker – Container fuer TrueNAS SCALE (oder jeden Docker-Host)
#
# Bauen (im Hauptordner des Programms, also eine Ebene ueber docker/):
#     docker build -t etikettendrucker:latest -f docker/Dockerfile .
#
# Der Container enthaelt:
#   - das Programm (Flask/Waitress), ein Port pro Raum (Standard 8081, 8082)
#   - CUPS + den offiziellen DYMO-Treiber (aus vendor/dymo-lw5xx gebaut)
#   - Chromium (headless, ueber Playwright) zum Erzeugen der Druck-PDFs
# Daten (Vorlagen, Einstellungen, config.json) liegen in /data -> als
# Volume/Dataset auf dem NAS einhaengen.

# ---------- Stufe 1: DYMO-Treiber uebersetzen ----------
FROM ubuntu:24.04 AS dymo-build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential autoconf automake libtool \
      libcups2-dev libcupsimage2-dev libboost-dev \
 && rm -rf /var/lib/apt/lists/*
COPY vendor/dymo-lw5xx /src/dymo
WORKDIR /src/dymo
RUN autoreconf -fi \
 && ./configure \
 && make -C src/lw -j"$(nproc)" \
 && test -x src/lw/raster2dymolw_v2

# ---------- Stufe 2: Laufzeit ----------
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive \
    TZ=Europe/Berlin \
    PYTHONUNBUFFERED=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    ETIKETTEN_DATA_DIR=/data \
    ETIKETTEN_CONFIG_SEED=/app/config.docker.json \
    ETIKETTEN_HOST=0.0.0.0 \
    ETIKETTEN_NO_BROWSER=1

# CUPS mit Filtern, Python (pycups kommt als Systempaket), Schriften
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      cups cups-client cups-filters ghostscript poppler-utils libcupsimage2t64 \
      python3 python3-venv python3-cups \
      fonts-liberation fontconfig tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# DYMO-Treiber
COPY --from=dymo-build /src/dymo/src/lw/raster2dymolw_v2 /usr/lib/cups/filter/raster2dymolw_v2
COPY vendor/dymo-lw5xx/ppd/lw5xl.ppd /usr/share/cups/model/dymo/lw5xl.ppd
RUN chmod 755 /usr/lib/cups/filter/raster2dymolw_v2

# Python-Umgebung + Chromium (nur die schlanke Headless-Variante)
RUN python3 -m venv --system-site-packages /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir "flask>=3.0,<4.0" "waitress>=3.0,<4.0" "playwright>=1.45,<2.0" \
 && apt-get update \
 && /opt/venv/bin/playwright install --with-deps --only-shell chromium \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY app.py printing.py config.json config.docker.json ./
COPY static ./static
COPY templates ./templates
COPY tools ./tools
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh && mkdir -p /data

VOLUME ["/data"]
EXPOSE 8081 8082

HEALTHCHECK --interval=60s --timeout=10s --start-period=40s --retries=3 \
  CMD ["/opt/venv/bin/python", "/app/tools/healthcheck.py"]

ENTRYPOINT ["/entrypoint.sh"]
