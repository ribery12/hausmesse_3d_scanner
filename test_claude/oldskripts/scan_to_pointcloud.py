"""
Verarbeitet eine Serie von Stop-Motion-Fotos (Drehteller in festen
Winkelschritten, ein Foto pro Schritt, Laser an) zu einer einzigen,
zusammengefuehrten 3D-Punktwolke.

Fuer jedes Foto:
1. Entzerren (Linsenverzerrung raus, per Kamerakalibrierung)
2. Rote Laserlinie erkennen (subpixelgenau)
3. Jeden Linienpunkt per Sichtstrahl mit der kalibrierten Laserebene
   schneiden -> 3D-Punkt im Kamerakoordinatensystem
4. Punkt um die kalibrierte Drehteller-Achse zurueckdrehen, um den bekannten
   Winkel dieses Fotos (0 Grad, 5 Grad, 10 Grad, ...) - damit landen alle
   Fotos im selben, objektfesten Koordinatensystem

Voraussetzung: alle drei Kalibrierdateien liegen vor:
    camera_calibration.npz   (aus calibrate_camera.py)
    laser_plane.npz          (aus calibrate_laser_plane.py)
    turntable_axis.npz       (aus calibrate_turntable_axis.py)

Die Fotos muessen in der Aufnahmereihenfolge alphabetisch sortierbar sein
(z.B. scan_001.jpg, scan_002.jpg, ...), das erste Foto = 0 Grad.

Nutzung:
    python scan_to_pointcloud.py \\
        --images-dir scan_fotos \\
        --calib camera_calibration.npz \\
        --plane laser_plane.npz \\
        --axis turntable_axis.npz \\
        --step-degrees 5 \\
        --out scan_final.ply

Falls die Punktwolke verdreht/gespiegelt aussieht, probiere zusaetzlich
--invert-rotation (haengt von der Drehrichtung des Motors relativ zur
berechneten Achsrichtung ab - das Vorzeichen ist bei der Achsen-Kalibrierung
nicht eindeutig bestimmbar).
"""

import argparse
import gc
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


# ---------------------------------------------------------------------------
# Hilfsfunktionen (wie in den vorherigen Skripten)
# ---------------------------------------------------------------------------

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


def undistort_frame(frame: np.ndarray, camera_matrix: np.ndarray,
                     dist_coeffs: np.ndarray) -> np.ndarray:
    return cv2.undistort(frame, camera_matrix, dist_coeffs)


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
    red_channel = bgr_img[:, :, 2].astype(np.float32)
    weighted = np.where(mask > 0, red_channel, 0)
    height, width = mask.shape
    xs = np.arange(width, dtype=np.float32)
    total_weight = weighted.sum(axis=1)
    weighted_sum = weighted @ xs
    valid = total_weight > min_brightness
    x_centroids = np.divide(weighted_sum, total_weight,
                             out=np.full(height, np.nan, dtype=np.float32), where=valid)
    ys = np.nonzero(valid)[0]
    return [(float(x_centroids[y]), int(y)) for y in ys]


def pixel_ray(u: float, v: float, fx: float, fy: float, cx: float, cy: float) -> np.ndarray:
    x = (u - cx) / fx
    y = (v - cy) / fy
    d = np.array([x, y, 1.0], dtype=np.float64)
    return d / np.linalg.norm(d)


def ray_plane_intersection(ray_dir: np.ndarray, plane: np.ndarray) -> np.ndarray | None:
    a, b, c, d = plane
    normal = np.array([a, b, c], dtype=np.float64)
    denom = float(np.dot(normal, ray_dir))
    if abs(denom) < 1e-9:
        return None
    t = -d / denom
    if t <= 0:
        return None
    return ray_dir * t


def rotate_points_around_axis(points: np.ndarray, axis_point: np.ndarray,
                               axis_dir: np.ndarray, angle_rad: float) -> np.ndarray:
    """Rotiert Nx3-Punkte um eine beliebige Achse (Rodrigues-Formel, vektorisiert)."""
    n = axis_dir / np.linalg.norm(axis_dir)
    v = points - axis_point
    cos_a = np.cos(angle_rad)
    sin_a = np.sin(angle_rad)
    term1 = v * cos_a
    term2 = np.cross(n, v) * sin_a
    term3 = np.outer(v @ n, n) * (1 - cos_a)
    rotated = term1 + term2 + term3
    return rotated + axis_point


# ---------------------------------------------------------------------------
# Hauptverarbeitung
# ---------------------------------------------------------------------------

def filter_by_radius_and_height(points: np.ndarray, axis_point: np.ndarray, axis_dir: np.ndarray,
                                 max_radius: float | None, min_height: float | None,
                                 max_height: float | None) -> np.ndarray:
    """
    Verwirft Punkte ausserhalb eines Zylinders um die Drehachse: zu weit
    radial von der Achse entfernt (z.B. Boden/Hintergrund-Ausreisser) oder
    ausserhalb eines erlaubten Hoehenbereichs entlang der Achse (z.B. die
    Telleroberflaeche selbst). Radius/Hoehe sind rotationsinvariant, daher
    kann dieser Filter unabhaengig davon angewendet werden, ob die Punkte
    schon zurueckrotiert wurden oder nicht.
    """
    n = axis_dir / np.linalg.norm(axis_dir)
    relative = points - axis_point
    height = relative @ n
    radial = relative - np.outer(height, n)
    radius = np.linalg.norm(radial, axis=1)

    keep = np.ones(len(points), dtype=bool)
    if max_radius is not None:
        keep &= radius <= max_radius
    if min_height is not None:
        keep &= height >= min_height
    if max_height is not None:
        keep &= height <= max_height

    removed = len(points) - keep.sum()
    if removed > 0:
        print(f"Radius/Hoehen-Filter: {removed} von {len(points)} Punkten entfernt")
    return points[keep]


