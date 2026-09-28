"""
Kalibriert die Rotationsachse des Drehtellers im Kamerakoordinatensystem.

Prinzip: Ein Schachbrett wird STARR auf dem Drehteller montiert (dreht sich
exakt mit) und in mehreren Schritten durch (moeglichst) eine volle Umdrehung
fotografiert. Der Ursprungspunkt des Bretts (aus solvePnP) beschreibt dabei
einen Kreis im Raum - der Mittelpunkt und die Ebene dieses Kreises ergeben
die Rotationsachse:
- Achsrichtung = Normalenvektor der Kreisebene
- Achsposition = Kreismittelpunkt (zurueckprojiziert in 3D)

Die genauen Drehwinkel muessen fuer DIESES Skript nicht bekannt sein - nur
fuer die spaetere Punktwolken-Zusammenfuehrung (dort wird der Winkel pro
Video-Frame benoetigt, das ist ein separater Schritt).

Nutzung:
    python calibrate_turntable_axis.py \\
        --images-dir bretter_auf_dreheller \\
        --calib camera_calibration.npz \\
        --cols 7 --rows 5 --square-size 20 \\
        --out turntable_axis.npz
"""

import argparse
import gc
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


def find_images_in_folder(folder: str) -> list[str]:
    folder_path = Path(folder)
    if not folder_path.is_dir():
        print(f"Fehler: Kein Ordner gefunden unter: {folder}", file=sys.stderr)
        sys.exit(1)
    return [str(p) for p in sorted(folder_path.iterdir())
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]


def resize_with_scaled_intrinsics(img: np.ndarray, camera_matrix: np.ndarray,
                                   max_dim: int) -> tuple[np.ndarray, np.ndarray]:
    height, width = img.shape[:2]
    longest_side = max(height, width)
    if longest_side <= max_dim:
        return img, camera_matrix
    scale = max_dim / longest_side
    new_size = (int(round(width * scale)), int(round(height * scale)))
    resized = cv2.resize(img, new_size, interpolation=cv2.INTER_AREA)
    scaled_matrix = camera_matrix.copy()
    scaled_matrix[0, 0] *= scale
    scaled_matrix[1, 1] *= scale
    scaled_matrix[0, 2] *= scale
    scaled_matrix[1, 2] *= scale
    return resized, scaled_matrix


def find_board_origin(gray_img: np.ndarray, objp: np.ndarray, cols: int, rows: int,
                       camera_matrix: np.ndarray, dist_coeffs: np.ndarray) -> np.ndarray | None:
    """Gibt die Kamera-Koordinaten des Brett-Ursprungs (0,0,0) zurueck, oder None."""
    found, corners = cv2.findChessboardCorners(
        gray_img, (cols, rows),
        flags=cv2.CALIB_CB_ADAPTIVE_THRESH + cv2.CALIB_CB_NORMALIZE_IMAGE
    )
    if not found:
        return None
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.001)
    corners_refined = cv2.cornerSubPix(gray_img, corners, (11, 11), (-1, -1), criteria)
    ok, rvec, tvec = cv2.solvePnP(objp, corners_refined, camera_matrix, dist_coeffs)
    if not ok:
        return None
    return tvec.flatten()  # Kamera-Koordinaten von Brett-Punkt (0,0,0)


