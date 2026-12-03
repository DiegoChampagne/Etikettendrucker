# Mitgelieferter DYMO-Treiber (LabelWriter 5xx-Serie)

`dymo-lw5xx/` ist der offizielle Linux-CUPS-Treiber von DYMO für die
LabelWriter-550-Serie und den LabelWriter 5XL.

- Quelle: https://github.com/dymosoftware/Drivers (Ordner `LW5xx_Linux`)
- Stand: Commit 9f2f15b3f1c2dddf4dcdfb64f380748120d249ba (18.09.2025)
- Lizenz: GNU GPL Version 2 (siehe `dymo-lw5xx/LICENSE` bzw. `COPYING`)

Änderungen gegenüber dem Original (damit er mit aktuellen Compilern im
Container baut):

1. Der mitgelieferte, unvollständige Boost-Ordner `src/boost` wurde entfernt;
   stattdessen wird die Boost-Version des Betriebssystems verwendet
   (`libboost-dev`).
2. In `src/lm/LabelManagerLanguageMonitorV2.cpp` wurde `#include <ctime>`
   ergänzt.
3. Der Ordner `icons` (nur für macOS relevant) wurde entfernt.

Der Treiber wird beim Bau des Containers aus diesen Quellen übersetzt
(siehe `docker/Dockerfile`). Verwendet werden nur der Filter
`raster2dymolw_v2` und die Druckerbeschreibung `ppd/lw5xl.ppd`.

Bekannte Eigenheit (beim Testen gefunden): Mit der Treiberoption
`DymoHalftoning=Default` sendet der Treiber keine Bilddaten und der
Drucker wartet endlos. Das Programm verwendet daher immer
`DymoHalftoning=ErrorDiffusion` (Voreinstellung des Treibers).
