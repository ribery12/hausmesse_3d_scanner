"""
SCHRITT 3: Drehteller-Achse kalibrieren
=========================================
Bestimmt Position und Richtung der Rotationsachse deines Drehtellers
im Kamerakoordinatensystem. Nötig, um später die Scans aus jeder
Drehwinkel-Position korrekt zu einem gemeinsamen Modell zusammenzusetzen.

VORBEREITUNG:
Lege ein Schachbrettmuster FLACH auf den Drehteller (Laser aus, normales Licht).
Drehe den Teller in gleichmäßigen, bekannten Schritten (z.B. 8 Schritte à 45°,
oder so viele wie du später beim eigentlichen Scan benutzen willst) und
mache bei jedem Schritt EIN Foto. Teller zwischen den Fotos nicht verschieben,
nur drehen.

Speichere die Fotos in einem Ordner, Dateiname sollte die Reihenfolge
widerspiegeln (z.B. 000.jpg, 001.jpg, ... in Aufnahmereihenfolge).

AUSFÜHRUNG:
    python 3_calibrate_turntable_axis.py --images ./axis_images --cols 9 --rows 6 \
        --square_size 25 --calib camera_calibration.npz --step_deg 45

ERGEBNIS:
    turntable_axis.npz  (axis_point, axis_direction in Kamerakoordinaten)
"""

import cv2
import numpy as np
import glob
import os
import argparse


def load_camera_calib(path):
    data = np.load(path)
    return data["camera_matrix"], data["dist_coeffs"]


def board_pose(img_path, camera_matrix, dist_coeffs, cols, rows, square_size):
    img = cv2.imread(img_path)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    found, corners = cv2.findChessboardCorners(gray, (cols, rows))
    if not found:
        return None
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
    corners = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
    objp = np.zeros((rows * cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2)
    objp *= square_size
    ok, rvec, tvec = cv2.solvePnP(objp, corners, camera_matrix, dist_coeffs)
    if not ok:
        return None
    return tvec.flatten()


def fit_circle_3d(points):
    """
    Fittet einen Kreis durch 3D-Punkte, die (näherungsweise) auf einer
    gemeinsamen Ebene liegen. Gibt Kreismittelpunkt und Ebenennormale zurück.
    """
    centroid = points.mean(axis=0)
    centered = points - centroid
    _, _, vh = np.linalg.svd(centered)
    normal = vh[-1]
    normal /= np.linalg.norm(normal)

    # Orthonormalbasis in der Ebene
    arbitrary = np.array([1.0, 0.0, 0.0])
    if abs(np.dot(arbitrary, normal)) > 0.9:
        arbitrary = np.array([0.0, 1.0, 0.0])
    e1 = np.cross(normal, arbitrary)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(normal, e1)

    # Punkte in 2D-Ebenenkoordinaten projizieren
    pts_2d = np.array([[np.dot(p, e1), np.dot(p, e2)] for p in centered])

    # Algebraischer Kreisfit (Kasa-Methode)
    x = pts_2d[:, 0]
    y = pts_2d[:, 1]
    A = np.column_stack([x, y, np.ones_like(x)])
    b = x**2 + y**2
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy = sol[0] / 2, sol[1] / 2
    radius = np.sqrt(sol[2] + cx**2 + cy**2)

    center_3d = centroid + cx * e1 + cy * e2
    return center_3d, normal, radius


def main(args):
    camera_matrix, dist_coeffs = load_camera_calib(args.calib)
    images = sorted(glob.glob(os.path.join(args.images, "*.jpg")) +
                      glob.glob(os.path.join(args.images, "*.png")))

    positions = []
    for path in images:
        t = board_pose(path, camera_matrix, dist_coeffs, args.cols, args.rows, args.square_size)
        if t is None:
            print(f"  [Übersprungen] Schachbrett nicht erkannt in {os.path.basename(path)}")
            continue
        positions.append(t)
        print(f"  ✓ {os.path.basename(path)}: Brett-Position {t}")

    if len(positions) < 4:
        raise RuntimeError(
            f"Nur {len(positions)} gültige Positionen erkannt. Mindestens 4-6 Drehschritte nötig."
        )

    points = np.array(positions)
    center, axis_direction, radius = fit_circle_3d(points)

    # Prüfen ob Achse "nach oben" zeigt (Kamera schaut meist leicht von oben/seitlich
    # auf den Teller) - Vorzeichen ist hier nicht kritisch, wird in Skript 4 konsistent verwendet
    print(f"\nErkannter Kreisradius (Brett-Ursprung zur Achse): {radius:.2f} mm")
    print(f"Achsrichtung: {axis_direction}")
    print(f"Achspunkt (Kreismittelpunkt): {center}")

    np.savez(args.out, axis_point=center, axis_direction=axis_direction)
    print(f"\n✓ Gespeichert in: {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Drehteller-Achsen-Kalibrierung")
    parser.add_argument("--images", required=True)
    parser.add_argument("--cols", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--square_size", type=float, required=True)
    parser.add_argument("--calib", default="camera_calibration.npz")
    parser.add_argument("--step_deg", type=float, required=True,
                         help="Nur zur Info/Konsistenzprüfung, nicht direkt verwendet")
    parser.add_argument("--out", default="turntable_axis.npz")
    args = parser.parse_args()
    main(args)
