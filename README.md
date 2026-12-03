# Etikettendrucker – PTA-Schule (BS 06)

Programm zum Bedrucken von Rezeptur-Etiketten auf DYMO-LabelWriter-Druckern.
Bedient wird es im Browser, am **Tablet** oder am **PC**.

Es gibt zwei Betriebsarten:

1. **Im Schulnetz auf einem Server, für die Tablets – empfohlen.** Das
   Programm druckt selbst über das Netzwerk auf den LabelWriter 5XL, auf dem
   Tablet erscheint kein Druckdialog. Jeder Raum hat eine eigene Adresse mit
   eigenem Drucker:
   - Raum A: `http://SERVER-IP:8081`
   - Raum B: `http://SERVER-IP:8082`

   Einrichtung für die IT:
   - **`INSTALL-LXC.md`**: LXC-Container mit Ubuntu 24.04, vollautomatisch per
     `install.sh` (Installation und Updates von GitHub). **Standardweg.**
   - `INSTALL-DOCKER.md`: als Docker-Container (Alternative).
   - `GITHUB.md`: Repository anlegen und pflegen.
2. **Auf einem einzelnen PC (Windows/Linux).** Gedruckt wird dann über den
   normalen Druckdialog des Browsers, der Drucker muss am PC eingerichtet sein
   (siehe unten „Betrieb an einem einzelnen PC“).

## Grundprinzipien

- **Eigene Leistung der Schüler:innen:** Das Etikett wird direkt auf dem
  Bildschirm ausgefüllt, genau so, wie es gedruckt wird. Die Felder haben
  keine Beschriftungen oder Hinweise. Herstellungs- und Verfallsdatum tragen
  die Schüler:innen selbst ins freie Textfeld ein.
- **Once-and-gone:** Nach einem erfolgreichen Druck werden alle freien Eingaben
  sofort gelöscht. Ein Etikett kann nicht nochmal gedruckt werden.
- **Kein Kopieren und Einfügen** in den Eingabefeldern, auch nicht über das
  Kontextmenü oder die Einfügen-Leiste der Tablet-Tastatur.
- **Nur Schwarz-Weiß.**
- **Lehrpersonen-Modus** (passwortgeschützt): Vorlagen anlegen, bei denen
  einzelne Felder vorausgefüllt und gesperrt sind, um Zeit zu sparen.

## Bedienung für Schüler:innen

1. Etikett auf dem Bildschirm ausfüllen. Links stehen Name, Abgabehinweise mit
   Herstellungs- und Verfallsdatum, unten die feste Schuladresse mit Logo.
   Rechts stehen die Überschrift, die Bestandteile mit Mengen (weitere Zeilen
   über „+ Zeile“) und darunter ein freies Textfeld.
2. **„Etikett drucken“** öffnet eine Vorschau zur Kontrolle.
3. **„Jetzt drucken“**:
   - **Am Tablet** erscheint kein Druckdialog. Nach ein bis zwei Sekunden kommt
     „✅ Etikett wurde gedruckt“, danach sind die Eingaben gelöscht.
   - **Klappt der Druck nicht** (Drucker aus, keine Etiketten …), erscheint eine
     verständliche Meldung. Es wird nichts gedruckt, und die Eingaben bleiben
     erhalten. Nach Behebung einfach erneut drucken.

## Bedienung für Lehrkräfte

Oben rechts auf **„🔒 Lehrpersonen-Modus“** tippen und das Passwort eingeben.
Oben steht immer, in welchem Raum man sich gerade befindet.

- **Vorlagen** anlegen, bearbeiten, löschen. Felder ausfüllen und bei Bedarf
  „gesperrt“ anhaken. Gesperrte Felder können die Schüler:innen nicht ändern.
  Das prüft auch der Server, Manipulationen am Tablet nützen also nichts.
  **Vorlagen gelten für alle Räume.**
- **Aktive Vorlage für Schüler:innen:** gilt **nur für diesen Raum**. Sie wird
  beim Start und nach jedem Druck automatisch geladen.
- **Etikettengröße:** gilt **nur für diesen Raum** und muss zur eingelegten
  Rolle passen:
  - *Groß – 4″ × 6″ (Versandetikett, Querformat)*, DYMO 1744907 / S0904980
  - *Klein – 36 × 89 mm (Adressetikett, Querformat)*, DYMO 99012

  Beide Formate haben dieselbe Aufteilung. Weil die Rollen hochkant durch
  den Drucker laufen, wird das Etikett beim Druck um 90° gedreht: Auf der
  Rolle läuft die Schrift senkrecht.
- **Drucker** (nur bei Serverbetrieb):
  - *Druckerstatus prüfen* zeigt, ob der Drucker erreichbar ist und
    Etiketten erkennt. Verbraucht kein Etikett.
  - *Testetikett drucken* zeigt, ob Größe und Ausrichtung stimmen.
