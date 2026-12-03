# Etikettendrucker als Docker-Container (TrueNAS „Apps“) – Alternative zur LXC-Installation

Diese Anleitung beschreibt, wie der Etikettendrucker als Container auf dem
TrueNAS SCALE läuft, damit die Android-Tablets (Kiosk-Modus) im Browser
Etiketten auf den DYMO LabelWriter 5XL drucken können.

## Überblick

```
Tablet (Kiosk-Browser)  --HTTP-->  TrueNAS: Container "etikettendrucker"
  http://NAS-IP:8081 (Raum A)        ├─ Webanwendung (ein Port pro Raum)
  http://NAS-IP:8082 (Raum B)        ├─ Chromium (erzeugt das Etikett als PDF)
                                     └─ CUPS + offizieller DYMO-Treiber
                                              │  TCP 9100
                                              ▼
                                     DYMO LabelWriter 5XL (192.168.5.223)
```

- Die Tablets brauchen **keine Druckereinrichtung**. Es erscheint auch kein
  Druckdialog: Das Tablet schickt nur die Eingaben, gedruckt wird vom Container.
- **Jeder Raum hat einen eigenen Port** und damit einen eigenen Drucker.
  Die Tablets eines Raums bekommen nur die Adresse ihres Raums freigeschaltet.
- Vorlagen gelten für alle Räume gemeinsam. Aktive Vorlage und Etikettengröße
  stellt die Lehrkraft pro Raum ein.
- Alle Daten (Vorlagen, Einstellungen, `config.json`) liegen in einem Dataset
  auf dem NAS und überstehen Neustarts und Updates.

## Voraussetzungen

1. **TrueNAS SCALE 24.10 („Electric Eel“) oder neuer.** Ab dieser Version
   laufen Apps als Docker-Container, und es gibt „Install via YAML“. Ältere
   Versionen (Kubernetes-basiert) werden von dieser Anleitung nicht abgedeckt.
2. **Der Drucker hat eine feste IP** (bei euch per DHCP-Reservierung:
   `192.168.5.223`, MAC `F8:5A:00:32:A5:71`).
3. Das NAS erreicht den Drucker im Netz. Die Tablets erreichen das NAS auf den
   Ports 8081/8082 (frei wählbar, siehe unten).
4. Für den einmaligen Bau des Images braucht das NAS Internetzugang: Docker
   Hub, Ubuntu-Paketquellen, PyPI und den Download-Server von Playwright für
   Chromium.

## Schritt 1: Drucker vom NAS aus prüfen

In TrueNAS unter **System → Shell** (ggf. `sudo -i`):

```sh
timeout 3 bash -c '</dev/tcp/192.168.5.223/9100' && echo "Port 9100 offen" || echo "Port 9100 NICHT erreichbar"
```

Der LabelWriter 5XL nimmt Druckaufträge über TCP-Port 9100 an. Ist der Port
nicht erreichbar, bitte zuerst das Netzwerk prüfen (VLAN/Firewall zwischen NAS
und Drucker, Drucker eingeschaltet, LAN-LED leuchtet).

## Schritt 2: Dataset und Programmdateien

1. Ein Dataset anlegen, z. B. `POOL/apps/etikettendrucker`, mit den Ordnern
   `programm` und `data`.
2. Den Inhalt des Zip-Archivs nach `programm` kopieren, z. B. über eine
   SMB-Freigabe oder per `scp`. Danach muss es
   `/mnt/POOL/apps/etikettendrucker/programm/app.py` geben.

## Schritt 3: Image bauen (einmalig bzw. nach Updates)

In der TrueNAS-Shell:

```sh
cd /mnt/POOL/apps/etikettendrucker/programm
docker build -t etikettendrucker:latest -f docker/Dockerfile .
```

Das dauert einige Minuten. Dabei wird auch der DYMO-Treiber aus dem
mitgelieferten Quellcode (`vendor/dymo-lw5xx`) übersetzt. Das fertige Image
belegt etwa 2 GB.

## Schritt 4: App anlegen

**Apps → Discover Apps → ⋮ (oben rechts) → Install via YAML**, Name
`etikettendrucker`, und den Inhalt von `docker/docker-compose.yaml` einfügen.
Dabei den Pfad `/mnt/POOL/apps/etikettendrucker/data` an euer Dataset anpassen:

```yaml
services:
  etikettendrucker:
    image: etikettendrucker:latest
    pull_policy: never
    container_name: etikettendrucker
    restart: unless-stopped
    ports:
      - "8081:8081"   # Raum A
      - "8082:8082"   # Raum B
    volumes:
      - /mnt/POOL/apps/etikettendrucker/data:/data
    environment:
      TZ: Europe/Berlin
      # ETIKETTEN_TEACHER_PASSWORD: "bitte-aendern"
    shm_size: "256m"
```

Beim ersten Start legt der Container `data/config.json` an. Raum A ist darin
bereits mit `192.168.5.223` eingetragen, Raum B noch ohne Drucker.

## Schritt 5: Konfiguration anpassen

`data/config.json` mit einem Texteditor öffnen. Die wichtigsten Stellen:

```json
"stations": [
  { "id": "raum_a", "name": "Raum A", "port": 8081, "print_mode": "server",
    "default_label_profile": "gross_4x6",
    "printer": { "host": "192.168.5.223", "port": 9100 } },
  { "id": "raum_b", "name": "Raum B", "port": 8082, "print_mode": "server",
    "default_label_profile": "gross_4x6",
    "printer": { "host": "", "port": 9100 } }
],
"teacher_password": "lehrkraft2026",
"teacher_idle_timeout_minutes": 15
```

- **`name`**: der Raumname, der oben auf den Tablets angezeigt wird
  (z. B. „Labor 2.14“). Gern anpassen.
- **`id`**: bitte nach der Einrichtung nicht mehr ändern. Daran hängen die
  Raum-Einstellungen.
- **`printer.host`**: IP-Adresse des Druckers in diesem Raum. Für den zweiten
  Drucker später einfach hier eintragen.
- **`port`**: Port des Raums. Wird er geändert, muss die Port-Zuordnung in der
  App-YAML (Schritt 4) gleich lauten.
- **`teacher_password`**: **bitte ändern**. Alternativ setzt ihr es über die
  Umgebungsvariable `ETIKETTEN_TEACHER_PASSWORD` in der YAML; die hat Vorrang.
- **`teacher_idle_timeout_minutes`**: Nach so vielen Minuten ohne Eingabe wird
  der Lehrpersonen-Modus automatisch beendet. So bleibt er auf einem
  Schüler-Tablet nicht versehentlich offen. 0 schaltet die Abmeldung ab.

Nach jeder Änderung an `config.json` die App neu starten
(Apps → etikettendrucker → Restart).

## Schritt 6: Testen

1. Im Browser am PC `http://NAS-IP:8081` öffnen. Oben steht der Raumname.
2. **Lehrpersonen-Modus** öffnen (Passwort) und unter „Drucker“ auf
   **Druckerstatus prüfen** tippen. Das verbraucht kein Etikett. Erwartet wird:
   „✅ Etiketten bereit“.
3. **Testetikett drucken**. Das Etikett muss vollständig und unverzerrt sein,
   mit Rand rundherum.

Die Prüfung geht auch in der Shell:

```sh
docker exec etikettendrucker python3 /app/tools/printer_check.py
```

## Schritt 7: Tablets

Im Kiosk-Modus pro Raum freischalten bzw. als Startseite setzen:

- Raum A: `http://NAS-IP:8081`
- Raum B: `http://NAS-IP:8082`

Es wird nur diese eine Adresse benötigt. Alles Weitere (Schrift, Logo,
Schnittstellen) liegt unter derselben Adresse.

Empfehlenswert, aber optional:
- Dem NAS eine feste IP oder einen DNS-Namen geben, damit die Lesezeichen
  gültig bleiben.
- In der Geräteverwaltung (MDM) die Wortvorschläge und die Autokorrektur der
  Bildschirmtastatur abschalten. Sonst „hilft“ die Tastatur bei Begriffen, die
  die Schüler:innen selbst wissen sollen. Kopieren und Einfügen blockiert das
  Programm selbst.

## Updates

