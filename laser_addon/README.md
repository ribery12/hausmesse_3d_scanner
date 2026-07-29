# Linienlaser-Scanner: Drehteller-Setup

Vier Skripte, die nacheinander ausgeführt werden. Jedes baut auf der Ausgabedatei
des vorherigen auf.

## Hardware-Voraussetzungen für dieses Skript-Set
- Kamera fest montiert, schaut auf den Drehteller
- Linienlaser fest montiert (Winkel zur Kamera versetzt, klassische Triangulation)
- Drehteller mit bekannten, wiederholbaren Winkelschritten (z.B. Schrittmotor)
- Laser sollte eine klar erkennbare, deutlich hellere Linie als die Umgebung erzeugen
  (Raumlicht beim eigentlichen Scan möglichst abdunkeln)

## Ablauf

| Schritt | Skript | Was du brauchst | Ergebnis |
|---|---|---|---|
| 1 | `1_calibrate_camera.py` | 15-20 Fotos eines Schachbretts, Feldgröße in mm | `camera_calibration.npz` |
| 2 | `2_calibrate_laser_plane.py` | Je Position 2 Fotos (Brett normal beleuchtet + mit Laser), 5-10 Positionen | `laser_plane_calibration.npz` |
| 3 | `3_calibrate_turntable_axis.py` | Brett flach auf Teller, 4-8 Fotos bei bekannten Drehschritten | `turntable_axis.npz` |
| 4 | `4_scan_to_pointcloud.py` | Objekt auf Teller, N Fotos mit Laser bei festem Winkelschritt | `scan_result.ply` |

Schritt 1-3 sind einmalige Kalibrierung (nur bei Veränderung von Kamera/Laser/Teller
neu nötig). Schritt 4 führst du für jeden Scan aus.

## Wichtige Anpassungen für deinen Aufbau
- **Laserfarbe**: Standardmäßig wird der Rotkanal ausgewertet (`--channel 2`).
  Bei grünem Laser: `--channel 1` verwenden.
- **Helligkeits-Schwellwert** (`--min_brightness`): Falls zu wenige/zu viele
  Laserpunkte erkannt werden, Wert anpassen (höher = strenger).
- **Schachbrettgröße**: `--cols`/`--rows` sind die INNEREN Eckpunkte, nicht die
  Anzahl der Felder (ein 10x7-Felder-Brett hat 9x6 innere Ecken).

## Danach: Fusion mit dem Photogrammetrie-Modell
1. `scan_result.ply` und das COLMAP-Modell in **CloudCompare** laden
2. Grobe Ausrichtung (falls nötig), dann ICP-Feinregistrierung
3. Export als fusioniertes Modell bzw. Textur-Transfer in MeshLab
4. Weiterverarbeitung/Export nach STL wie gewohnt in Blender