def save_ply(points: np.ndarray, out_path: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("end_header\n")
        for x, y, z in points:
            f.write(f"{x} {y} {z}\n")
    print(f"Punktwolke gespeichert: {out_path} ({len(points)} Punkte)")


def main():
    parser = argparse.ArgumentParser(description="Stop-Motion-Laserfotos -> zusammengefuehrte Punktwolke")
    parser.add_argument("--images-dir", required=True, help="Ordner mit den Stop-Motion-Fotos (Laser an)")
    parser.add_argument("--calib", required=True, help="Pfad zu camera_calibration.npz")
    parser.add_argument("--plane", required=True, help="Pfad zu laser_plane.npz")
    parser.add_argument("--axis", required=True, help="Pfad zu turntable_axis.npz")
    parser.add_argument("--step-degrees", type=float, required=True,
                         help="Winkelschritt zwischen zwei Fotos (bei dir: 5)")
    parser.add_argument("--invert-rotation", action="store_true",
                         help="Drehrichtung umkehren, falls das Ergebnis verdreht/verzerrt aussieht")
    parser.add_argument("--max-dim", type=int, default=1600,
                         help="Fotos vor der Verarbeitung auf max. diese Kantenlaenge verkleinern (0 = aus)")
    parser.add_argument("--sat-min", type=int, default=80)
    parser.add_argument("--val-min", type=int, default=60)
    parser.add_argument("--min-brightness", type=int, default=30)
    parser.add_argument("--max-radius", type=float, default=None,
                         help="Punkte mit radialem Abstand > diesem Wert von der Drehachse verwerfen "
                              "(gleiche Einheit wie --square-size, z.B. mm). Nuetzlich um Boden/"
                              "Hintergrund-Ausreisser rauszufiltern, die trotz Filterung durchrutschen.")
    parser.add_argument("--min-height", type=float, default=None,
                         help="Punkte mit Hoehe entlang der Achse unterhalb dieses Werts verwerfen "
                              "(z.B. um die Tellerflaeche selbst auszuschliessen)")
    parser.add_argument("--max-height", type=float, default=None,
                         help="Punkte mit Hoehe entlang der Achse oberhalb dieses Werts verwerfen")
    parser.add_argument("--out", default="scan_final.ply")
    args = parser.parse_args()

    calib_data = np.load(args.calib)
    camera_matrix = calib_data["camera_matrix"]
    dist_coeffs = calib_data["dist_coeffs"]

    plane_data = np.load(args.plane)
    plane = plane_data["plane"]

    axis_data = np.load(args.axis)
    axis_point = axis_data["axis_point"]
    axis_dir = axis_data["axis_direction"]

    image_paths = find_images_in_folder(args.images_dir)
    print(f"Gefundene Fotos: {len(image_paths)}")
    if len(image_paths) == 0:
        print("Fehler: Keine Bilder gefunden.", file=sys.stderr)
        sys.exit(1)

    sign = -1.0 if args.invert_rotation else 1.0
    all_points = []

    for i, path in enumerate(image_paths):
        img = cv2.imread(path)
        if img is None:
            print(f"Uebersprungen ({Path(path).name}): Bild konnte nicht geladen werden")
            continue

        if args.max_dim > 0:
            img, cam_matrix = resize_with_scaled_intrinsics(img, camera_matrix, args.max_dim)
        else:
            cam_matrix = camera_matrix

        img = undistort_frame(img, cam_matrix, dist_coeffs)
        fx, fy, cx, cy = cam_matrix[0, 0], cam_matrix[1, 1], cam_matrix[0, 2], cam_matrix[1, 2]

        mask = detect_red_mask(img, sat_min=args.sat_min, val_min=args.val_min)
        line_points = extract_subpixel_line(img, mask, min_brightness=args.min_brightness)

        angle_deg = i * args.step_degrees
        angle_rad = np.radians(angle_deg) * sign

        frame_points = []
        for u, v in line_points:
            ray = pixel_ray(u, v, fx, fy, cx, cy)
            point = ray_plane_intersection(ray, plane)
            if point is not None:
                frame_points.append(point)

        if frame_points:
            frame_points = np.array(frame_points)
            # Um -angle drehen: die Rotation, die der Drehteller bis zu diesem
            # Foto ausgefuehrt hat, wird rueckgaengig gemacht
            rotated = rotate_points_around_axis(frame_points, axis_point, axis_dir, -angle_rad)
            all_points.append(rotated)

        print(f"Foto {i} ({Path(path).name}, {angle_deg:.1f} Grad): "
              f"{len(line_points)} Laserpunkte erkannt")

        del img, mask, line_points
        gc.collect()

    if not all_points:
        print("Fehler: Keine gueltigen Punkte gefunden.", file=sys.stderr)
        sys.exit(1)

    merged = np.vstack(all_points)
    print(f"\nGesamtzahl 3D-Punkte (vor Filterung): {len(merged)}")

    if args.max_radius is not None or args.min_height is not None or args.max_height is not None:
        # Da die Punkte bereits zurueckrotiert sind, aber Radius/Hoehe relativ zur Achse
        # rotationsinvariant sind, kann der Filter direkt auf das Endergebnis angewendet werden.
        merged = filter_by_radius_and_height(merged, axis_point, axis_dir,
                                              args.max_radius, args.min_height, args.max_height)
        print(f"Gesamtzahl 3D-Punkte (nach Filterung): {len(merged)}")

    save_ply(merged, args.out)


if __name__ == "__main__":
    main()
