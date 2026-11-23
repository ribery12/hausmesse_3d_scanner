r"""
Vergleicht die Laserebenen mit der Drehachse - ein schneller Plausibilitaetstest.

Nutzung (im Ordner scanner):
    python check_laser_planes.py calibration\turntable_axis.npz calibration\laser_plane_1.npz calibration\laser_plane_2.npz

Was ausgegeben wird (pro Laser):
  - Abstand der Drehachse zur Laserebene (mm): Zielt der Laser auf die Mitte, ist er klein.
  - Winkel Ebene <-> Drehachse: Steht die Laserlinie senkrecht, liegt die Achsenrichtung
    in der Ebene, der Winkel ist dann ca. 0 Grad.
  - Winkel Ebene <-> Blickrichtung der Kamera: Je kleiner, desto schlechter laesst sich
    die Tiefe bestimmen (unter ca. 15 Grad wird es ungenau).
Vergleiche vor allem die Werte von Laser 1 mit Laser 2: grosse Unterschiede sind verdaechtig.
"""
import sys

import numpy as np

axis = np.load(sys.argv[1])
axis_point = axis["axis_point"]
axis_dir = axis["axis_direction"] / np.linalg.norm(axis["axis_direction"])

for path in sys.argv[2:]:
    a, b, c, d = np.load(path)["plane"]
    length = np.linalg.norm([a, b, c])
    normal, d = np.array([a, b, c]) / length, d / length

    dist_axis = float(normal @ axis_point + d)                       # Abstand Achsenpunkt <-> Ebene
    angle_axis = 90 - np.degrees(np.arccos(min(1, abs(normal @ axis_dir))))   # Achse <-> Ebene
    angle_view = 90 - np.degrees(np.arccos(min(1, abs(normal[2]))))            # Blickrichtung <-> Ebene

    print(f"{path}")
    print(f"  Abstand Drehachse zur Laserebene: {abs(dist_axis):.1f} mm")
    print(f"  Winkel Laserebene <-> Drehachse:  {angle_axis:.1f} Grad (0 = Linie steht senkrecht)")
    print(f"  Winkel Laserebene <-> Blickrichtung der Kamera: {angle_view:.1f} Grad")