1. Neue Programmdateien nach `programm/` kopieren. `data/` bleibt unberührt.
2. Image neu bauen (Schritt 3).
3. App neu starten (Apps → etikettendrucker → Stop/Start).

## Fehlersuche

| Meldung auf dem Tablet / beim Druckerstatus | Ursache / Abhilfe |
|---|---|
| „Der Drucker ist nicht erreichbar …“ | Drucker aus, LAN-Kabel, falsche IP in `config.json`, Firewall zwischen NAS und Drucker (Port 9100) |
| „Keine Etiketten eingelegt“ / „Etikettenrolle leer“ | Rolle einlegen bzw. Abdeckung schließen |
| „Keine Original-DYMO-Etiketten erkannt“ | Die 5er-Serie druckt nur auf Original-DYMO-Rollen mit Chip |
| „… nicht rechtzeitig abgeschlossen“ | Drucker hat mitten im Druck nicht mehr geantwortet. Der Auftrag wird abgebrochen und nicht später nachgedruckt. Drucker aus- und einschalten und erneut drucken. |
| Etikett verschoben oder abgeschnitten | Die eingelegte Rolle passt nicht zur Etikettengröße, die die Lehrkraft gewählt hat |

Wenn ein Druck nicht klappt, wird **nichts** gedruckt, und die Eingaben der
Schüler:innen bleiben erhalten. Sie können es danach erneut versuchen. Erst
nach einem erfolgreichen Druck werden die Eingaben gelöscht (Once-and-gone).

Protokolle:
- App: Apps → etikettendrucker → Logs
- CUPS/Treiber: `docker exec etikettendrucker tail -100 /var/log/cups/error_log`

## Hinweise zur Sicherheit

- Die Anwendung ist nur für das Schulnetz gedacht (HTTP, keine Verschlüsselung).
  Die Ports 8081/8082 dürfen nicht ins Internet weitergeleitet werden.
- Das Lehrpersonen-Passwort ist eine einfache Zugangssperre für den
  Unterrichtsalltag, keine starke Absicherung. Es steht im Klartext in
  `config.json` bzw. in der App-YAML.
- CUPS läuft nur innerhalb des Containers und ist von außen nicht erreichbar.

## Technische Details

- Basis-Image: `ubuntu:24.04`. CUPS und `cups-filters` aus Ubuntu, der
  DYMO-Treiber `raster2dymolw_v2` mit `lw5xl.ppd` aus dem offiziellen
  DYMO-Repository (GPL-2, siehe `vendor/README-VENDOR.md`).
- Pro Raum legt das Programm beim Start eine CUPS-Warteschlange
  `etikett_<id>` mit `socket://<IP>:9100` an.
- Vor jedem Druck fragt das Programm den Drucker kurz direkt ab (Statusbefehl
  `ESC A 0`, verbraucht kein Etikett), ob er erreichbar ist und Etiketten
  erkennt. Sollte das mit eurem Gerät Probleme machen, lässt es sich pro Raum
  mit `"preflight": false` im Block `printer` abschalten.
- Beide Etiketten (4″ × 6″ und 36 × 89 mm) haben dasselbe Querformat-Layout.
  Die Rollen laufen hochkant durch den Drucker, deshalb wird das Layout beim
  Druck automatisch um 90° gedreht (die Schrift läuft auf der Rolle senkrecht).
  Soll es andersherum gedreht werden, im jeweiligen Profil (`gross_4x6`,
  `klein_36x89`) den Wert `"print_rotation": 270` setzen.
- Das Etikett wird mittig auf das physische Etikett gesetzt, mit gleichem
  Rand an gegenüberliegenden Seiten. Der Drucker kann am Etikettenanfang
  5,6 mm nicht bedrucken, am Ende nur 1,4 mm; deshalb wird das Layout beim
  Druck leicht verkleinert (groß ca. 97 %, klein ca. 87 %). Mit
  `"center_on_label": false` im Profil wird stattdessen der ganze bedruckbare
  Bereich genutzt. Dann ist das Etikett etwas größer, liegt aber nicht mittig.
- Zum Testen ohne Drucker gibt es einen Drucker-Simulator:
  `tools/fake_dymo_printer.py` (lauscht auf Port 9100 und speichert empfangene
  Etiketten als PNG).
