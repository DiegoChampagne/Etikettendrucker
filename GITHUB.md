# Etikettendrucker auf GitHub verwalten

Das Programm liegt in einem (öffentlichen) GitHub-Repository. Der
LXC-Container installiert und aktualisiert sich von dort. Änderungen am
Programm laufen damit so: auf GitHub ändern, im Container
`etikettendrucker-update` aufrufen, fertig.

## Was ins Repository gehört – und was nicht

- **Im Repository:** der Programmcode, das Installationsskript, die
  Anleitungen, der DYMO-Treiber-Quellcode (GPL-2), Schrift und Schullogo.
- **Nicht im Repository:** Passwort, die tatsächliche Konfiguration, Vorlagen
  und Raum-Einstellungen. Die liegen nur auf dem Server in
  `/var/lib/etikettendrucker` und werden von Updates nicht angefasst.
- Die Vorlage `config.docker.json` enthält die interne Drucker-IP
  (192.168.5.223) und das alte Standardpasswort `lehrkraft2026`. Die
  LXC-Installation ersetzt dieses Passwort automatisch durch ein zufälliges.
- **Bitte einmal klären:** Darf das Schullogo (`static/logo.png`) öffentlich
  auf GitHub liegen? Falls nicht, das Repository auf privat stellen (siehe
  unten) oder das Logo entfernen.

## 1. Repository

**https://github.com/DiegoChampagne/Etikettendrucker** (öffentlich, Branch
`main`, angelegt mit einer MIT-Lizenz).

## 2. Programm hochladen (einmalig)

Das gelieferte Zip enthält ein fertiges Git-Repository (versteckter Ordner
`.git`), das schon auf dem Stand von GitHub aufbaut. Es lässt sich deshalb
direkt hochschieben, ohne etwas zu überschreiben. Auf einem Rechner mit Git:

```sh
unzip Etikettendrucker.zip
cd etikettendrucker
git push https://github.com/DiegoChampagne/Etikettendrucker.git main
```

Beim `git push` fragt GitHub nach dem Benutzernamen (`DiegoChampagne`) und
einem **Personal Access Token** als Passwort (GitHub → Settings → Developer
settings → Personal access tokens). Alternativ geht es mit GitHub Desktop:
Ordner hinzufügen („Add local repository“) und „Push origin“.

Nicht über „Add file → Upload files“ auf der Webseite hochladen: Dabei gehen
versteckte Dateien (`.gitignore`, `.dockerignore`) leicht verloren.

Danach lautet die Installation für Matthias:

```
https://raw.githubusercontent.com/DiegoChampagne/Etikettendrucker/main/install.sh
```

## 3. Änderungen vornehmen

- **Kleine Änderungen** (Texte, Adresse, Etikettenformate in
  `config.docker.json`): direkt auf github.com die Datei öffnen, auf den Stift
  klicken, ändern, „Commit changes“.
- **Größere Änderungen:** lokal mit Git (klonen, ändern, `git commit`,
  `git push`).
- Danach im Container: `etikettendrucker-update`. Unten im
  Lehrpersonen-Modus steht der Programmstand (Commit und Datum), so lässt sich
  prüfen, ob das Update angekommen ist.

Achtung: Änderungen an `config.docker.json` wirken nur bei einer **neuen**
Installation. Auf dem laufenden Server gilt
`/var/lib/etikettendrucker/config.json`, die bei Updates erhalten bleibt.

Wer es vorsichtig mag, testet Änderungen erst auf einem Branch: In einem
Test-Container `bash install.sh --branch test …` installieren und erst danach
in `main` übernehmen.

## Privates Repository (falls gewünscht)

Das Skript funktioniert auch mit einem privaten Repository. Der Container
braucht dann Lesezugriff, am einfachsten über einen **Fine-grained Personal
Access Token** mit nur „Contents: Read-only“ für dieses eine Repository:

```sh
bash install-etikettendrucker.sh https://<TOKEN>@github.com/DiegoChampagne/Etikettendrucker.git
```

Das `install.sh` lädt man dann nicht per `wget` herunter, sondern kopiert es
von Hand in den Container. Der Token bleibt in
`/opt/etikettendrucker/.git/config` gespeichert, damit spätere Updates
funktionieren.

## Lizenz

Das Repository wurde mit einer **MIT-Lizenz** angelegt; sie gilt für den
eigenen Programmcode. Ausnahmen mit eigener Lizenz:

- `vendor/dymo-lw5xx/`: DYMO-Treiber, GNU GPL Version 2 (siehe
  `vendor/README-VENDOR.md`).
- `static/fonts/`: Liberation Sans, SIL Open Font License.
- `static/logo.png`: Schullogo der BS 06. Es fällt nicht unter die MIT-Lizenz,
  die Rechte liegen bei der Schule.
