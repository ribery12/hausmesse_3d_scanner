"""
SCHRITT 4 (Version für 2 Laser): Scan mit zwei rot-nacheinander geschalteten Lasern
=====================================================================================
Wie 4_scan_to_pointcloud.py, aber für zwei Laser (z.B. beide rot, nacheinander
angesteuert), um beidseitige Schattenbereiche abzudecken.

VORBEREITUNG:
Für jeden Drehwinkel-Schritt zwei Fotos machen (Teller steht dabei still):
  1. Nur Laser A an -> Foto in Ordner scan_laser_a/  (z.B. 000.jpg, 001.jpg, ...)
  2. Laser A aus, nur Laser B an -> Foto in Ordner scan_laser_b/  (GLEICHE Nummerierung!)

Wichtig: Bild 000.jpg in beiden Ordnern muss zum selben Drehwinkel gehören.

Du brauchst zusätzlich ZWEI Laserebenen-Kalibrierungen (Skript 2 zweimal
durchführen, einmal je Laser-Position):
    python 2_calibrate_laser_plane.py ... --out laser_plane_A.npz
    python 2_calibrate_laser_plane.py ... --out laser_plane_B.npz
(Kamera-Kalibrierung und Drehteller-Achse bleiben für beide Laser gleich,
 die sind ja Eigenschaften von Kamera und Teller, nicht vom Laser.)

AUSFÜHRUNG:
    python 4_scan_to_pointcloud_dual.py \
        --images_a ./scan_laser_a --images_b ./scan_laser_b \
        --plane_a laser_plane_A.npz --plane_b laser_plane_B.npz \
        --step_deg 5 --calib camera_calibration.npz --axis turntable_axis.npz \
        --out scan_result.ply

ERGEBNIS:
    scan_result.ply  (Punkte aus beiden Lasern bereits zusammengeführt)
"""

import cv2
import numpy as np
import glob
import os
import argparse


def detect_laser_pixels(img, min_brightness=60, channel=2):
    ch = img[:, :, channel].astype(np.float32)
    h, w = ch.shape
    points = []
    for x in range(w):
        col = ch[:, x]
        y_max = int(np.argmax(col))
        if col[y_max] < min_brightness:
            continue
        y0, y1 = max(0, y_max - 3), min(h, y_max + 4)
        window = col[y0:y1]
        ys = np.arange(y0, y1)
        s = window.sum()
        if s <= 0:
            continue
        y_sub = float((window * ys).sum() / s)
        points.append((x, y_sub))
    return np.array(points, dtype=np.float32)


def intersect_ray_plane(rays, plane_normal, plane_point):
    denom = rays @ plane_normal
    valid = np.abs(denom) > 1e-9
    t = np.full(len(rays), np.nan)
    t[valid] = (plane_normal @ plane_point) / denom[valid]
    valid &= t > 0
    pts = rays * t[:, None]
    return pts[valid]


def rodrigues_rotation(axis_dir, angle_rad):
    rvec = axis_dir * angle_rad
    R, _ = cv2.Rodrigues(rvec)
    return R


def save_ply(path, points, colors=None):
    with open(path, "w") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        if colors is not None:
            f.write("property uchar red\nproperty uchar green\nproperty uchar blue\n")
        f.write("end_header\n")
        for i, p in enumerate(points):
            line = f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}"
            if colors is not None:
                r, g, b = colors[i]
                line += f" {r} {g} {b}"
            f.write(line + "\n")


