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
    """
    Pro Bildzeile wird NICHT einfach ueber alle roten Pixel gemittelt - das
    wuerde bei mehreren getrennten hellen Bereichen (z.B. Tassenkoerper UND
    Henkel, oder Objekt UND ein noch leicht reflektierender Hintergrund)
    einen Punkt genau zwischen beiden erzeugen, der real nicht existiert.

    Stattdessen: pro Zeile werden zusammenhaengende helle Segmente gefunden.
    JEDES Segment, das die Helligkeitsschwelle ueberschreitet, erzeugt einen
    EIGENEN Punkt (z.B. einen fuer den Koerper, einen fuer den Henkel in
    derselben Zeile) - nur zu schwache Segmente (typischerweise Hintergrund-
    Reflexionen) werden verworfen. Das kann pro Zeile auch mehrere Punkte
    liefern (statt wie frueher maximal einen).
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

        for s, e in zip(starts, ends):
            segment_vals = row_vals[s:e]
            weight = float(segment_vals.sum())
            if weight > min_brightness:
                xs = np.arange(s, e, dtype=np.float32)
                centroid = float((xs * segment_vals).sum() / weight)
                points.append((centroid, int(y)))

    return points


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


def mirror_across_axis_plane(points: np.ndarray, axis_point: np.ndarray,
                              axis_dir: np.ndarray) -> np.ndarray:
    """
    Echte Spiegelung (Determinante -1) an einer Ebene, die die Drehachse enthaelt.
    Im Gegensatz zu einer 180-Grad-Rotation um die Achse (die BEIDE Senkrecht-
    Richtungen umkehren wuerde und somit wieder eine reine Rotation waere)
    wird hier NUR EINE der beiden Richtungen senkrecht zur Achse umgekehrt -
    das kehrt die Haendigkeit/Chiralitaet um und behebt ein echtes Spiegelbild-
    Problem (z.B. Henkel auf der falschen Seite, Woelbung invertiert).
    """
    n = axis_dir / np.linalg.norm(axis_dir)
    arbitrary = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u_axis = np.cross(n, arbitrary)
    u_axis /= np.linalg.norm(u_axis)
    v_axis = np.cross(n, u_axis)

    relative = points - axis_point
    h = relative @ n
    u = relative @ u_axis
    v = relative @ v_axis

    mirrored = (np.outer(h, n) + np.outer(u, u_axis) - np.outer(v, v_axis))
    return mirrored + axis_point


def align_axis_to_z(points: np.ndarray, axis_point: np.ndarray, axis_dir: np.ndarray) -> np.ndarray:
    """
    Dreht die gesamte Punktwolke so, dass axis_dir exakt auf (0,0,1) zeigt,
    und verschiebt sie so, dass axis_point im Ursprung liegt. Rein kosmetisch -
    aendert nichts an der relativen Geometrie/Form der Punkte zueinander.
    """
    n = axis_dir / np.linalg.norm(axis_dir)
    target = np.array([0.0, 0.0, 1.0])

    cos_angle = np.dot(n, target)
    if cos_angle > 0.999999:
        R = np.eye(3)  # bereits ausgerichtet
    elif cos_angle < -0.999999:
        # 180 Grad Drehung - beliebige senkrechte Achse waehlen
        arbitrary = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        v = np.cross(n, arbitrary)
        v /= np.linalg.norm(v)
        R = 2 * np.outer(v, v) - np.eye(3)
    else:
        v = np.cross(n, target)
        s = np.linalg.norm(v)
        vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        R = np.eye(3) + vx + vx @ vx * ((1 - cos_angle) / (s ** 2))

    centered = points - axis_point
    return centered @ R.T


def generate_axis_markers(axis_point: np.ndarray, axis_dir: np.ndarray,
                           length: float, step: float = 2.0) -> np.ndarray:
    """Erzeugt eine Reihe von Punkten entlang der Achse, zentriert um axis_point -
    zum visuellen Pruefen, wo genau die kalibrierte Achse im Raum liegt."""
    n = axis_dir / np.linalg.norm(axis_dir)
    offsets = np.arange(-length / 2, length / 2, step)
    return axis_point[None, :] + offsets[:, None] * n[None, :]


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
    parser.add_argument("--mirror", action="store_true",
                         help="Spiegelt die gesamte Punktwolke an einer Ebene durch die Drehachse "
                              "(echte Spiegelung, keine Rotation) - behebt ein seitenverkehrtes/"
                              "'innen-aussen-vertauschtes' Modell, das --invert-rotation nicht loesen kann")
    parser.add_argument("--align-to-z", action="store_true",
                         help="Gesamte Punktwolke am Ende so drehen, dass die Drehteller-Achse "
                              "exakt auf (0,0,1) zeigt, und auf den Achsenpunkt zentrieren "
                              "(rein kosmetisch, aendert nichts an der Objektform)")
    parser.add_argument("--show-axis", action="store_true",
                         help="Schreibt zusaetzlich eine Datei <out>_axis.ply mit Punkten entlang "
                              "der kalibrierten Drehachse (als separate Datei, damit sie sich in "
                              "Blender/MeshLab klar vom eigentlichen Scan unterscheiden laesst)")
    parser.add_argument("--axis-length", type=float, default=400.0,
                         help="Laenge der sichtbaren Achsen-Linie in mm, zentriert um axis_point "
                              "(default: 400)")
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

    if args.mirror:
        merged = mirror_across_axis_plane(merged, axis_point, axis_dir)
        print("Punktwolke an einer Ebene durch die Drehachse gespiegelt (Haendigkeit umgekehrt)")

    if args.align_to_z:
        merged = align_axis_to_z(merged, axis_point, axis_dir)
        print("Punktwolke auf Z-Achse ausgerichtet (Drehteller-Achse = (0,0,1), Ursprung = Achsenpunkt)")

    save_ply(merged, args.out)

    if args.show_axis:
        # Die Achse selbst muss durch dieselben Schritte wie die Punktwolke
        # (Mirror, Align-to-Z) laufen, damit sie im selben Koordinatensystem
        # wie die gespeicherten Punkte angezeigt wird
        display_axis_point = axis_point
        display_axis_dir = axis_dir
        if args.mirror:
            # Ein Punkt AUF der Achse bleibt bei der Spiegelung an einer Ebene,
            # die die Achse enthaelt, unveraendert - axis_point bleibt also gleich.
            pass
        if args.align_to_z:
            display_axis_point = np.array([0.0, 0.0, 0.0])
            display_axis_dir = np.array([0.0, 0.0, 1.0])

        axis_markers = generate_axis_markers(display_axis_point, display_axis_dir, args.axis_length)
        axis_out_path = args.out.rsplit(".", 1)[0] + "_axis.ply"
        save_ply(axis_markers, axis_out_path)
        print(f"Achsen-Visualisierung gespeichert: {axis_out_path} "
              f"({len(axis_markers)} Punkte entlang der Achse, {args.axis_length} mm lang)")
        print("In Blender/MeshLab beide Dateien gemeinsam importieren, um zu pruefen, "
              "ob die Achse zentral durch das gescannte Objekt verlaeuft.")


if __name__ == "__main__":
    main()
