"""
Diagnose-Tool: Verarbeitet EIN einzelnes Laser-Foto und gibt fuer jede Zeile
die erkannte Pixel-Position UND die daraus berechnete 3D-Tiefe (Distanz von
der Kamera) aus. Damit laesst sich direkt pruefen, ob die Triangulation fuer
bekannte Referenzpunkte (z.B. zwei Objekte mit gemessenem Abstand) die
richtige Reihenfolge liefert - naeher = kleinerer Tiefenwert, weiter = groesser.

Nutzung:
    python debug_single_frame.py foto.jpg --calib camera_calibration.npz --plane laser_plane_new.npz
"""

import argparse
import sys

import cv2
import numpy as np


def detect_red_mask(bgr_img, sat_min=80, val_min=60):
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


def extract_subpixel_line(bgr_img, mask, min_brightness=30):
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


def pixel_ray(u, v, fx, fy, cx, cy):
    x = (u - cx) / fx
    y = (v - cy) / fy
    d = np.array([x, y, 1.0], dtype=np.float64)
    return d / np.linalg.norm(d)


def ray_plane_intersection(ray_dir, plane):
    a, b, c, d = plane
    normal = np.array([a, b, c], dtype=np.float64)
    denom = float(np.dot(normal, ray_dir))
    if abs(denom) < 1e-9:
        return None
    t = -d / denom
    if t <= 0:
        return None
    return ray_dir * t


def main():
    parser = argparse.ArgumentParser(description="Einzelbild-Diagnose: Pixel -> 3D-Tiefe")
    parser.add_argument("image", help="Pfad zum Laser-Foto")
    parser.add_argument("--calib", required=True)
    parser.add_argument("--plane", required=True)
    parser.add_argument("--axis", default=None,
                         help="Optional: Pfad zu turntable_axis.npz, um zusaetzlich Hoehe/Radius "
                              "relativ zur Drehachse auszugeben (statt nur Kamera-Distanz)")
    parser.add_argument("--sat-min", type=int, default=80)
    parser.add_argument("--val-min", type=int, default=60)
    parser.add_argument("--min-brightness", type=int, default=30)
    parser.add_argument("--max-dim", type=int, default=1600)
    parser.add_argument("--every-nth-row", type=int, default=10,
                         help="Nur jede n-te Zeile ausgeben, um die Ausgabe kompakt zu halten")
    args = parser.parse_args()

    calib_data = np.load(args.calib)
    camera_matrix = calib_data["camera_matrix"].copy()
    dist_coeffs = calib_data["dist_coeffs"]

    plane_data = np.load(args.plane)
    plane = plane_data["plane"]

    axis_point = axis_dir = None
    if args.axis:
        axis_data = np.load(args.axis)
        axis_point = axis_data["axis_point"]
        axis_dir = axis_data["axis_direction"] / np.linalg.norm(axis_data["axis_direction"])

    img = cv2.imread(args.image)
    if img is None:
        print(f"Fehler: Bild konnte nicht geladen werden: {args.image}", file=sys.stderr)
        sys.exit(1)

    height, width = img.shape[:2]
    if args.max_dim > 0 and max(height, width) > args.max_dim:
        scale = args.max_dim / max(height, width)
        img = cv2.resize(img, (int(width * scale), int(height * scale)), interpolation=cv2.INTER_AREA)
        camera_matrix[0, 0] *= scale
        camera_matrix[1, 1] *= scale
        camera_matrix[0, 2] *= scale
        camera_matrix[1, 2] *= scale

    img = cv2.undistort(img, camera_matrix, dist_coeffs)
    fx, fy, cx, cy = camera_matrix[0, 0], camera_matrix[1, 1], camera_matrix[0, 2], camera_matrix[1, 2]

    mask = detect_red_mask(img, sat_min=args.sat_min, val_min=args.val_min)
    points = extract_subpixel_line(img, mask, min_brightness=args.min_brightness)

    if axis_point is not None:
        print(f"{'Zeile (y)':>10}  {'Pixel-x':>10}  {'3D x':>10}  {'3D y':>10}  {'3D z':>10}  "
              f"{'Kamera-Dist':>12}  {'Achs-Hoehe':>11}  {'Achs-Radius':>12}")
    else:
        print(f"{'Zeile (y)':>10}  {'Pixel-x':>10}  {'3D x':>10}  {'3D y':>10}  {'3D z':>10}  {'Distanz':>10}")

    for i, (u, v) in enumerate(points):
        if i % args.every_nth_row != 0:
            continue
        ray = pixel_ray(u, v, fx, fy, cx, cy)
        point_3d = ray_plane_intersection(ray, plane)
        if point_3d is None:
            continue
        dist = float(np.linalg.norm(point_3d))

        if axis_point is not None:
            relative = point_3d - axis_point
            h = float(np.dot(relative, axis_dir))
            radial_vec = relative - h * axis_dir
            radius = float(np.linalg.norm(radial_vec))
            print(f"{v:>10}  {u:>10.2f}  {point_3d[0]:>10.2f}  {point_3d[1]:>10.2f}  "
                  f"{point_3d[2]:>10.2f}  {dist:>12.2f}  {h:>11.2f}  {radius:>12.2f}")
        else:
            print(f"{v:>10}  {u:>10.2f}  {point_3d[0]:>10.2f}  {point_3d[1]:>10.2f}  "
                  f"{point_3d[2]:>10.2f}  {dist:>10.2f}")


if __name__ == "__main__":
    main()