def process_laser(images_dir, plane_path, camera_matrix, dist_coeffs, inv_K,
                   axis_point, axis_dir, step_rad, min_brightness, channel, label):
    plane_data = np.load(plane_path)
    plane_normal, plane_point = plane_data["plane_normal"], plane_data["plane_point"]

    images = sorted(glob.glob(os.path.join(images_dir, "*.jpg")) +
                      glob.glob(os.path.join(images_dir, "*.png")))
    if len(images) == 0:
        raise RuntimeError(f"Keine Bilder gefunden in {images_dir}")

    points_all = []
    for i, path in enumerate(images):
        img = cv2.imread(path)
        img = cv2.undistort(img, camera_matrix, dist_coeffs)

        pixels = detect_laser_pixels(img, min_brightness=min_brightness, channel=channel)
        if len(pixels) == 0:
            print(f"  [{label} {i}] {os.path.basename(path)}: keine Laserpunkte gefunden")
            continue

        homog = np.column_stack([pixels, np.ones(len(pixels))])
        rays = (inv_K @ homog.T).T
        rays /= np.linalg.norm(rays, axis=1, keepdims=True)

        pts_cam = intersect_ray_plane(rays, plane_normal, plane_point)
        if len(pts_cam) == 0:
            continue

        theta = i * step_rad
        R_undo = rodrigues_rotation(axis_dir, -theta)
        pts_obj = (R_undo @ (pts_cam - axis_point).T).T + axis_point

        points_all.append(pts_obj)
        print(f"  [{label} {i}] {os.path.basename(path)}: {len(pts_obj)} Punkte "
              f"(Winkel {np.degrees(theta):.1f}°)")

    if not points_all:
        raise RuntimeError(f"Keine Punkte für {label} erzeugt.")
    return np.vstack(points_all)


def main(args):
    cam_data = np.load(args.calib)
    camera_matrix, dist_coeffs = cam_data["camera_matrix"], cam_data["dist_coeffs"]
    inv_K = np.linalg.inv(camera_matrix)

    axis_data = np.load(args.axis)
    axis_point, axis_dir = axis_data["axis_point"], axis_data["axis_direction"]
    axis_dir = axis_dir / np.linalg.norm(axis_dir)

    step_rad = np.radians(args.step_deg)

    print("Verarbeite Laser A ...")
    points_a = process_laser(
        args.images_a, args.plane_a, camera_matrix, dist_coeffs, inv_K,
        axis_point, axis_dir, step_rad, args.min_brightness, args.channel, "A"
    )

    print("\nVerarbeite Laser B ...")
    points_b = process_laser(
        args.images_b, args.plane_b, camera_matrix, dist_coeffs, inv_K,
        axis_point, axis_dir, step_rad, args.min_brightness, args.channel, "B"
    )

    cloud = np.vstack([points_a, points_b])

    # Optional: farblich markieren, welcher Punkt von welchem Laser stammt
    # (hilfreich zum Debuggen der Abdeckung in CloudCompare/MeshLab)
    colors = None
    if args.color_by_laser:
        colors_a = np.tile([255, 80, 80], (len(points_a), 1))   # Laser A -> rötlich markiert
        colors_b = np.tile([80, 160, 255], (len(points_b), 1))  # Laser B -> bläulich markiert
        colors = np.vstack([colors_a, colors_b])

    print(f"\nGesamt: {len(points_a)} Punkte (Laser A) + {len(points_b)} Punkte (Laser B) "
          f"= {len(cloud)} Punkte")

    save_ply(args.out, cloud, colors)
    print(f"✓ Punktwolke gespeichert: {args.out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Drehteller-Laserscan mit 2 Lasern (nacheinander)")
    parser.add_argument("--images_a", required=True, help="Fotoordner Laser A")
    parser.add_argument("--images_b", required=True, help="Fotoordner Laser B (gleiche Nummerierung)")
    parser.add_argument("--plane_a", required=True, help="Laserebene-Kalibrierung Laser A")
    parser.add_argument("--plane_b", required=True, help="Laserebene-Kalibrierung Laser B")
    parser.add_argument("--step_deg", type=float, required=True)
    parser.add_argument("--calib", default="camera_calibration.npz")
    parser.add_argument("--axis", default="turntable_axis.npz")
    parser.add_argument("--min_brightness", type=int, default=60)
    parser.add_argument("--channel", type=int, default=2,
                         help="Farbkanal, bei rotem Laser: 2 (Standard)")
    parser.add_argument("--color_by_laser", action="store_true",
                         help="Punkte je nach Ursprungslaser einfärben (zum Debuggen)")
    parser.add_argument("--out", default="scan_result.ply")
    args = parser.parse_args()
    main(args)
