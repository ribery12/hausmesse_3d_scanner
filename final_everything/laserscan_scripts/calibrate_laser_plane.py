"""
Kalibriert die Laserebene (a*x + b*y + c*z + d = 0 im Kamerakoordinatensystem)
anhand von Bildpaaren: pro Position ein Foto OHNE Laser (fuer die Schachbrett-
Pose) und ein Foto MIT Laser (fuer die Linienerkennung), bei unveraenderter
Kamera- und Laserposition.

Ablauf pro Bildpaar:
1. Im "ohne Laser"-Bild die Schachbrett-Ecken finden -> solvePnP -> Pose des
   Bretts im Kamerakoordinatensystem -> Brett-Ebene (bekannt, da wir die
   Brettgeometrie kennen).
2. Im "mit Laser"-Bild die rote Linie erkennen (Pixelkoordinaten).
3. NUR die Laserpunkte behalten, die innerhalb der ins Bild projizierten
   Brettflaeche liegen (Filter gegen mitbeleuchteten Boden/Hintergrund).
4. Fuer jeden verbleibenden Laserpunkt: Sichtstrahl mit der (bekannten)
   Brett-Ebene schneiden -> 3D-Punkt. Dieser Punkt liegt zwangslaeufig auch
   auf der echten Laserebene.
5. Nach allen Bildpaaren: durch alle gesammelten 3D-Punkte eine Ebene fitten
   (Least-Squares/SVD) -> das ist die gesuchte Laserebene.

Voraussetzung: Ordner mit Bildpaaren, gleiche Anzahl Dateien in beiden
Ordnern, alphabetisch sortiert einander zugeordnet (Datei Nr. i im
Board-Ordner gehoert zu Datei Nr. i im Laser-Ordner).

Nutzung:
    python calibrate_laser_plane.py \\
        --board-dir bilder_ohne_laser \\
        --laser-dir bilder_mit_laser \\
        --calib camera_calibration.npz \\
        --cols 7 --rows 5 --square-size 20 \\
        --out laser_plane.npz
"""

import argparse
import gc
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


def resize_with_scaled_intrinsics(img: np.ndarray, camera_matrix: np.ndarray,
                                   max_dim: int) -> tuple[np.ndarray, np.ndarray]:
    """
    Verkleinert das Bild so, dass die groessere Seite max_dim Pixel nicht
    ueberschreitet, und skaliert fx/fy/cx/cy entsprechend mit. Die
    Distortion-Koeffizienten bleiben unveraendert gueltig (sie sind in
    normalisierten, aufloesungsunabhaengigen Koordinaten definiert).
    Deutlich geringerer Speicher-/Rechenaufwand bei hochaufloesenden Fotos.
    """
    height, width = img.shape[:2]
    longest_side = max(height, width)
    if longest_side <= max_dim:
        return img, camera_matrix

    scale = max_dim / longest_side
    new_size = (int(round(width * scale)), int(round(height * scale)))
    resized = cv2.resize(img, new_size, interpolation=cv2.INTER_AREA)

    scaled_matrix = camera_matrix.copy()
    scaled_matrix[0, 0] *= scale  # fx
    scaled_matrix[1, 1] *= scale  # fy
    scaled_matrix[0, 2] *= scale  # cx
    scaled_matrix[1, 2] *= scale  # cy

    return resized, scaled_matrix


# ---------------------------------------------------------------------------
# Hilfsfunktionen: Bilder finden, Laserlinie erkennen (wie in den vorherigen Skripten)
# ---------------------------------------------------------------------------

def find_images_in_folder(folder: str) -> list[str]:
    folder_path = Path(folder)
    if not folder_path.is_dir():
        print(f"Fehler: Kein Ordner gefunden unter: {folder}", file=sys.stderr)
        sys.exit(1)
    return [str(p) for p in sorted(folder_path.iterdir())
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]


def detect_red_mask(bgr_img: np.ndarray, sat_min: int = 80, val_min: int = 60) -> np.ndarray:
    hsv = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2HSV)
    lower_red1 = np.array([0, sat_min, val_min])
    upper_red1 = np.array([10, 255, 255])
    lower_red2 = np.array([170, sat_min, val_min])
    upper_red2 = np.array([180, 255, 255])
    mask1 = cv2.inRange(hsv, lower_red1, upper_red1)
    mask2 = cv2.inRange(hsv, lower_red2, upper_red2)
    mask = cv2.bitwise_or(mask1, mask2)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    return mask


