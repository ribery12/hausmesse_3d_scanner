"""
Kamerakalibrierung anhand mehrerer Schachbrett-Fotos.

Ermittelt:
- Kameramatrix (fx, fy, cx, cy)
- Verzerrungskoeffizienten (radiale + tangentiale Distortion)
- Re-Projection-Error (Qualitaetsmass - je naeher an 0, desto besser)

Wichtig: --cols und --rows beziehen sich auf die INNEREN Eckpunkte des
Schachbretts, nicht auf die Anzahl der schwarzen/weissen Felder.
Ein Schachbrett mit 9x6 Feldern hat z.B. 8x5 innere Ecken.

Nutzung:
    python calibrate_camera.py /pfad/zu/bilderordner --cols 7 --rows 5 --square-size 20
    (--square-size in mm; bei dir 2cm -> 20)

Ausgabe:
    camera_calibration.npz  (fuer spaetere Skripte einlesbar)
    Klartext-Ausgabe der Werte im Terminal
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


def find_images_in_folder(folder: str) -> list[str]:
    """Findet alle Bilddateien in einem Ordner (nicht rekursiv, sortiert)."""
    folder_path = Path(folder)
    if not folder_path.is_dir():
        print(f"Fehler: Kein Ordner gefunden unter: {folder}", file=sys.stderr)
        sys.exit(1)

    paths = [
        str(p) for p in sorted(folder_path.iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    ]
    return paths


def calibrate(image_paths: list[str], cols: int, rows: int, square_size: float,
              show_detections: bool = False) -> dict | None:
    # Referenzpunkte des Schachbretts in der Ebene z=0, Einheit = square_size (z.B. mm)
    objp = np.zeros((rows * cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_size

    obj_points = []  # 3D-Punkte in der realen Welt (pro Bild)
    img_points = []  # 2D-Punkte im Bild (pro Bild)
    image_names = []  # Dateinamen, fuer die Pro-Bild-Fehlerausgabe
    image_size = None
    used = 0
    skipped = []

    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)

    for path in image_paths:
        img = cv2.imread(path)
        if img is None:
            skipped.append((path, "konnte nicht geladen werden"))
            continue

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if image_size is None:
            image_size = (gray.shape[1], gray.shape[0])

        found, corners = cv2.findChessboardCorners(
            gray, (cols, rows),
            flags=cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE
        )

        if not found:
            skipped.append((path, "Schachbrett nicht erkannt"))
            continue

        # Subpixel-genaue Eckpunkt-Verfeinerung
        corners_refined = cv2.cornerSubPix(gray, corners, (11, 11), (-1, -1), criteria)

        obj_points.append(objp)
        img_points.append(corners_refined)
        image_names.append(Path(path).name)
        used += 1

        if show_detections:
            vis = img.copy()
            cv2.drawChessboardCorners(vis, (cols, rows), corners_refined, found)
            out_name = f"detected_{used:03d}.jpg"
            cv2.imwrite(out_name, vis)

    print(f"Verwendbare Bilder: {used} von {len(image_paths)}")
    if skipped:
        print(f"Uebersprungen ({len(skipped)}):")
        for path, reason in skipped:
            print(f"  - {path}: {reason}")

    if used < 10:
        print("\nWarnung: Weniger als 10 verwendbare Bilder. Ergebnis kann ungenau sein.",
              file=sys.stderr)
    if used == 0:
        print("Fehler: Kein einziges Bild verwendbar - Kalibrierung nicht moeglich.", file=sys.stderr)
        return None

    ret, camera_matrix, dist_coeffs, rvecs, tvecs = cv2.calibrateCamera(
        obj_points, img_points, image_size, None, None
    )

    # Re-Projection-Error PRO BILD berechnen (zeigt, welche Aufnahmen die
    # Kalibrierung am meisten verschlechtern - hilfreich um gezielt einzelne
    # Fotos auszusortieren oder neu aufzunehmen, statt blind mehr zu machen)
    per_image_errors = []
    total_error = 0.0
    total_points = 0
    for i in range(len(obj_points)):
        projected, _ = cv2.projectPoints(obj_points[i], rvecs[i], tvecs[i],
                                          camera_matrix, dist_coeffs)
        actual = img_points[i].reshape(-1, 2).astype(np.float64)
        predicted = projected.reshape(-1, 2).astype(np.float64)
        diffs = np.linalg.norm(actual - predicted, axis=1)
        image_error = float(diffs.mean())
        per_image_errors.append((image_names[i], image_error))
        total_error += diffs.sum()
        total_points += len(diffs)
    mean_error = total_error / total_points

    return {
        "camera_matrix": camera_matrix,
        "dist_coeffs": dist_coeffs,
        "image_size": image_size,
        "mean_reprojection_error": mean_error,
        "per_image_errors": per_image_errors,
        "used_images": used,
    }


def main():
    parser = argparse.ArgumentParser(description="Kamerakalibrierung mit Schachbrett-Fotos")
    parser.add_argument("folder", help="Ordner mit den Schachbrett-Fotos")
    parser.add_argument("--cols", type=int, required=True,
                         help="Innere Eckpunkte pro Zeile (Spalten des Schachbretts - 1)")
    parser.add_argument("--rows", type=int, required=True,
                         help="Innere Eckpunkte pro Spalte (Zeilen des Schachbretts - 1)")
    parser.add_argument("--square-size", type=float, required=True,
                         help="Kantenlaenge eines Schachbrettfelds (z.B. in mm, bei dir 20 fuer 2cm)")
    parser.add_argument("--out", default="camera_calibration.npz",
                         help="Ausgabedatei fuer die Kalibrierdaten")
    parser.add_argument("--show-detections", action="store_true",
                         help="Speichert pro erkanntem Bild eine Kontrollvisualisierung (detected_XXX.jpg)")
    args = parser.parse_args()

    image_paths = find_images_in_folder(args.folder)

    if not image_paths:
        print(f"Fehler: Keine Bilder in {args.folder} gefunden "
              f"(unterstuetzt: {', '.join(sorted(IMAGE_EXTENSIONS))}).", file=sys.stderr)
        sys.exit(1)

    print(f"Gefundene Bilder: {len(image_paths)}")

    result = calibrate(image_paths, args.cols, args.rows, args.square_size,
                        show_detections=args.show_detections)
    if result is None:
        sys.exit(1)

    cm = result["camera_matrix"]
    dc = result["dist_coeffs"]

    print("\n--- Kalibrierergebnis ---")
    print(f"Bildgroesse: {result['image_size']}")
    print(f"fx = {cm[0, 0]:.3f}")
    print(f"fy = {cm[1, 1]:.3f}")
    print(f"cx = {cm[0, 2]:.3f}")
    print(f"cy = {cm[1, 2]:.3f}")
    print(f"Distortion-Koeffizienten: {dc.flatten()}")
    print(f"Mittlerer Re-Projection-Error: {result['mean_reprojection_error']:.4f} px")
    print("  (Richtwert: < 0.5 px sehr gut, < 1.0 px ok, > 1.0 px -> Aufnahmen pruefen/wiederholen)")

    per_image = sorted(result["per_image_errors"], key=lambda x: x[1], reverse=True)
    threshold = 2 * result["mean_reprojection_error"]
    worst = [(name, err) for name, err in per_image if err > threshold]

    print(f"\n--- Fehler pro Bild (schlechteste zuerst) ---")
    for name, err in per_image:
        marker = "  <-- deutlich ueberdurchschnittlich" if err > threshold else ""
        print(f"  {name}: {err:.4f} px{marker}")

    if worst:
        print(f"\n{len(worst)} Bild(er) liegen deutlich ueber dem Durchschnitt - "
              f"probier die Kalibrierung mal OHNE diese Bilder (einfach aus dem Ordner "
              f"entfernen/verschieben und neu laufen lassen), das verbessert oft den "
              f"Gesamtfehler spuerbar.")

    np.savez(args.out,
              camera_matrix=cm,
              dist_coeffs=dc,
              image_size=result["image_size"],
              mean_reprojection_error=result["mean_reprojection_error"])
    print(f"\nGespeichert: {args.out}")
    print("Nutzung in anderen Skripten: fx=data['camera_matrix'][0,0], usw. "
          "(np.load('camera_calibration.npz'))")


if __name__ == "__main__":
    main()
