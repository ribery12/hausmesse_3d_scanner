"""
SCHRITT 1: Kamera-Kalibrierung
================================
Bestimmt die intrinsischen Kameraparameter (Brennweite, optisches Zentrum,
Verzeichnungskoeffizienten) mithilfe eines Schachbrettmusters.

VORBEREITUNG:
- Drucke ein Schachbrettmuster aus (z.B. 9x6 innere Ecken, Feldgröße messen!)
  Kostenlose Muster: https://github.com/opencv/opencv/blob/master/doc/pattern.png
- Mache 15-20 Fotos des Musters aus VERSCHIEDENEN Winkeln und Abständen
  mit der GLEICHEN Kamera/Objektiv-Einstellung, die du auch beim Scannen nutzt
  (Autofokus/Zoom danach NICHT mehr verändern!)
- Lege alle Fotos in einen Ordner, z.B. ./calib_images/

AUSFÜHRUNG:
    python 1_calibrate_camera.py --images ./calib_images --cols 9 --rows 6 --square_size 25

--square_size ist die Kantenlänge EINES Schachbrettfeldes in mm (wichtig ausmessen!)

ERGEBNIS:
    camera_calibration.npz  (enthält camera_matrix und dist_coeffs)
    -> wird von den nächsten Skripten automatisch geladen
"""

import cv2
import numpy as np
import glob
import argparse
import os


def calibrate(images_path, cols, rows, square_size, show=False):
    # Vorbereitung der "Objektpunkte" - die realen 3D-Koordinaten der
    # Schachbrett-Ecken in mm (z=0, da flach)
    objp = np.zeros((rows * cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2)
    objp *= square_size

    objpoints = []  # 3D Punkte in der realen Welt
    imgpoints = []  # 2D Punkte im Bild

    images = sorted(glob.glob(os.path.join(images_path, "*.jpg")) +
                     glob.glob(os.path.join(images_path, "*.png")))

    if len(images) < 5:
        raise RuntimeError(
            f"Nur {len(images)} Bilder gefunden in '{images_path}'. "
            "Mindestens 10-15 Bilder aus verschiedenen Winkeln empfohlen."
        )

    img_shape = None
    used = 0

    for fname in images:
        img = cv2.imread(fname)
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        img_shape = gray.shape[::-1]

        found, corners = cv2.findChessboardCorners(
            gray, (cols, rows),
            cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE
        )

        if found:
            criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
            corners_refined = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)
            objpoints.append(objp)
            imgpoints.append(corners_refined)
            used += 1

            if show:
                vis = img.copy()
                cv2.drawChessboardCorners(vis, (cols, rows), corners_refined, found)
                cv2.imshow("Erkannte Ecken", vis)
                cv2.waitKey(200)
        else:
            print(f"  [Warnung] Schachbrett NICHT erkannt in: {os.path.basename(fname)}")

    if show:
        cv2.destroyAllWindows()

    print(f"\nSchachbrett erfolgreich erkannt in {used}/{len(images)} Bildern.")
    if used < 5:
        raise RuntimeError("Zu wenige gültige Bilder für eine stabile Kalibrierung.")

    ret, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
        objpoints, imgpoints, img_shape, None, None
    )

    # Reprojektionsfehler berechnen (Qualitätsmaß, sollte < 0.5 sein, idealerweise < 0.3)
    total_error = 0
    for i in range(len(objpoints)):
        imgpoints2, _ = cv2.projectPoints(
            objpoints[i], rvecs[i], tvecs[i], camera_matrix, dist_coeffs
        )
        error = cv2.norm(imgpoints[i], imgpoints2, cv2.NORM_L2) / len(imgpoints2)
        total_error += error
    mean_error = total_error / len(objpoints)

    print(f"Mittlerer Reprojektionsfehler: {mean_error:.4f} px "
          f"({'gut' if mean_error < 0.5 else 'eher schlecht - mehr/bessere Bilder aufnehmen'})")
    print(f"\nKamera-Matrix:\n{camera_matrix}")
    print(f"\nVerzeichnungskoeffizienten:\n{dist_coeffs}")

    return camera_matrix, dist_coeffs, mean_error


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kamera-Kalibrierung mit Schachbrettmuster")
    parser.add_argument("--images", required=True, help="Ordner mit Kalibrierungsfotos")
    parser.add_argument("--cols", type=int, default=9, help="Innere Ecken horizontal")
    parser.add_argument("--rows", type=int, default=6, help="Innere Ecken vertikal")
    parser.add_argument("--square_size", type=float, required=True,
                         help="Kantenlänge eines Schachbrettfeldes in mm")
    parser.add_argument("--show", action="store_true", help="Erkannte Ecken visuell anzeigen")
    parser.add_argument("--out", default="camera_calibration.npz")
    args = parser.parse_args()

    camera_matrix, dist_coeffs, error = calibrate(
        args.images, args.cols, args.rows, args.square_size, args.show
    )

    np.savez(args.out, camera_matrix=camera_matrix, dist_coeffs=dist_coeffs)
    print(f"\n✓ Gespeichert in: {args.out}")