- **Automatische Abmeldung:** Nach 15 Minuten ohne Eingabe wird der
  Lehrpersonen-Modus beendet. Ein vergessener Lehrpersonen-Modus bleibt so auf
  einem Schüler-Tablet nicht offen. Trotzdem nach der Arbeit bitte
  „Lehrpersonen-Modus verlassen“ tippen.

Das Passwort legt die IT bei der Installation fest. Die LXC-Installation
erzeugt sonst ein zufälliges Passwort. Am einzelnen PC gilt das
Standardpasswort `lehrkraft2026`, **bitte ändern** (in `config.json`, siehe
unten).

## Einstellungen (`config.json`)

Auf dem Server liegt die Datei unter `/var/lib/etikettendrucker/config.json`
(LXC) bzw. im Datenordner `data/config.json` (Docker), am PC im
Programmordner. Nach Änderungen das Programm bzw. die App neu starten.

- `stations`: die Räume mit Name, Port und Drucker-IP. Details stehen in
  `INSTALL-LXC.md`.
- `school_address_lines`: die aufgedruckte Absenderadresse.
- `teacher_password`: das Passwort für den Lehrpersonen-Modus. Es steht im
  Klartext in der Datei: eine einfache Zugangssperre für den Unterrichtsalltag,
  keine starke Absicherung.
- `teacher_idle_timeout_minutes`: Zeit bis zur automatischen Abmeldung
  (0 = aus).
- `label_profiles`: die Etikettengrößen. Jedes Profil enthält:
  - `width_mm`/`height_mm`: Größe des Etikett-Layouts.
  - `media`: das passende DYMO-Format im Druckertreiber.
  - `print_rotation`: Drehung beim Druck für Querformat-Layouts (90 oder 270).
  - `bestandteile_rows_default`: Anzahl der leeren Zeilen.
  - `bestandteile_rows_recommended_max`: ab dieser Zeilenzahl wird die Schrift
    automatisch kleiner.
  - `layout`: Schriftgrößen, Abstände, Spaltenverhältnis (`columns`),
    Logogröße und Bildschirmvergrößerung (`scale`).

  Ein weiteres Format kann man durch Kopieren und Anpassen eines Profils
  ergänzen. Die `id` muss eindeutig sein.

Gespeicherte Vorlagen liegen in `data/templates.json`, die Raum-Einstellungen
(aktive Vorlage, Etikettengröße) in `data/state.json`. Ein Backup des
`data`-Ordners sichert alles.

Das Schullogo liegt als freigestellte Schwarz-Weiß-Grafik unter
`static/logo.png`. Als Schrift wird „Liberation Sans“ mitgeliefert. Sie ist
gleich breit wie Arial und sorgt dafür, dass PC, Tablet und Druck exakt gleich
aussehen.

## Betrieb an einem einzelnen PC

Voraussetzung ist **Python 3.9 oder neuer**. Unter Windows von python.org
installieren und dabei „Add python.exe to PATH“ anhaken.

1. Ordner auf den PC kopieren, an dem der Drucker angeschlossen ist.
2. **Windows:** Doppelklick auf `run_windows.bat`.
   **Linux:** `./run_linux.sh`
3. Der Browser öffnet `http://127.0.0.1:5000`. Das Fenster mit dem Startskript
   muss offen bleiben.
4. Beim Drucken im Browser-Druckdialog den LabelWriter wählen,
   **Skalierung 100 %** einstellen und das passende Etikettenformat wählen.

Unter Windows den Treiber über „DYMO Connect for Desktop“ installieren. Unter
Linux bietet DYMO einen CUPS-Treiber an, der sich aber nicht ganz einfach
einrichten lässt. Für Linux ist der Serverbetrieb (LXC/Docker) deutlich bequemer:
Dort ist der Treiber bereits fertig eingebaut.

## Bekannte Einschränkungen

- Die Drucker der 5er-Serie (550/5XL) drucken nur auf **Original-DYMO-Etiketten
  mit Chip**.
- Das große 4″×6″-Format braucht einen **LabelWriter 5XL**. Ein 550/550 Turbo
  ist dafür zu schmal.
- Wird die Etikettengröße umgestellt, sehen bereits geöffnete Schüler-Tablets
  das neue Format erst nach dem nächsten Neuladen der Seite bzw. nach dem
  nächsten Druck.
- Der Netzwerkdruck auf den echten 5XL wurde mit einem Drucker-Simulator
  getestet, der das DYMO-Protokoll nachbildet, nicht mit dem echten Gerät.
  Bitte bei der Einrichtung einmal den Testdruck machen.
