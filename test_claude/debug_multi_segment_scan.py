"""
Durchsucht ALLE Fotos eines Scan-Ordners nach Bildzeilen, in denen mehr als
EIN zusammenhaengendes Lasersegment erkannt wurde (z.B. durch eine zweite
Reflexion/Flaeche). Das ist der Hauptverdaechtige dafuer, dass Punkte "an der
falschen Stelle" im fertigen Modell landen: wenn in einer Zeile sowohl die
echte Oberflaeche als auch eine Reflexion erkannt werden, entstehen zwei
3D-Punkte mit stark unterschiedlichem Radius zur Drehachse fuer dieselbe Zeile.

Nutzung:
    python debug_multi_segment_scan.py --images-dir scan_fotos \\
        --calib camera_calibration.npz --plane laser_plane_new.npz --axis turntable_axis_new.npz
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}


def find_images_in_folder(folder):
    folder_path = Path(folder)
    return [str(p) for p in sorted(folder_path.iterdir())
            if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]


def resize_with_scaled_intrinsics(img, camera_matrix, max_dim):
    height, width = img.shape[:2]
    longest_side = max(height, width)
    if longest_side <= max_dim:
        return img, camera_matrix
    scale = max_dim / longest_side
    new_size = (int(round(width * scale)), int(round(height * scale)))
    resized = cv2.resize(img, new_size, interpolation=cv2.INTER_AREA)
    scaled = camera_matrix.copy()
    scaled[0, 0] *= scale
    scaled[1, 1] *= scale
    scaled[0, 2] *= scale
    scaled[1, 2] *= scale
    return resized, scaled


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


def find_multi_segment_rows(bgr_img, mask, min_brightness=30):
    """Gibt pro Zeile die ANZAHL erkannter Segmente zurueck, plus deren Pixel-x-Position."""
    red_channel = bgr_img[:, :, 2].astype(np.float32)
    height, width = mask.shape
    row_has_any = mask.any(axis=1)
    rows_with_segments = {}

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

        segment_centroids = []
        for s, e in zip(starts, ends):
            segment_vals = row_vals[s:e]
            weight = float(segment_vals.sum())
            if weight > min_brightness:
                xs = np.arange(s, e, dtype=np.float32)
                centroid = float((xs * segment_vals).sum() / weight)
                segment_centroids.append(centroid)

        if len(segment_centroids) > 1:
            rows_with_segments[int(y)] = segment_centroids

    return rows_with_segments


def main():
    parser = argparse.ArgumentParser(description="Scan-Ordner nach Mehrfach-Segment-Zeilen durchsuchen")
    parser.add_argument("--images-dir", required=True)
    parser.add_argument("--calib", required=True)
    parser.add_argument("--plane", required=True)
    parser.add_argument("--axis", required=True)
    parser.add_argument("--sat-min", type=int, default=80)
    parser.add_argument("--val-min", type=int, default=60)
    parser.add_argument("--min-brightness", type=int, default=30)
    parser.add_argument("--max-dim", type=int, default=1600)
    args = parser.parse_args()

    calib_data = np.load(args.calib)
    camera_matrix = calib_data["camera_matrix"]
    dist_coeffs = calib_data["dist_coeffs"]
    plane = np.load(args.plane)["plane"]
    axis_data = np.load(args.axis)
    axis_point = axis_data["axis_point"]
    axis_dir = axis_data["axis_direction"] / np.linalg.norm(axis_data["axis_direction"])

    image_paths = find_images_in_folder(args.images_dir)
    print(f"Durchsuche {len(image_paths)} Fotos...\n")

    total_multi_rows = 0
    images_affected = 0

    for path in image_paths:
        img = cv2.imread(path)
        if img is None:
            continue
        if args.max_dim > 0:
            img, cam_matrix = resize_with_scaled_intrinsics(img, camera_matrix, args.max_dim)
        else:
            cam_matrix = camera_matrix
        img = cv2.undistort(img, cam_matrix, dist_coeffs)
        fx, fy, cx, cy = cam_matrix[0, 0], cam_matrix[1, 1], cam_matrix[0, 2], cam_matrix[1, 2]

        mask = detect_red_mask(img, sat_min=args.sat_min, val_min=args.val_min)
        multi_rows = find_multi_segment_rows(img, mask, min_brightness=args.min_brightness)

        if multi_rows:
            images_affected += 1
            total_multi_rows += len(multi_rows)
            print(f"{Path(path).name}: {len(multi_rows)} Zeile(n) mit mehreren Segmenten")

            # Fuer die ersten paar Beispiel-Zeilen: Radius-Unterschied zwischen den Segmenten zeigen
            shown = 0
            for y, xs in multi_rows.items():
                if shown >= 3:
                    break
                radii = []
                for u in xs:
                    ray = pixel_ray(u, y, fx, fy, cx, cy)
                    point = ray_plane_intersection(ray, plane)
                    if point is not None:
                        relative = point - axis_point
                        h = float(np.dot(relative, axis_dir))
                        radial = relative - h * axis_dir
                        radii.append(float(np.linalg.norm(radial)))
                print(f"    Zeile {y}: Pixel-x={['%.1f' % x for x in xs]}, "
                      f"Radien={['%.1f' % r for r in radii]}")
                shown += 1

    print(f"\n--- Zusammenfassung ---")
    print(f"Fotos mit mindestens einer Mehrfach-Segment-Zeile: {images_affected} von {len(image_paths)}")
    print(f"Gesamtzahl betroffener Zeilen: {total_multi_rows}")


if __name__ == "__main__":
    main()