def fit_plane(points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Fittet eine Ebene durch die Punkte. Gibt (Normalenvektor, Zentroid) zurueck."""
    centroid = points.mean(axis=0)
    centered = points - centroid
    _, _, vh = np.linalg.svd(centered)
    normal = vh[-1]
    return normal / np.linalg.norm(normal), centroid


def fit_circle_in_plane(points: np.ndarray, normal: np.ndarray, plane_point: np.ndarray
                         ) -> tuple[np.ndarray, float, np.ndarray]:
    """
    Projiziert 3D-Punkte in die Ebene und fittet dort einen Kreis (algebraische
    Kleinste-Quadrate-Methode). Gibt (Mittelpunkt_3D, Radius, u_achse, v_achse) zurueck,
    genauer: (center_3d, radius, residuals).
    """
    # Orthonormale Basis (u, v) innerhalb der Ebene aufbauen
    arbitrary = np.array([1.0, 0.0, 0.0])
    if abs(np.dot(arbitrary, normal)) > 0.9:
        arbitrary = np.array([0.0, 1.0, 0.0])
    u_axis = np.cross(normal, arbitrary)
    u_axis /= np.linalg.norm(u_axis)
    v_axis = np.cross(normal, u_axis)

    relative = points - plane_point
    u_coords = relative @ u_axis
    v_coords = relative @ v_axis

    # Algebraischer Kreis-Fit (Kasa-Methode): x^2+y^2 = 2*cx*x + 2*cy*y + (r^2 - cx^2 - cy^2)
    A = np.column_stack([2 * u_coords, 2 * v_coords, np.ones(len(u_coords))])
    b = u_coords ** 2 + v_coords ** 2
    solution, _, _, _ = np.linalg.lstsq(A, b, rcond=None)
    cx, cy, c_term = solution
    radius = float(np.sqrt(c_term + cx ** 2 + cy ** 2))

    center_3d = plane_point + cx * u_axis + cy * v_axis

    # Residuen: Abstand jedes Punkts vom gefitteten Kreis (in der Ebene)
    dist_from_center = np.sqrt((u_coords - cx) ** 2 + (v_coords - cy) ** 2)
    residuals = np.abs(dist_from_center - radius)

    return center_3d, radius, residuals


def main():
    parser = argparse.ArgumentParser(description="Drehteller-Rotationsachse kalibrieren")
    parser.add_argument("--images-dir", required=True,
                         help="Ordner mit Fotos des Schachbretts auf dem Drehteller (mehrere Winkel)")
    parser.add_argument("--calib", required=True, help="Pfad zu camera_calibration.npz")
    parser.add_argument("--cols", type=int, required=True)
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--square-size", type=float, required=True)
    parser.add_argument("--max-dim", type=int, default=1600,
                         help="Bilder vor der Verarbeitung auf max. diese Kantenlaenge verkleinern (0 = aus)")
    parser.add_argument("--out", default="turntable_axis.npz")
    args = parser.parse_args()

    calib_data = np.load(args.calib)
    camera_matrix = calib_data["camera_matrix"]
    dist_coeffs = calib_data["dist_coeffs"]

    image_paths = find_images_in_folder(args.images_dir)
    if len(image_paths) < 6:
        print(f"Warnung: Nur {len(image_paths)} Bilder gefunden. Fuer eine stabile "
              f"Achsen-Schaetzung sind mindestens 6-8, besser 12+ ueber eine moeglichst "
              f"volle Umdrehung verteilt empfohlen.")

    objp = np.zeros((args.rows * args.cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:args.cols, 0:args.rows].T.reshape(-1, 2) * args.square_size

    origins = []
    for path in image_paths:
        img = cv2.imread(path)
        if img is None:
            print(f"Uebersprungen ({Path(path).name}): Bild konnte nicht geladen werden")
            continue

        if args.max_dim > 0:
            img, scaled_matrix = resize_with_scaled_intrinsics(img, camera_matrix, args.max_dim)
        else:
            scaled_matrix = camera_matrix

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        origin = find_board_origin(gray, objp, args.cols, args.rows, scaled_matrix, dist_coeffs)
        if origin is None:
            print(f"Uebersprungen ({Path(path).name}): Schachbrett nicht erkannt")
        else:
            origins.append(origin)
            print(f"{Path(path).name}: Brett-Ursprung bei {origin}")

        del img, gray
        gc.collect()

    if len(origins) < 6:
        print(f"\nFehler: Nur {len(origins)} verwertbare Bilder - zu wenig fuer eine "
              f"zuverlaessige Achsen-Schaetzung (mindestens 6 benoetigt).", file=sys.stderr)
        sys.exit(1)

    origins_array = np.array(origins)

    plane_normal, plane_centroid = fit_plane(origins_array)
    axis_point, radius, residuals = fit_circle_in_plane(origins_array, plane_normal, plane_centroid)

    plane_residuals = np.abs((origins_array - plane_centroid) @ plane_normal)

    print(f"\n--- Drehteller-Achse ---")
    print(f"Verwendete Bilder: {len(origins)}")
    print(f"Achsrichtung (normiert): {plane_normal}")
    print(f"Achspunkt (3D, Kamerakoordinaten): {axis_point}")
    print(f"Radius des Brett-Ursprungs um die Achse: {radius:.3f}")
    print(f"Mittlere Abweichung von der Kreisebene (Wackel-Indikator): "
          f"{plane_residuals.mean():.3f} (max: {plane_residuals.max():.3f})")
    print(f"Mittlere Abweichung vom Kreisradius: {residuals.mean():.3f} (max: {residuals.max():.3f})")
    print("  (Richtwerte: je naeher an 0, desto besser - deutlich groessere Werte deuten auf "
          "einen wackelnden/nicht ganz starren Aufbau oder Fehler bei der Ecken-Erkennung hin)")

    np.savez(args.out, axis_point=axis_point, axis_direction=plane_normal,
              radius=radius, num_images=len(origins))
    print(f"\nGespeichert: {args.out}")


if __name__ == "__main__":
    main()
