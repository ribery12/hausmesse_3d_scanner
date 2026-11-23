# 3D-Scanner mit Drehteller – Hausmesse-Projekt

🇩🇪 Deutsch · [🇬🇧 English](README.en.md)

Ein Objekt steht auf einem motorisierten Drehteller. Ein Raspberry Pi dreht den Teller schrittweise und fotografiert das Objekt aus allen Richtungen. Die Fotos gehen über ein Netzwerkkabel an einen PC, der daraus ein 3D-Modell (`.ply` / `.stl`) berechnet.

Besucher wählen am Touch-Display zwischen drei Verfahren:

| Verfahren | Prinzip | Ergebnis |
|---|---|---|
| **RealityScan** (Photogrammetrie) | Normale Fotos aus vielen Winkeln, RealityScan rekonstruiert daraus das Modell | Texturiertes Modell, Präsentation als drehende Szene in Blender |
| **Laserscan** (Lasertriangulation) | Zwei rote Linienlaser zeichnen eine Linie auf das Objekt, aus deren Lage im Bild wird die 3D-Form berechnet | Punktwolke → Mesh (`model.stl`), Vorschau im Open3D-Fenster |
| **Beides** | Erst Laserscan, dann RealityScan | beide Ergebnisse |

## Inhalt

1. [Systemübersicht](#systemübersicht)
2. [Repository-Struktur](#repository-struktur)
3. [Hardware](#hardware)
4. [Schnellstart](#schnellstart)
5. [Installation Raspberry Pi](#installation-raspberry-pi)
6. [Installation PC](#installation-pc)
7. [Kalibrierung](#kalibrierung-nur-laserscan)
8. [Betrieb](#betrieb)
9. [Konfiguration](#konfiguration)
10. [Funktionsweise](#funktionsweise)
11. [Fehlersuche](#fehlersuche)
12. [Bekannte Probleme](#bekannte-probleme--offene-punkte)

---

## Systemübersicht

```mermaid
flowchart LR
    subgraph Pi["Raspberry Pi 5"]
        GUI["raspi_gui.py<br/>Display"] --> SCAN["Scan-Skripte<br/>Motor, Kamera, Laser"]
        SCAN --> SEND["Fotos senden<br/>TCP 5050"]
    end
    subgraph PC["PC (Windows)"]
        RECV["pc_receiver.py"] --> LASER["Laser-Pipeline<br/>Punktwolke → Mesh"]
        RECV --> RS["RealityScan-Pipeline<br/>RealityScan → Blender"]
        CAL[("Kalibrierdaten<br/>.npz")] --> LASER
    end
    SEND -- "Netzwerkkabel" --> RECV
    RECV -. "OK / ERR" .-> GUI
```

**Ablauf eines Scans:**

1. Am Touch-Display **SCAN START** tippen, Scan-Art und Winkelabstand (1–10°) wählen.
2. Der Pi löscht alte Fotos und startet das passende Scan-Skript: Foto bei 0°, dann immer *drehen → 0,5 s warten → Foto*, bis 360° erreicht sind.
3. Der Pi schickt alle Fotos per TCP an `pc_receiver.py` auf dem PC.
4. Der PC speichert die Fotos in `scans/scan_<Datum_Uhrzeit>/` und startet die passende Pipeline.
5. Der PC antwortet mit `OK` oder `ERR:<Meldung>`, das Display zeigt das Ergebnis an.

---

## Repository-Struktur

```
final_everything/
├── Raspi_scripts/                  → kommt auf den Raspberry Pi (/home/hausmesse/)
│   ├── raspi_gui.py                  Touch-Oberfläche (Startpunkt auf dem Pi)
│   ├── calib_hardware.py             Hardware-Funktionen für den Kalibriermodus (von der GUI importiert)
│   ├── stepmotor_with_new_cam.py     Scan für RealityScan (Fotos ohne Laser)
│   ├── stepmotor_two_lasers.py       Scan für Laserscan (pro Position 1 Foto je Laser)
│   └── turntable_calibrate.py        Drehteller-Kalibrierfotos per Kommandozeile (Alternative zur GUI)
│
├── laserscan_scripts/              → kommt auf den PC (Ordner "scanner/")
│   ├── pc_receiver.py                Empfängt Fotos vom Pi, startet die Pipelines (Startpunkt auf dem PC)
│   ├── pc_pipeline_two_lasers.py     Laser-Pipeline: 2× Punktwolke → zusammenfügen → Mesh
│   ├── scan_to_pointcloud.py         Laserfotos → 3D-Punktwolke
│   ├── 05_pointcloud_to_mesh.py      Punktwolke → Dreiecksnetz (Poisson)
│   ├── calibrate_camera_with_pictureerror.py   Kamerakalibrierung (mit Fehler pro Bild)
│   ├── calibrate_laser_plane.py      Laserebenen-Kalibrierung
│   ├── calibrate_turntable_axis.py   Drehachsen-Kalibrierung
│   ├── merge_scans.py                Extra-Werkzeug: zwei Scans desselben Objekts zusammenfügen
│   └── *.npz                         Unsere Kalibrierdaten (gehören nach calibration/, siehe unten)
│
├── RealityScan Pipelines/          → kommt auf den PC (z. B. V:\Hausmesse\PipelineV5\)
│   ├── run_pipeline_v5.ps1           RealityScan per Kommandozeile + Blender starten
│   └── setup_turntable.py            Blender-Skript: Modell zentrieren, Kamera/Licht, 360°-Animation
│
└── scans/                          Ausgabeordner (wird automatisch befüllt)
```

---

## Hardware

| Bauteil | Hinweis |
|---|---|
| Raspberry Pi 5 | Braucht `rpi-lgpio` statt `RPi.GPIO` (siehe Installation) |
| Raspberry Pi Camera Module 3 | 12 MP, 76°, Autofokus; Auflösung im Projekt: 4608 × 2592 |
| Joy-IT RB-TFT3.5 (3,5"-Touchdisplay) | GUI ist auf ca. 480 × 320 Pixel ausgelegt |
| Schrittmotor 28BYJ-48 + Treiberboard ULN2003 | 5 V, 4 Eingangspins |
| 2 × roter Linienlaser | 650 nm, 5 mW, Betriebsspannung 3 V, Laserklasse 1 |
| 2 × Transistor (S8050) + Basiswiderstand (1 kΩ) | Schaltet je einen Laser, da ein GPIO-Pin nicht genug Strom liefert |
| Drehteller mit selbst konstruiertem Zahnkranz (Innenverzahnung) | Angetrieben vom Motor über ein Zahnrad |
| Netzteil | Pi 5: USB-C, 5 V / 5 A (bei uns 45 W). Ein schwaches Netzteil lässt Laser und Motor flackern |
| Netzwerkkabel | Direktverbindung Pi ↔ PC |
| Schachbrett zur Kalibrierung | Flach und starr (aufgeklebt auf Holz/Alu). Bei uns **9 × 6 innere Ecken, Feldgröße 24,285 mm**. Vorlage: [OpenCV-Schachbrett](https://github.com/kyle-bersani/opencv-examples/blob/master/CalibrationByChessboard/chessboard-to-print.pdf) |
| PC mit Windows | Für RealityScan und Blender. Die Laser-Pipeline läuft mit Python auch auf anderen Systemen |

### Verkabelung (BCM-Nummerierung = GPIO-Nummer, nicht Pin-Nummer)

| Funktion | GPIO (BCM) | Pin | Ziel |
|---|---|---|---|
| Motor IN1 | GPIO 5 | 29 | ULN2003 IN1 |
| Motor IN2 | GPIO 6 | 31 | ULN2003 IN2 |
| Motor IN3 | GPIO 12 | 32 | ULN2003 IN3 |
| Motor IN4 | GPIO 13 | 33 | ULN2003 IN4 |
| Laser 1 | GPIO 16 | 36 | Basis Transistor 1 (über 1 kΩ), HIGH = Laser an |
| Laser 2 | GPIO 20 | 38 | Basis Transistor 2 (über 1 kΩ), HIGH = Laser an |

Motor (5 V) und Laser (3,3 V, über den Transistor geschaltet) teilen sich mit dem Pi die Masse (GND).

> Die Pins sind in `calib_hardware.py`, `stepmotor_with_new_cam.py`, `stepmotor_two_lasers.py` und `turntable_calibrate.py` jeweils fest eingetragen. Bei Änderungen **alle vier** Dateien anpassen.

### Mechanik

- **`STEPS_PER_REVOLUTION = 15838`**: Halbschritte für **eine volle Umdrehung des Tellers** (Motor ≈ 4076 Halbschritte × Übersetzung Zahnrad/Zahnkranz). Bei anderer Übersetzung neu messen: Markierung auf den Teller, eine Umdrehung fahren, Wert anpassen, bis die Markierung genau wieder am Start steht. Der Wert steht in allen vier Pi-Skripten.
- **Aufbau muss starr sein:** Kamera, Laser und Drehteller dürfen sich nach der Kalibrierung nicht mehr gegeneinander bewegen, sonst stimmt die Kalibrierung nicht mehr.
- Beide Laser so ausrichten, dass ihre Linien senkrecht über das Objekt laufen und von der Kamera aus gut sichtbar sind (seitlich versetzt zur Kamera, damit eine Triangulation möglich ist).
- TODO: Abstände/Winkel unseres Aufbaus eintragen, Foto vom Aufbau einfügen.

---

## Schnellstart

Kurzfassung. Die Details stehen in den folgenden Kapiteln.

1. **Netzwerk:** Pi und PC per Kabel verbinden, feste IPs vergeben (PC `10.0.0.1`, Pi `10.0.0.2`, Netzmaske `255.255.255.0`).
2. **Pi:** Abhängigkeiten installieren, `Raspi_scripts/*` nach `/home/hausmesse/` kopieren.
3. **PC:** Python-Pakete installieren, Ordner `scanner/` anlegen, Windows-Firewall für Port 5050 öffnen.
4. **Kalibrieren** (einmalig, danach nur bei verschobenem Aufbau): Kamera → Laserebenen → Drehachse. Ergebnisse als `.npz` nach `scanner/calibration/`.
5. **Starten:** zuerst `python pc_receiver.py` am PC, dann `python3 raspi_gui.py` am Pi.

---

## Installation Raspberry Pi

Voraussetzung: Raspberry Pi OS (Bookworm oder neuer, mit Desktop), Benutzer **`hausmesse`** (die Pfade in den Skripten erwarten `/home/hausmesse/`).

1. Pakete installieren:
   ```bash
   sudo apt update
   sudo apt install python3-rpi-lgpio python3-picamera2 python3-tk
   ```
   `rpicam-still` ist bei Raspberry Pi OS bereits dabei. Test: `rpicam-still -o test.jpg`
2. Alle Dateien aus `Raspi_scripts/` **direkt** nach `/home/hausmesse/` kopieren (ohne Unterordner, `raspi_gui.py` erwartet die anderen Skripte dort).
3. In `raspi_gui.py` prüfen:
   ```python
   PC_HOST = "10.0.0.1"   # IP des PCs
   PC_PORT = 5050
   ```
4. Starten:
   ```bash
   cd /home/hausmesse
   python3 raspi_gui.py
   ```
5. Für die Kalibrierung: SSH auf dem Pi aktivieren, damit die Kalibrierfotos per SCP zum PC geholt werden können.

---

## Installation PC

### Laserscan + Empfänger (Python)

1. Python 3.10 oder neuer (Open3D unterstützt nicht immer die neueste Version, im Zweifel 3.11 oder 3.12).
2. Pakete:
   ```bash
   pip install numpy opencv-python scipy open3d
   ```
   | Paket | Wofür |
   |---|---|
   | `numpy`, `opencv-python` | Bildverarbeitung, Kalibrierung, Triangulation |
   | `scipy` | Drehachsen-Kalibrierung (`calibrate_turntable_axis.py`) |
   | `open3d` | Mesh-Erzeugung, Vorschau, `merge_scans.py` |
3. Ordner anlegen. **Wichtig:** Die `.npz`-Dateien müssen im Unterordner `calibration/` liegen:
   ```
   scanner/
   ├── pc_receiver.py
   ├── pc_pipeline_two_lasers.py
   ├── scan_to_pointcloud.py
   ├── 05_pointcloud_to_mesh.py
   ├── calibrate_*.py, merge_scans.py
   ├── calibration/
   │   ├── camera_calibration.npz
   │   ├── laser_plane_1.npz
   │   ├── laser_plane_2.npz
   │   └── turntable_axis.npz
   └── scans/                     (wird automatisch angelegt)
   ```
4. Windows-Firewall für den Empfänger öffnen (PowerShell als Administrator):
   ```powershell
   New-NetFirewallRule -DisplayName "3D-Scanner Empfang" -Direction Inbound -Protocol TCP -LocalPort 5050 -Action Allow
   ```

### RealityScan + Blender (nur für „RealityScan“ / „Beides“)

1. **RealityScan** (Epic Games) installieren, bei uns Version 2.2.
2. **Blender** installieren, bei uns Version 5.2.
3. Inhalt von `RealityScan Pipelines/` nach `V:\Hausmesse\PipelineV5\` kopieren (oder anderer Ordner, dann Pfade anpassen).
4. **`export_settings.xml`** in denselben Ordner legen. ⚠ Diese Datei ist **nicht im Repo**. Sie enthält die Export-Einstellungen von RealityScan und wird beim Modell-Export in RealityScan gespeichert. TODO: Datei ins Repo aufnehmen.
5. Pfade oben in `run_pipeline_v5.ps1` anpassen:
   ```powershell
   $BaseDir       = "V:\Hausmesse\PipelineV5"
   $RC_Exe        = "V:\Epic Games\RealityScan_2.2\RealityScan.exe"
   $BlenderExe    = "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
   $BlenderScript = "V:\Hausmesse\PipelineV5\setup_turntable.py"
   $XmlSettings   = "V:\Hausmesse\PipelineV5\export_settings.xml"
   ```
   Das Skript bricht ab, wenn eine dieser Dateien fehlt.
6. In `pc_receiver.py` den Pfad zum PowerShell-Skript eintragen (sonst meldet „RealityScan“ eine Fehlermeldung):
   ```python
   REALITYSCAN_SCRIPT = r"V:\Hausmesse\PipelineV5\run_pipeline_v5.ps1"
   ```

---

## Kalibrierung (nur Laserscan)

Der Laserscan braucht drei Kalibrierungen. Sie müssen **in dieser Reihenfolge** gemacht werden (Laserebene und Drehachse brauchen die Kamerakalibrierung) und **wiederholt werden**, sobald Kamera, Laser oder Teller verschoben wurden.

| # | Was | Warum |
|---|---|---|
| 1 | Kamera | Brennweite, Bildmitte, Linsenverzerrung, damit aus einem Pixel ein Sichtstrahl berechnet werden kann |
| 2 | Laserebene 1 und 2 | Lage der beiden Laserfächer im Raum, damit Sichtstrahl ∩ Laserebene einen 3D-Punkt ergibt |
| 3 | Drehteller-Achse | Lage der Drehachse, damit die Punkte aller Fotos richtig zurückgedreht werden |

> Die Kalibrierung gilt nur für die Auflösung 4608 × 2592. Wird die Auflösung in den Scan-Skripten geändert, muss neu kalibriert werden.

### Fotos aufnehmen (Pi-Display → „Kalibrierung“)

Alle Kalibrier-Seiten zeigen eine Live-Vorschau, damit man sieht, ob das Schachbrett komplett im Bild ist.

**Kamera** (`/home/hausmesse/cameracalibration/`):
- Schachbrett in verschiedenen Positionen, Abständen und Schräglagen vor die Kamera halten, jeweils **FOTO**.
- Mindestens 10, besser 15–25 Fotos. Das Brett muss komplett im Bild und scharf sein.

**Laser 1 / Laser 2** (`/home/hausmesse/lasercalibration1/` bzw. `…2/`, je mit `ohne_laser/` und `mit_laser/`):
Für jede Brettposition:
1. Brett hinstellen, die Laserlinie muss über das Brett laufen.
2. Laser **AUS** → **FOTO** (landet in `ohne_laser/`).
3. Laser **AN** → **FOTO** (landet in `mit_laser/`).
4. Brett zur nächsten Position bewegen (anderer Abstand, andere Neigung).

Die Fotos werden pro Ordner durchnummeriert (`foto_001.jpg`, …). Damit die Paare zusammenpassen, immer *aus → an* einhalten und das Brett zwischen den beiden Fotos nicht bewegen. Mindestens 3 Paare, besser 10+ (wir hatten 13).

**Drehteller** (`/home/hausmesse/turntablecalibration/`):
- Schachbrett fest auf den Teller legen bzw. kleben, ca. 60° schräg zur Kamera, sodass es in allen Fotos sichtbar ist.
- Schrittweite **10°** wählen → **START**. Der Teller fährt automatisch 120° in 13 Schritten.
- Alte Fotos werden dabei nicht gelöscht, sondern in `turntablecalibration_alt_<Zeitstempel>` umbenannt.

### Fotos zum PC holen

Die Kalibrierfotos werden **nicht** automatisch übertragen. Am PC z. B. per SCP:
```powershell
mkdir kalibfotos
scp -r hausmesse@10.0.0.2:/home/hausmesse/cameracalibration     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/lasercalibration1     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/lasercalibration2     kalibfotos\
scp -r hausmesse@10.0.0.2:/home/hausmesse/turntablecalibration  kalibfotos\
```

### Auswerten (im Ordner `scanner/`)

`--cols` / `--rows` = **innere** Ecken des Schachbretts (unseres: 9 × 6), `--square-size` = Feldgröße in mm (24.285).

```powershell
# 1. Kamera
python calibrate_camera_with_pictureerror.py kalibfotos\cameracalibration --cols 9 --rows 6 --square-size 24.285 --out calibration\camera_calibration.npz

# 2. Laserebenen
python calibrate_laser_plane.py --board-dir kalibfotos\lasercalibration1\ohne_laser --laser-dir kalibfotos\lasercalibration1\mit_laser --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --out calibration\laser_plane_1.npz
python calibrate_laser_plane.py --board-dir kalibfotos\lasercalibration2\ohne_laser --laser-dir kalibfotos\lasercalibration2\mit_laser --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --out calibration\laser_plane_2.npz

# 3. Drehachse (--step-degrees = Schrittweite, mit der die Fotos aufgenommen wurden!)
python calibrate_turntable_axis.py --images-dir kalibfotos\turntablecalibration --calib calibration\camera_calibration.npz --cols 9 --rows 6 --square-size 24.285 --step-degrees 10 --out calibration\turntable_axis.npz
```

### Qualität prüfen

| Kalibrierung | Kennzahl | Richtwert | Unser Ergebnis |
|---|---|---|---|
| Kamera | Mittlerer Re-Projection-Error | < 0,5 px sehr gut, < 1 px ok | 0,54 px |
| Laserebene 1 | Mittlerer Abstand der Punkte zur Ebene | möglichst nahe 0 | 0,19 mm (13 Paare) |
| Laserebene 2 | dto. | möglichst nahe 0 | 0,23 mm (13 Paare) |
| Drehachse | Mittlerer Punktfehler | möglichst nahe 0 | Radius 77,8 mm, 13 Bilder |

Die Skripte listen die Fehler **pro Bild** auf und markieren Ausreißer. Diese Bilder aus dem Ordner entfernen und das Skript erneut laufen lassen, das verbessert das Ergebnis oft deutlich.

> Die Werte oben stammen noch aus einer früheren Kalibrierung und sollten nach der nächsten Kalibrierung aktualisiert werden.

---

## Betrieb

### Start (Reihenfolge beachten)

1. **PC:** Empfänger starten und das Fenster offen lassen:
   ```powershell
   cd scanner
   python pc_receiver.py
   ```
   Ausgabe: `Warte auf den Raspberry Pi (Port 5050) ...`
   ⚠ Nicht gleichzeitig `pc_listener.ps1` starten, beide benutzen Port 5050.
2. **Pi:** `python3 raspi_gui.py` (falls nicht per Autostart).

### Bedienung am Display

1. **SCAN START**
2. Scan-Art: **RealityScan**, **Laserscan** oder **Beides**
3. Winkelabstand per Slider (1–10°). Darunter steht, wie viele Fotos entstehen.
4. **LOS** → Fortschrittsbalken: Aufnahme → Senden → „PC berechnet 3D-Modell“
5. „Fertig!“ oder Fehlermeldung → **Neuer Scan**

### Anzahl Fotos

Positionen = 360 ÷ Winkel + 1. RealityScan macht 1 Foto pro Position, Laserscan 2, Beides 3.

| Winkel | RealityScan | Laserscan | Beides |
|---|---|---|---|
| 2° | 181 | 362 | 543 |
| 4° | 91 | 182 | 273 |
| 6° | 61 | 122 | 183 |
| 8° | 46 | 92 | 138 |
| 10° | 37 | 74 | 111 |

Empfehlung: Winkel verwenden, die 360° ohne Rest teilen (siehe [Bekannte Probleme](#bekannte-probleme--offene-punkte)).

### Dauer der Aufnahme (grob geschätzt)

Pro Foto ca. 3 s (die Kamera startet jedes Mal neu), plus 0,5 s Pause und Drehzeit.

| Winkel | RealityScan | Laserscan |
|---|---|---|
| 4° | ~6 min | ~11 min |
| 10° | ~2,5 min | ~4,5 min |

Dazu kommen Übertragung und Berechnung am PC.

### Wo liegen die Ergebnisse?

| Scan-Art | Ordner | Dateien |
|---|---|---|
| Laserscan | `scanner/scans/scan_<Datum_Uhrzeit>/` | `laser1/`, `laser2/`, `pointcloud_laser1.ply`, `pointcloud_laser2.ply`, `pointcloud.ply`, **`model.ply`**, **`model.stl`** |
| RealityScan | `V:\Hausmesse\PipelineV5\Scan_XXX\` | `01_Raw_Images/`, `02_RC_Project/scan_project.rcproj`, `03_Meshes_Intermediate/model_raw.stl` + **`model_final.ply`**, `scan_log.txt` |

Laserscan: Das Modell öffnet sich danach automatisch in einem Open3D-Fenster. RealityScan: Blender öffnet sich und lässt das Modell rotieren.

---

## Konfiguration

| Einstellung | Datei | Variable | Standard |
|---|---|---|---|
| IP / Port des PCs | `raspi_gui.py` | `PC_HOST`, `PC_PORT` | `10.0.0.1`, `5050` |
| Port des Empfängers | `pc_receiver.py` | `PORT` | `5050` |
| Slider-Bereich Winkel | `raspi_gui.py` | `MIN_DEG`, `MAX_DEG`, `DEFAULT_DEG` | 1, 10, 5 |
| Motorgeschwindigkeit | Pi-Skripte | `STEP_DELAY` | 0,0015 s pro Halbschritt |
| Pause vor dem Foto | Pi-Skripte | `SETTLE_TIME` | 0,5 s |
| Wartezeit Laser an | `stepmotor_two_lasers.py` | `LASER_ON_TIME` | 0,3 s |
| Halbschritte pro Tellerumdrehung | Pi-Skripte | `STEPS_PER_REVOLUTION` | 15838 |
| Winkelbereich Drehteller-Kalibrierung | `calib_hardware.py` | `TURNTABLE_TOTAL_DEG` | 120° |
| Pfad RealityScan-Pipeline | `pc_receiver.py` | `REALITYSCAN_SCRIPT` | `None` (muss gesetzt werden) |
| Ergebnis-Fenster Laserscan | `pc_pipeline_two_lasers.py` | `SHOW_RESULT` | `True` |
| Zusatzoptionen Punktwolke | `pc_pipeline_two_lasers.py` | `EXTRA_POINTCLOUD_ARGS` | `["--align-to-z"]` |
| Detailgrad Mesh | `05_pointcloud_to_mesh.py` | `VOXEL_SIZE`, `POISSON_DEPTH` | 0,5 mm, 8 |
| Erkennung rote Laserlinie | `scan_to_pointcloud.py` | `--sat-min`, `--val-min`, `--min-brightness` | 80, 60, 30 |

---

## Funktionsweise

### Raspberry Pi

- **`raspi_gui.py`** startet die Scan-Skripte als Unterprozesse und liest deren Ausgabe mit. Jede Zeile mit `-> Foto` bewegt den Fortschrittsbalken. Der Scan läuft in einem eigenen Thread, damit das Display nicht einfriert.
- **Motor:** Der 28BYJ-48 wird im Halbschrittbetrieb angesteuert (8 Spulenzustände, abwechselnd eine und zwei Spulen an). Nach jeder Drehung werden die Spulen abgeschaltet, damit nichts heiß wird.
- **Kamera:** Die Scan-Skripte nutzen `rpicam-still` mit 2 s Vorlauf (Belichtung, Weißabgleich und Autofokus pendeln sich ein). Der Kalibriermodus nutzt `picamera2`, damit eine Live-Vorschau möglich ist.
- **Laserscan:** Pro Position leuchtet immer nur **ein** Laser (Laser 1 an → Foto → aus, Laser 2 an → Foto → aus), damit sich die Linien eindeutig zuordnen lassen.
- **Dateinamen** wie `scan_007_035.0deg.jpg`: Die dreistellige Nummer sorgt dafür, dass die alphabetische Sortierung der Aufnahmereihenfolge entspricht. Darauf verlässt sich die Auswertung.

### Übertragung Pi → PC

Einfaches eigenes Protokoll über TCP (kein SSH nötig):

1. Eine Zeile JSON: Scan-Art, Winkel, Liste aller Dateien mit Name und Größe in Byte.
2. Danach alle Dateien als Rohdaten direkt hintereinander. Über die bekannte Größe weiß der Empfänger, wo eine Datei endet.
3. Der PC antwortet nach der Berechnung mit `OK` oder `ERR:<Meldung>` (Timeout auf dem Pi: 30 min).

Der Empfänger prüft die Dateinamen, damit nichts außerhalb des Scan-Ordners geschrieben werden kann.

### Laserscan-Auswertung (pro Foto)

1. **Entzerren** mit der Kamerakalibrierung.
2. **Laserlinie finden:** HSV-Farbmaske für Rot, dann pro Bildzeile der helligkeitsgewichtete Schwerpunkt jedes roten Abschnitts (genauer als ein Pixel). Mehrere getrennte Abschnitte in einer Zeile (z. B. Tassenkörper und Henkel) ergeben mehrere Punkte.
3. **Triangulation:** Jeder Linienpunkt ergibt einen Sichtstrahl aus der Kamera. Der Schnittpunkt mit der kalibrierten Laserebene ist der 3D-Punkt auf dem Objekt.
4. **Zurückdrehen:** Foto Nr. *i* wurde bei *i* × Winkel aufgenommen. Die Punkte werden um diesen Winkel um die Drehachse zurückgedreht, so landen alle Fotos im selben Koordinatensystem.
5. Beide Laser-Punktwolken werden zusammengefügt und auf die Z-Achse ausgerichtet (`--align-to-z`).
6. **Mesh:** ausdünnen, Ausreißer entfernen, Normalen nach außen ausrichten, Poisson-Rekonstruktion, schwach gestützte Flächen (unterste 2 % Dichte) entfernen.

### RealityScan-Pipeline

`run_pipeline_v5.ps1` legt einen neuen Ordner `Scan_XXX` an, kopiert die Fotos hinein und ruft RealityScan per Kommandozeile auf (`-addFolder`, `-align`, `-calculateNormalModel`, Export als STL und PLY). Danach startet Blender mit `setup_turntable.py`: Das Modell wird zentriert, Kamera und Licht werden passend zur Modellgröße platziert, und das Modell dreht sich in 250 Frames einmal um sich selbst.

### Zusatzwerkzeug: `merge_scans.py`

Fügt zwei Punktwolken desselben Objekts zusammen, z. B. einmal stehend und einmal liegend gescannt, um auch Ober- und Unterseite zu erfassen. Grobe Ausrichtung über Form-Merkmale (FPFH + RANSAC), feine Ausrichtung per ICP.
```bash
python merge_scans.py scan1.ply scan2.ply --out merged.ply
```

---

## Fehlersuche

| Problem | Mögliche Ursache / Lösung |
|---|---|
| Display: „Fehler: [Errno 111] Connection refused“ / Timeout | `pc_receiver.py` läuft nicht, falsche IP, Kabel, Windows-Firewall (Port 5050) |
| Display: „ERR: RealityScan ist am PC nicht eingerichtet“ | `REALITYSCAN_SCRIPT` in `pc_receiver.py` setzen |
| Laserscan bricht ab, `.npz` nicht gefunden | Kalibrierdateien liegen nicht in `scanner/calibration/` |
| `ModuleNotFoundError: RPi` / GPIO-Fehler auf dem Pi 5 | `sudo apt install python3-rpi-lgpio` |
| Kalibriermodus: „Keine Vorschau: picamera2 fehlt“ | `sudo apt install python3-picamera2`. Fotos gehen trotzdem, nur ohne Vorschau |
| Kamera „busy“ / Foto schlägt fehl | Ein anderes Programm benutzt die Kamera (nur eins gleichzeitig möglich) |
| Laser flackert oder geht aus, wenn der Motor dreht | Netzteil zu schwach oder Laser nicht über Transistor geschaltet |
| Laserscan: kaum oder keine Punkte erkannt | Raum zu hell, Laser zu schwach → `--sat-min` / `--val-min` / `--min-brightness` senken; Kontrolle: Laserfotos ansehen |
| Laserlinie überbelichtet, Punktwolke „verschmiert“ | Kürzere Belichtungszeit hat bei uns die Punktwolke deutlich verbessert (z. B. `--shutter` in `take_photo()` der Scan-Skripte ergänzen) |
| Viele Störpunkte (Boden, Teller, Hintergrund) | Dunkler, matter Hintergrund; in `scan_to_pointcloud.py` `--max-radius` / `--min-height` verwenden |
| Modell gespiegelt oder verdreht | `--invert-rotation` bzw. `--mirror` in `EXTRA_POINTCLOUD_ARGS` (`pc_pipeline_two_lasers.py`) |
| Punktwolke eines Lasers ist gegenüber dem anderen verschoben | Kalibrierung dieses Lasers veraltet oder ungenau → Laserebene neu kalibrieren |
| Modell hat eine Naht / doppelte Kanten | Kalibrierung veraltet (Aufbau verschoben) oder Winkelfehler des Motors (siehe unten) |
| RealityScan erzeugt kein PLY | Alignment fehlgeschlagen: `.rcproj` in RealityScan öffnen und Kamerapositionen prüfen; mehr Fotos (kleinerer Winkel), mehr Struktur/Textur am Objekt |
| Kalibrier-Skript: „Schachbrett nicht erkannt“ | Brett unscharf, abgeschnitten, spiegelt, oder falsche `--cols`/`--rows` (innere Ecken: 9 × 6) |

---

## Bekannte Probleme / offene Punkte

- **Winkelrundung:** Der Motor kann nur ganze Halbschritte fahren (`STEPS_PER_REVOLUTION × Winkel / 360`, gerundet). Die Auswertung rechnet aber mit dem exakten Winkel. Bei Winkeln, die 360° nicht ohne Rest teilen (z. B. 7°), fehlt am Ende ein Stück der Umdrehung, und kleine Rundungsfehler summieren sich über die Fotos. Deshalb Winkel wie 2, 4, 5, 6, 8, 10 verwenden.
- **Letztes Foto:** Bei 360° steht der Teller wieder in der Startposition, das letzte Foto doppelt also das erste.
- **Kalibrierung ist empfindlich:** Wird Kamera, Laser oder Teller auch nur leicht bewegt, muss neu kalibriert werden.
- **Kalibrierfotos** müssen manuell per SCP vom Pi geholt werden.
- **`export_settings.xml`** fehlt im Repo (siehe Installation PC).
- **`REALITYSCAN_SCRIPT`** ist standardmäßig `None` und muss vor dem ersten RealityScan-Lauf gesetzt werden.
- TODO: Autostart der GUI beim Booten einrichten und hier beschreiben.
- TODO: Foto und Maße des Aufbaus ergänzen.
