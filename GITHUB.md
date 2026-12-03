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
  auf GitHub liegen? Falls nicht, das Repository privat anlegen (siehe unten).

## 1. Repository anlegen

1. Auf github.com anmelden. Am besten mit einem Schul- oder
   Organisations-Account, damit nicht alles an einer Person hängt.
2. **New repository**, Name `etikettendrucker`, Sichtbarkeit **Public**.
   Wichtig: **keine** README, .gitignore oder Lizenz anlegen lassen
   (das Repository muss leer sein).

## 2. Programm hochladen

Das gelieferte Zip enthält bereits ein fertiges Git-Repository (versteckter
Ordner `.git`, Branch `main`). Auf einem Rechner mit Git:

```sh
unzip Etikettendrucker.zip
cd etikettendrucker
git remote add origin https://github.com/<OWNER>/etikettendrucker.git
git push -u origin main
```

Beim `git push` fragt GitHub nach Benutzername und einem **Personal Access
Token** als Passwort (GitHub → Settings → Developer settings → Personal access
tokens). Alternativ geht es mit GitHub Desktop oder einem SSH-Schlüssel.

Der Upload über die Weboberfläche („Add file → Upload files“) geht auch.
Dabei werden aber versteckte Dateien (`.gitignore`, `.dockerignore`) leicht
übersehen, deshalb ist der Weg über Git besser.

Nach dem Hochladen ist die Installationsadresse für Matthias:

```
https://raw.githubusercontent.com/<OWNER>/etikettendrucker/main/install.sh
https://github.com/<OWNER>/etikettendrucker.git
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
bash install-etikettendrucker.sh https://<TOKEN>@github.com/<OWNER>/etikettendrucker.git
```

Das `install.sh` lädt man dann nicht per `wget` herunter, sondern kopiert es
von Hand in den Container. Der Token bleibt in
`/opt/etikettendrucker/.git/config` gespeichert, damit spätere Updates
funktionieren.

## Lizenz

Der mitgelieferte DYMO-Treiber steht unter der GPL-2 (siehe
`vendor/README-VENDOR.md`). Für den eigenen Programmcode ist noch keine Lizenz
festgelegt. Ohne Lizenzdatei gilt: öffentlich einsehbar, aber nicht frei
weiterverwendbar. Soll das Programm z. B. auch anderen Schulen offenstehen,
kann man eine Lizenzdatei ergänzen (etwa MIT oder GPL).
