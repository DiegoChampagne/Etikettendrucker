# Etikettendrucker im LXC-Container (Ubuntu 24.04) – Anleitung für die IT

Ein Skript installiert alles vollautomatisch: Systempakete, CUPS, den
DYMO-Treiber (wird aus dem mitgelieferten Quellcode gebaut), Python, Chromium
für die Druckausgabe, die Konfiguration und einen systemd-Dienst mit Autostart.
Updates kommen später mit einem einzigen Befehl von GitHub.

```
Tablet (Kiosk-Browser) --HTTP--> LXC "etikettendrucker" (Ubuntu 24.04)
  http://<LXC-IP>:8081 (Raum A)    ├─ Dienst etikettendrucker (Web-App, ein Port pro Raum)
  http://<LXC-IP>:8082 (Raum B)    ├─ Chromium (erzeugt das Etikett als PDF)
                                   └─ CUPS + offizieller DYMO-Treiber
                                            │ TCP 9100
                                            ▼
                                   DYMO LabelWriter 5XL (192.168.5.223)
```

## 1. Container anlegen

- **Image:** Ubuntu 24.04 (noble). Auf TrueNAS SCALE (ab 25.04) z. B. unter
  „Instances“, alternativ auf jedem anderen LXC/Incus- oder Proxmox-Host.
- **Ressourcen:** 1–2 CPU-Kerne, 1–2 GB RAM, etwa 5 GB Speicher.
- **Netzwerk:** Der Container braucht eine **eigene IP im Schulnetz** (Bridge
  bzw. macvlan auf das LAN, kein reines NAT). Er muss den Drucker
  (192.168.5.223, TCP 9100) erreichen, und die Tablets müssen ihn auf den
  Ports 8081/8082 erreichen. Am besten eine feste IP bzw. DHCP-Reservierung
  vergeben, damit die Tablet-Lesezeichen gültig bleiben.
- Ein unprivilegierter Container reicht. Docker im Container ist nicht nötig.
- **Internetzugang während der Installation:** github.com, die
  Ubuntu-Paketquellen, pypi.org sowie cdn.playwright.dev bzw.
  playwright.download.prss.microsoft.com (Chromium).

## 2. Installieren

Im Container als root:

```sh
cd /root
wget -O install-etikettendrucker.sh \
  https://raw.githubusercontent.com/DiegoChampagne/Etikettendrucker/main/install.sh
bash install-etikettendrucker.sh https://github.com/DiegoChampagne/Etikettendrucker.git
```

Das Repository liegt unter https://github.com/DiegoChampagne/Etikettendrucker
(siehe `GITHUB.md`). Die Adresse am Ende des zweiten Befehls darf auch
weggelassen werden, das Skript kennt sie. Das Passwort für den Lehrpersonen-Modus
lässt sich direkt mitgeben: `--passwort MEIN-PASSWORT`. Ohne diese Angabe wird
bei der Erstinstallation ein zufälliges Passwort erzeugt und am Ende angezeigt.
**Bitte notieren.**

Die Installation dauert einige Minuten. Am Ende stehen die Adressen für die
Tablets, das Passwort und das Ergebnis der Druckerprüfung da. Das vollständige
Protokoll liegt in `/var/log/etikettendrucker-install.log`.

## 3. Einstellungen

Die Konfiguration liegt in **`/var/lib/etikettendrucker/config.json`** (nur für
root lesbar). Raum A ist mit dem Drucker `192.168.5.223` vorbelegt, Raum B noch
ohne Drucker. Typische Anpassungen:

```json
"stations": [
  { "id": "raum_a", "name": "Raum A", "port": 8081, ...,
    "printer": { "host": "192.168.5.223", "port": 9100 } },
  { "id": "raum_b", "name": "Raum B", "port": 8082, ...,
    "printer": { "host": "", "port": 9100 } }
]
```

- **`name`**: Raumname, der oben auf den Tablets steht. Gern anpassen.
- **`printer.host`**: IP des Druckers. Für den zweiten Drucker hier eintragen.
- **`id`**: nach der Einrichtung nicht mehr ändern, daran hängen die
  Raum-Einstellungen.
- **`teacher_idle_timeout_minutes`**: automatische Abmeldung aus dem
  Lehrpersonen-Modus (Standard 15).

Danach: `systemctl restart etikettendrucker`

Weitere Optionen (Etikettenformate, Drehrichtung, Ränder) sind in `README.md`
und `INSTALL-DOCKER.md` (Abschnitt „Technische Details“) beschrieben.

## 4. Testen

```sh
etikettendrucker-druckertest      # Drucker erreichbar? Etiketten erkannt? (kein Etikett)
```

Danach im Browser `http://<LXC-IP>:8081` öffnen, in den Lehrpersonen-Modus
wechseln und unter „Drucker“ **Testetikett drucken** wählen. Das Etikett soll
vollständig sein und ringsum Rand haben. Unten im Lehrpersonen-Modus steht der
**Programmstand** (Git-Commit und Datum).

## 5. Tablets

Im Kiosk-Modus pro Raum freischalten bzw. als Startseite setzen:

- Raum A: `http://<LXC-IP>:8081`
- Raum B: `http://<LXC-IP>:8082`

Optional in der Geräteverwaltung die Wortvorschläge und die Autokorrektur der
Tastatur abschalten.