def extract_subpixel_line(bgr_img: np.ndarray, mask: np.ndarray,
                           min_brightness: int = 30) -> list[tuple[float, int]]:
    """
    Pro Bildzeile wird NICHT einfach ueber alle roten Pixel gemittelt - das
    wuerde bei mehreren getrennten hellen Bereichen (z.B. Objekt UND ein noch
    leicht reflektierender Hintergrund/Filz) einen Punkt genau zwischen beiden
    erzeugen, der real nicht existiert.

    Stattdessen: pro Zeile werden zusammenhaengende helle Segmente gefunden,
    und nur das Segment mit der hoechsten Gesamthelligkeit wird verwendet -
    alle anderen (typischerweise schwaechere Reflexionen auf dem Hintergrund)
    werden fuer diese Zeile komplett ignoriert.
    """
    red_channel = bgr_img[:, :, 2].astype(np.float32)
    height, width = mask.shape
    row_has_any = mask.any(axis=1)
    points = []

    for y in np.nonzero(row_has_any)[0]:
        row_mask = mask[y] > 0
        row_vals = red_channel[y]

        diff = np.diff(row_mask.astype(np.int8))
        starts = np.where(diff == 1)[0] + 1
        ends = np.where(diff == -1)[0] + 1
        if row_mask[0]:
            starts = np.r_[0, starts]
        if row_mask[-1]:
            ends = np.r_[ends, width]

        best_weight = 0.0
        best_centroid = None
        for s, e in zip(starts, ends):
            segment_vals = row_vals[s:e]
            weight = float(segment_vals.sum())
            if weight > best_weight:
                xs = np.arange(s, e, dtype=np.float32)
                best_weight = weight
                best_centroid = float((xs * segment_vals).sum() / weight)

        if best_centroid is not None and best_weight > min_brightness:
            points.append((best_centroid, int(y)))

    return points


# ---------------------------------------------------------------------------
# Brett-Pose, Projektion der Brettflaeche, Filterung, Ebenen-Schnitt
# ---------------------------------------------------------------------------

def find_board_pose(gray_img: np.ndarray, objp: np.ndarray, cols: int, rows: int,
                     camera_matrix: np.ndarray, dist_coeffs: np.ndarray
                     ) -> tuple[np.ndarray, np.ndarray] | None:
    """Findet die Schachbrett-Ecken und berechnet die Pose (rvec, tvec) per solvePnP."""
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
    return rvec, tvec


def board_plane_from_pose(rvec: np.ndarray, tvec: np.ndarray) -> tuple[np.ndarray, float]:
    """
    Berechnet Normalenvektor und d der Brett-Ebene im Kamerakoordinatensystem
    aus der solvePnP-Pose. Brett liegt lokal bei z=0, Normalenrichtung = lokale z-Achse.
    """
    R, _ = cv2.Rodrigues(rvec)
    normal = R @ np.array([0.0, 0.0, 1.0])  # lokale z-Achse des Bretts, nach Kamera-Koordinaten gedreht
    t = tvec.flatten()
    d = -float(np.dot(normal, t))
    return normal, d


def project_board_hull(objp_corners: np.ndarray, rvec: np.ndarray, tvec: np.ndarray,
                        camera_matrix: np.ndarray, dist_coeffs: np.ndarray,
                        margin_px: float = 0.0) -> np.ndarray:
    """
    Projiziert die aeusseren Eckpunkte des Schachbrett-Punktrasters ins Bild
    und gibt die konvexe Huelle zurueck (fuer die Innen/Aussen-Filterung der
    Laserpunkte). margin_px vergroessert die Huelle leicht nach aussen, um
    auch den weissen Rand um das Muster mit abzudecken.
    """
    projected, _ = cv2.projectPoints(objp_corners, rvec, tvec, camera_matrix, dist_coeffs)
    pts = projected.reshape(-1, 2).astype(np.float32)
    hull = cv2.convexHull(pts)

    if margin_px > 0:
        center = hull.reshape(-1, 2).mean(axis=0)
        expanded = []
        for p in hull.reshape(-1, 2):
            direction = p - center
            norm = np.linalg.norm(direction)
            if norm > 1e-6:
                p = p + (direction / norm) * margin_px
            expanded.append(p)
        hull = np.array(expanded, dtype=np.float32).reshape(-1, 1, 2)

    return hull


def filter_points_in_hull(points: list[tuple[float, int]], hull: np.ndarray
                           ) -> list[tuple[float, int]]:
    """Behaelt nur Punkte, die innerhalb (oder auf dem Rand) der Huelle liegen."""
    kept = []
    for x, y in points:
        result = cv2.pointPolygonTest(hull, (float(x), float(y)), False)
        if result >= 0:
            kept.append((x, y))
    return kept


def pixel_to_ray(u: float, v: float, camera_matrix: np.ndarray,
                  dist_coeffs: np.ndarray) -> np.ndarray:
    """Sichtstrahl-Richtung fuer einen (verzerrten) Bildpunkt, Verzerrung wird beruecksichtigt."""
    pts = np.array([[[u, v]]], dtype=np.float64)
    undistorted = cv2.undistortPoints(pts, camera_matrix, dist_coeffs)  # normalisierte Koordinaten
    x, y = undistorted[0, 0]
    d = np.array([x, y, 1.0])
    return d / np.linalg.norm(d)


