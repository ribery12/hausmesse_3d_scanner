"""
SCHRITT 2: Laserebene kalibrieren
==================================
Bestimmt, wo im Raum (relativ zur Kamera) die vom Laser projizierte Ebene liegt.

VORBEREITUNG:
Du brauchst ein flaches Schachbrettmuster (z.B. auf Pappe/Holz geklebt).
Nimm für JEDE Position folgende ZWEI Fotos (Kamera und Brett dabei NICHT bewegen!):
  1. Foto mit normalem Licht, Laser AUS  -> Ordner "board/"   (z.B. pos01.jpg)
  2. Foto mit Laser AN (Raumlicht kann aus sein)  -> Ordner "laser/"  (gleicher Name: pos01.jpg)

Wiederhole das Ganze für 5-10 verschiedene Positionen/Neigungen des Bretts,
so dass der Laser jeweils sichtbar über das Brett verläuft und die Brettebene
den Bereich abdeckt, den du später scannen willst.

AUSFÜHRUNG:
    python 2_calibrate_laser_plane.py --board_dir ./board --laser_dir ./laser \
        --cols 9 --rows 6 --square_size 25 --calib camera_calibration.npz

ERGEBNIS:
    laser_plane_calibration.npz  (Ebene als Normalenvektor + Punkt, in Kamerakoordinaten)
"""

import cv2
import numpy as np
import glob
import os
import argparse


def load_camera_calib(path):
    data = np.load(path)
    return data["camera_matrix"], data["dist_coeffs"]


def detect_laser_pixels(img, min_brightness=60):
    """
    Findet pro Bildspalte die Zeile mit dem hellsten Rotwert (typische Laserfarbe).
    Gibt Subpixel-genaue (u, v) Koordinaten zurück.
    Passe den Kanal (0=B,1=G,2=R) an deine Laserfarbe an, falls nötig (z.B. grün -> Kanal 1).
    """
    channel = img[:, :, 2].astype(np.float32)  # Rotkanal, bei grünem Laser -> img[:,:,1]
    h, w = channel.shape
    points = []
    for x in range(w):
        col = channel[:, x]
        y_max = int(np.argmax(col))
        if col[y_max] < min_brightness:
            continue
        # Subpixel-Verfeinerung per gewichtetem Schwerpunkt um das Maximum herum
        y0, y1 = max(0, y_max - 3), min(h, y_max + 4)
        window = col[y0:y1]
        ys = np.arange(y0, y1)
        weight_sum = window.sum()
        if weight_sum <= 0:
            continue
        y_sub = float((window * ys).sum() / weight_sum)
        points.append((x, y_sub))
    return np.array(points, dtype=np.float32)


def board_plane_from_image(img_path, camera_matrix, dist_coeffs, cols, rows, square_size):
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

    R, _ = cv2.Rodrigues(rvec)
    normal = R[:, 2]  # Z-Achse des Bretts im Kamerakoordinatensystem
    point_on_plane = tvec.flatten()
    return normal, point_on_plane


def intersect_ray_plane(ray_dir, plane_normal, plane_point):
    denom = np.dot(plane_normal, ray_dir)
    if abs(denom) < 1e-9:
        return None
    t = np.dot(plane_normal, plane_point) / denom
    if t <= 0:
        return None
    return ray_dir * t


def fit_plane(points):
    """Least-squares Ebene durch Punktwolke (SVD)."""
    centroid = points.mean(axis=0)
    centered = points - centroid
    _, _, vh = np.linalg.svd(centered)
    normal = vh[-1]
    return normal / np.linalg.norm(normal), centroid


def main(args):
    camera_matrix, dist_coeffs = load_camera_calib(args.calib)
    inv_K = np.linalg.inv(camera_matrix)

    board_images = sorted(glob.glob(os.path.join(args.board_dir, "*.jpg")) +
                            glob.glob(os.path.join(args.board_dir, "*.png")))

    all_laser_points_3d = []
    used_positions = 0

    for board_path in board_images:
        name = os.path.basename(board_path)
        laser_path = os.path.join(args.laser_dir, name)
        if not os.path.exists(laser_path):
            print(f"  [Übersprungen] Kein passendes Laser-Bild für {name}")
            continue

        plane = board_plane_from_image(
            board_path, camera_matrix, dist_coeffs, args.cols, args.rows, args.square_size
        )
        if plane is None:
            print(f"  [Übersprungen] Schachbrett nicht erkannt in {name}")
            continue
        board_normal, board_point = plane

        laser_img = cv2.imread(laser_path)
        laser_img_undist = cv2.undistort(laser_img, camera_matrix, dist_coeffs)
        pixels = detect_laser_pixels(laser_img_undist, min_brightness=args.min_brightness)

        if len(pixels) < 20:
            print(f"  [Übersprungen] Zu wenige Laserpunkte erkannt in {name} ({len(pixels)})")
            continue

        for u, v in pixels:
            ray_cam = inv_K @ np.array([u, v, 1.0])
            ray_cam = ray_cam / np.linalg.norm(ray_cam)
            pt3d = intersect_ray_plane(ray_cam, board_normal, board_point)
            if pt3d is not None:
                all_laser_points_3d.append(pt3d)

        used_positions += 1
        print(f"  ✓ {name}: {len(pixels)} Laserpunkte verwendet")

    if used_positions < 3:
        raise RuntimeError(
            f"Nur {used_positions} gültige Positionen. Mindestens 3-5 verschiedene "
            "Brett-Positionen/Neigungen nötig, besser 5-10."
        )

    points = np.array(all_laser_points_3d)
    print(f"\nGesamt: {len(points)} 3D-Punkte aus {used_positions} Positionen.")

    normal, point_on_laser_plane = fit_plane(points)

    # Residuen als Qualitätsmaß
    residuals = np.abs((points - point_on_laser_plane) @ normal)
    print(f"Mittlerer Abstand der Punkte zur gefitteten Ebene: {residuals.mean():.3f} mm "
          f"(sollte deutlich unter 1mm liegen)")

    np.savez(args.out, plane_normal=normal, plane_point=point_on_laser_plane)
    print(f"\n✓ Laserebene gespeichert in: {args.out}")
    print(f"  Normalenvektor: {normal}")
    print(f"  Punkt auf Ebene: {point_on_laser_plane}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Laserebenen-Kalibrierung")
    parser.add_argument("--board_dir", required=True, help="Ordner mit Brett-Fotos (Laser aus)")
    parser.add_argument("--laser_dir", required=True, help="Ordner mit Laser-Fotos (gleiche Dateinamen)")
    parser.add_argument("--cols", type=int, default=9)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--square_size", type=float, required=True, help="mm pro Feld")
    parser.add_argument("--calib", default="camera_calibration.npz")
    parser.add_argument("--min_brightness", type=int, default=60,
                         help="Schwellwert für Lasererkennung, ggf. anpassen")
    parser.add_argument("--out", default="laser_plane_calibration.npz")
    args = parser.parse_args()
    main(args)