## 6. Aktualisieren

```sh
etikettendrucker-update                    # neuester Stand von GitHub
etikettendrucker-update --passwort NEU     # dabei auch das Passwort ändern
```

Das Update holt den neuesten Stand von GitHub. Den DYMO-Treiber baut es nur
neu, wenn sich dessen Quellcode geändert hat. Danach startet es den Dienst neu.
**Vorlagen, Raum-Einstellungen und `config.json` bleiben erhalten.** Hat sich
das Installationsskript selbst geändert, arbeitet das Update automatisch mit
der neuen Fassung weiter.

## Befehle und Pfade

| Was | Befehl / Pfad |
|---|---|
| Status des Dienstes | `systemctl status etikettendrucker` |
| Neu starten (z. B. nach Änderung der config.json) | `systemctl restart etikettendrucker` |
| Laufendes Protokoll | `journalctl -u etikettendrucker -f` |
| Druckerprüfung | `etikettendrucker-druckertest` |
| Update | `etikettendrucker-update` |
| Programm (Git-Klon, nicht von Hand ändern) | `/opt/etikettendrucker` |
| Daten: config.json, Vorlagen, Raum-Einstellungen | `/var/lib/etikettendrucker` (**sichern!**) |
| Python-Umgebung / Chromium | `/opt/etikettendrucker-venv`, `/opt/etikettendrucker-browsers` |
| Installationsprotokoll | `/var/log/etikettendrucker-install.log` |
| Treiberbau / Chromium-Installation | `/var/log/etikettendrucker-treiberbau.log`, `/var/log/etikettendrucker-chromium.log` |
| CUPS-Protokoll | `/var/log/cups/error_log` |

Backup: Es reicht, `/var/lib/etikettendrucker` zu sichern. Alles andere stellt
das Installationsskript jederzeit wieder her.

## Fehlersuche

| Meldung | Ursache / Abhilfe |
|---|---|
| „Der Drucker ist nicht erreichbar …“ | Drucker aus, LAN-Kabel, falsche IP, Firewall/VLAN zwischen Container und Drucker (TCP 9100). `etikettendrucker-druckertest` zeigt auch, welche anderen Ports offen sind. |
| „Keine Etiketten eingelegt“ / „Rolle leer“ | Rolle einlegen bzw. Abdeckung schließen |
| „Keine Original-DYMO-Etiketten erkannt“ | Die 5er-Serie druckt nur auf Original-DYMO-Rollen mit Chip |
| „… nicht rechtzeitig abgeschlossen“ | Drucker hat mitten im Druck nicht mehr geantwortet. Der Auftrag wird abgebrochen und nicht später nachgedruckt. Drucker aus- und einschalten. |
| Tablets erreichen die Seite nicht | Hat der Container eine eigene LAN-IP? Sind Ports 8081/8082 erreichbar? Steht die Adresse in der Kiosk-Freigabe? |
| Installation bricht ab | Die letzten Zeilen nennen den Grund, Details im Installationsprotokoll. Das Skript kann gefahrlos erneut gestartet werden. |

Schlägt ein Druck fehl, wird **nichts** gedruckt, und die Eingaben der
Schüler:innen bleiben erhalten.

## Was das Skript genau macht

1. Prüft, ob es als root läuft und ob das System Ubuntu 24.04 ist; bei einer
   anderen Version warnt es nur und macht weiter.
2. Installiert per `apt` CUPS, cups-filters, Ghostscript, libcupsimage,
   Python 3 mit python3-cups und die Liberation-Schriften, außerdem die
   Compiler und Bibliotheken für den Treiberbau. Stellt die Zeitzone auf
   Europe/Berlin.
3. Klont das Repository nach `/opt/etikettendrucker` bzw. aktualisiert es
   (`git fetch` + `reset --hard origin/main`).
4. Baut den DYMO-Treiber aus `vendor/dymo-lw5xx` (Filter `raster2dymolw_v2`,
   PPD `lw5xl.ppd`), aber nur, wenn sich der Quellcode geändert hat.
5. Legt die Python-Umgebung an (Flask, Waitress, Playwright) und installiert
   Chromium (Headless-Shell) samt Abhängigkeiten.
6. Aktiviert CUPS und schaltet `cups-browsed` ab, damit keine fremden
   Netzwerkdrucker automatisch eingebunden werden.
7. Legt beim ersten Mal `/var/lib/etikettendrucker/config.json` an (Rechte 600)
   und erzeugt ein Passwort.
8. Richtet den systemd-Dienst `etikettendrucker` (läuft als root, startet
   automatisch neu) und die Befehle `etikettendrucker-update` und
   `etikettendrucker-druckertest` ein.
9. Prüft, ob das Programm antwortet, prüft die Drucker und gibt die Adressen
   aus.

Das Skript kann beliebig oft ausgeführt werden. Ein erneuter Lauf entspricht
einem Update.

## Sicherheit

- Nur fürs Schulnetz gedacht (HTTP, keine Verschlüsselung). Die Ports
  8081/8082 nicht ins Internet weiterleiten.
- Das Lehrpersonen-Passwort ist eine einfache Zugangssperre für den
  Unterrichtsalltag. Es steht im Klartext in der `config.json` (nur root kann
  sie lesen), **nicht** im Repository.
- CUPS ist nur innerhalb des Containers erreichbar (localhost:631).
