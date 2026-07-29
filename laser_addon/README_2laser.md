# Erweiterung: Scan mit zwei Lasern (beide rot, nacheinander geschaltet)

Ergänzt den Basis-Workflow (siehe README.md) um einen zweiten Laser zur
Abdeckung von Schattenbereichen. Schritte 1 und 3 (Kamera- und
Achsen-Kalibrierung) bleiben unverändert und werden nur EINMAL durchgeführt.

## Zusätzliche Kalibrierung (Schritt 2, zweimal)

```
python 2_calibrate_laser_plane.py --board_dir ./board_a --laser_dir ./laser_a \
    --cols 9 --rows 6 --square_size 25 --calib camera_calibration.npz \
    --out laser_plane_A.npz

python 2_calibrate_laser_plane.py --board_dir ./board_b --laser_dir ./laser_b \
    --cols 9 --rows 6 --square_size 25 --calib camera_calibration.npz \
    --out laser_plane_B.npz
```

Für Laser A und B jeweils eigene Kalibrierungsfotos aufnehmen (Board-Fotos
können dieselben Positionen sein, die Laser-Fotos müssen mit dem jeweils
richtigen Laser gemacht werden).

## Eigentlicher Scan mit beiden Lasern

Bei jedem Drehwinkel-Schritt ZWEI Fotos machen (Teller steht still):
1. Nur Laser A an -> `scan_laser_a/000.jpg`, `001.jpg`, ...
2. Laser A aus, Laser B an -> `scan_laser_b/000.jpg`, `001.jpg`, ... (gleiche Nummerierung!)

```
python 4_scan_to_pointcloud_dual.py \
    --images_a ./scan_laser_a --images_b ./scan_laser_b \
    --plane_a laser_plane_A.npz --plane_b laser_plane_B.npz \
    --step_deg 5 --calib camera_calibration.npz --axis turntable_axis.npz \
    --out scan_result.ply
```

Mit `--color_by_laser` werden die Punkte je nach Ursprungslaser rötlich bzw.
bläulich eingefärbt gespeichert – praktisch, um in CloudCompare/MeshLab zu
sehen, welcher Laser welchen Bereich abgedeckt hat und wo noch Lücken sind.

## Praktischer Hinweis zur Ansteuerung

Da beide Laser dieselbe Farbe haben, müssen sie nacheinander (nie gleichzeitig)
leuchten. Eine einfache Lösung: beide Laser über ein Relais oder die GPIO-Pins
eines Arduino/Raspberry Pi einzeln ein-/ausschalten, synchron zur
Kameraauslösung und zum jeweiligen Foto-Ordner. Für erste Tests reicht auch
manuelles Ein-/Ausstecken.