def ray_plane_intersection(ray_dir: np.ndarray, normal: np.ndarray, d: float) -> np.ndarray | None:
    denom = float(np.dot(normal, ray_dir))
    if abs(denom) < 1e-9:
        return None
    t = -d / denom
    if t <= 0:
        return None
    return ray_dir * t


def fit_plane_least_squares(points: np.ndarray) -> tuple[np.ndarray, float]:
    """Fittet eine Ebene a*x+b*y+c*z+d=0 durch eine Punktwolke (SVD)."""
    centroid = points.mean(axis=0)
    centered = points - centroid
    _, _, vh = np.linalg.svd(centered)
    normal = vh[-1]  # kleinste Singulaerrichtung = Ebenennormale
    d = -float(np.dot(normal, centroid))
    return normal, d


# ---------------------------------------------------------------------------
# Hauptverarbeitung
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Laserebene aus Schachbrett-Bildpaaren kalibrieren")
    parser.add_argument("--board-dir", required=True, help="Ordner mit Bildern OHNE Laser")
    parser.add_argument("--laser-dir", required=True, help="Ordner mit Bildern MIT Laser")
    parser.add_argument("--calib", required=True, help="Pfad zu camera_calibration.npz")
    parser.add_argument("--cols", type=int, required=True, help="Innere Eckpunkte pro Zeile")
    parser.add_argument("--rows", type=int, required=True, help="Innere Eckpunkte pro Spalte")
    parser.add_argument("--square-size", type=float, required=True, help="Feldgroesse (z.B. mm)")
    parser.add_argument("--margin-px", type=float, default=15.0,
                         help="Toleranz in Pixeln, um die Brett-Huelle beim Filtern zu vergroessern "
                              "(deckt den weissen Rand mit ab, default: 15)")
    parser.add_argument("--max-dim", type=int, default=1600,
                         help="Bilder werden auf max. diese Kantenlaenge (Pixel) verkleinert, "
                              "bevor sie verarbeitet werden (default: 1600). Verhindert hohen "
                              "RAM-/CPU-Verbrauch bei hochaufloesenden Fotos. 0 = nicht verkleinern.")
    parser.add_argument("--sat-min", type=int, default=80)
    parser.add_argument("--val-min", type=int, default=60)
    parser.add_argument("--min-brightness", type=int, default=30)
    parser.add_argument("--out", default="laser_plane.npz")
    args = parser.parse_args()

    calib_data = np.load(args.calib)
    camera_matrix = calib_data["camera_matrix"]
    dist_coeffs = calib_data["dist_coeffs"]

    board_paths = find_images_in_folder(args.board_dir)
    laser_paths = find_images_in_folder(args.laser_dir)

    if len(board_paths) != len(laser_paths):
        print(f"Warnung: Unterschiedliche Anzahl Bilder "
              f"({len(board_paths)} ohne Laser vs. {len(laser_paths)} mit Laser). "
              f"Es werden nur die ersten {min(len(board_paths), len(laser_paths))} Paare verwendet.")

    num_pairs = min(len(board_paths), len(laser_paths))

    objp = np.zeros((args.rows * args.cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:args.cols, 0:args.rows].T.reshape(-1, 2) * args.square_size

    # Aeusserste vier Eckpunkte des inneren Rasters fuer die Huellen-Projektion
    corner_idx = [0, args.cols - 1, args.cols * args.rows - 1, args.cols * (args.rows - 1)]
    objp_corners = objp[corner_idx].reshape(-1, 1, 3)

    all_points_3d = []
    point_pair_index = []  # merkt sich, aus welchem Bildpaar jeder Punkt stammt
    pair_names = []
    used_pairs = 0

    for i in range(num_pairs):
        board_path = board_paths[i]
        laser_path = laser_paths[i]

        board_img = cv2.imread(board_path)
        laser_img = cv2.imread(laser_path)
        if board_img is None or laser_img is None:
            print(f"Uebersprungen (Paar {i}): Bild konnte nicht geladen werden")
            continue

        if args.max_dim > 0:
            board_img, board_cam_matrix = resize_with_scaled_intrinsics(
                board_img, camera_matrix, args.max_dim)
            laser_img, laser_cam_matrix = resize_with_scaled_intrinsics(
                laser_img, camera_matrix, args.max_dim)
        else:
            board_cam_matrix = camera_matrix
            laser_cam_matrix = camera_matrix

        gray = cv2.cvtColor(board_img, cv2.COLOR_BGR2GRAY)
        pose = find_board_pose(gray, objp, args.cols, args.rows, board_cam_matrix, dist_coeffs)
        if pose is None:
            print(f"Uebersprungen (Paar {i}, {Path(board_path).name}): Schachbrett nicht erkannt")
            del board_img, laser_img, gray
            continue
        rvec, tvec = pose

        normal, d = board_plane_from_pose(rvec, tvec)
        hull = project_board_hull(objp_corners, rvec, tvec, board_cam_matrix, dist_coeffs,
                                   margin_px=args.margin_px)

        mask = detect_red_mask(laser_img, sat_min=args.sat_min, val_min=args.val_min)
        raw_points = extract_subpixel_line(laser_img, mask, min_brightness=args.min_brightness)
        filtered_points = filter_points_in_hull(raw_points, hull)

        discarded = len(raw_points) - len(filtered_points)
        print(f"Paar {i} ({Path(laser_path).name}): {len(raw_points)} Laserpunkte erkannt, "
              f"{discarded} ausserhalb des Bretts verworfen, {len(filtered_points)} verwendet")

        for u, v in filtered_points:
            ray = pixel_to_ray(u, v, laser_cam_matrix, dist_coeffs)
            point_3d = ray_plane_intersection(ray, normal, d)
            if point_3d is not None:
                all_points_3d.append(point_3d)
                pair_names.append(Path(laser_path).name)

        used_pairs += 1

        # Speicher pro Durchlauf explizit freigeben (wichtig bei hochaufloesenden Fotos)
        del board_img, laser_img, gray, mask, raw_points, filtered_points
        gc.collect()

    if used_pairs < 3:
        print(f"\nFehler: Nur {used_pairs} verwertbare Bildpaare - zu wenig fuer einen "
              f"zuverlaessigen Ebenen-Fit (mindestens 3, besser deutlich mehr).", file=sys.stderr)
        sys.exit(1)

    points_array = np.array(all_points_3d)
    print(f"\nVerwendete Bildpaare: {used_pairs}")
    print(f"Gesammelte 3D-Punkte fuer den Ebenen-Fit: {len(points_array)}")

    plane_normal, plane_d = fit_plane_least_squares(points_array)

    # Residuen: Abstand jedes Punkts zur gefitteten Ebene (Qualitaetsmass)
    distances = points_array @ plane_normal + plane_d
    mean_abs_error = float(np.mean(np.abs(distances)))
    max_abs_error = float(np.max(np.abs(distances)))

    a, b, c = plane_normal
    print("\n--- Laserebene ---")
    print(f"a={a:.6f}, b={b:.6f}, c={c:.6f}, d={plane_d:.6f}")
    print(f"Mittlerer Abstand der Punkte zur Ebene: {mean_abs_error:.3f} (gleiche Einheit wie square-size)")
    print(f"Maximaler Abstand: {max_abs_error:.3f}")
    print("  (Richtwert: je naeher an 0, desto besser - grosse Werte deuten auf Ausreisser, "
          "wackelige Kamera/Brett-Positionierung oder einen zu kleinen margin-px hin)")

    # Fehler PRO BILDPAAR aufschluesseln - zeigt, welche Aufnahmen die Kalibrierung
    # am meisten verschlechtern, statt nur den Gesamtdurchschnitt zu kennen
    pair_names_array = np.array(pair_names)
    abs_distances = np.abs(distances)
    unique_pairs = sorted(set(pair_names))
    per_pair_stats = []
    for name in unique_pairs:
        pair_mask = pair_names_array == name
        per_pair_stats.append((name, float(abs_distances[pair_mask].mean()),
                                float(abs_distances[pair_mask].max()), int(pair_mask.sum())))
    per_pair_stats.sort(key=lambda x: x[1], reverse=True)

    print(f"\n--- Fehler pro Bildpaar (schlechteste zuerst) ---")
    for name, mean_e, max_e, n in per_pair_stats:
        marker = "  <-- deutlich ueberdurchschnittlich" if mean_e > 2 * mean_abs_error else ""
        print(f"  {name}: mittel={mean_e:.3f}, max={max_e:.3f}, n={n}{marker}")

    worst_pairs = [name for name, mean_e, _, _ in per_pair_stats if mean_e > 2 * mean_abs_error]
    if worst_pairs:
        print(f"\n{len(worst_pairs)} Bildpaar(e) liegen deutlich ueber dem Durchschnitt - "
              f"probier die Kalibrierung mal OHNE diese Paare (aus den Ordnern entfernen/"
              f"verschieben und neu laufen lassen).")

    np.savez(args.out, plane=np.array([a, b, c, plane_d]),
              mean_abs_error=mean_abs_error, max_abs_error=max_abs_error,
              num_points=len(points_array), num_pairs=used_pairs)
    print(f"\nGespeichert: {args.out}")
    print(f"Nutzung: --plane {a:.6f} {b:.6f} {c:.6f} {plane_d:.6f}")


if __name__ == "__main__":
    main()
