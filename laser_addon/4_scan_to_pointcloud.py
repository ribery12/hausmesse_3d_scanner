"""
SCHRITT 4: Scan durchführen -> Punktwolke erzeugen
=====================================================
Nutzt Kamera-Kalibrierung, Laserebene und Drehteller-Achse, um aus einer
Serie von Fotos (Objekt + Laserlinie, in festen Winkelschritten aufgenommen)
eine 3D-Punktwolke zu berechnen.

VORBEREITUNG:
Stelle dein Objekt auf den Drehteller. Mache für N gleichmäßige Drehschritte
(z.B. 72 Schritte à 5°) je ein Foto mit eingeschaltetem Laser, Raumlicht
möglichst aus. Lege die Fotos in einen Ordner, alphabetisch/numerisch in
Aufnahmereihenfolge sortiert (z.B. 000.jpg, 001.jpg, ...).

AUSFÜHRUNG:
    python 4_scan_to_pointcloud.py --images ./scan_images --step_deg 5 \
        --calib camera_calibration.npz --plane laser_plane_calibration.npz \
        --axis turntable_axis.npz --out scan_result.ply

ERGEBNIS:
    scan_result.ply  -> in CloudCompare/MeshLab/Blender öffnen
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
    """rays: (N,3) Richtungsvektoren ab Kameraursprung. Vektorisiert."""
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


def save_ply(path, points):
    with open(path, "w") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("end_header\n")
        for p in points:
            f.write(f"{p[0]:.4f} {p[1]:.4f} {p[2]:.4f}\n")


def main(args):
    cam_data = np.load(args.calib)
    camera_matrix, dist_coeffs = cam_data["camera_matrix"], cam_data["dist_coeffs"]
    inv_K = np.linalg.inv(camera_matrix)

    plane_data = np.load(args.plane)
    plane_normal, plane_point = plane_data["plane_normal"], plane_data["plane_point"]

    axis_data = np.load(args.axis)
    axis_point, axis_dir = axis_data["axis_point"], axis_data["axis_direction"]
    axis_dir = axis_dir / np.linalg.norm(axis_dir)

    images = sorted(glob.glob(os.path.join(args.images, "*.jpg")) +
                      glob.glob(os.path.join(args.images, "*.png")))

    if len(images) == 0:
        raise RuntimeError(f"Keine Bilder gefunden in {args.images}")

    all_points = []
    step_rad = np.radians(args.step_deg)

    for i, path in enumerate(images):
        img = cv2.imread(path)
        img = cv2.undistort(img, camera_matrix, dist_coeffs)

        pixels = detect_laser_pixels(img, min_brightness=args.min_brightness,
                                       channel=args.channel)
        if len(pixels) == 0:
            print(f"  [{i}] {os.path.basename(path)}: keine Laserpunkte gefunden")
            continue

        # Pixel -> Strahlrichtungen im Kamerakoordinatensystem
        homog = np.column_stack([pixels, np.ones(len(pixels))])
        rays = (inv_K @ homog.T).T
        rays /= np.linalg.norm(rays, axis=1, keepdims=True)

        pts_cam = intersect_ray_plane(rays, plane_normal, plane_point)
        if len(pts_cam) == 0:
            continue

        # Rotation dieses Schritts rückgängig machen, um alle Punkte in ein
        # gemeinsames, objektfestes Koordinatensystem zu bringen
        theta = i * step_rad
        R_undo = rodrigues_rotation(axis_dir, -theta)
        pts_obj = (R_undo @ (pts_cam - axis_point).T).T + axis_point

        all_points.append(pts_obj)
        print(f"  [{i}] {os.path.basename(path)}: {len(pts_obj)} Punkte "
              f"(Winkel {np.degrees(theta):.1f}°)")

    if not all_points:
        raise RuntimeError("Keine Punkte erzeugt - Laser-Erkennung/Kalibrierung prüfen.")

    cloud = np.vstack(all_points)
    print(f"\nGesamt: {len(cloud)} Punkte aus {len(images)} Aufnahmen.")

    save_ply(args.out, cloud)
    print(f"✓ Punktwolke gespeichert: {args.out}")
    print("  -> In CloudCompare oder MeshLab öffnen und mit dem Photogrammetrie-Modell ausrichten.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Drehteller-Laserscan zu Punktwolke")
    parser.add_argument("--images", required=True, help="Ordner mit Scan-Fotos, in Reihenfolge")
    parser.add_argument("--step_deg", type=float, required=True,
                         help="Drehwinkel pro Foto in Grad (z.B. 5 bei 72 Fotos für 360°)")
    parser.add_argument("--calib", default="camera_calibration.npz")
    parser.add_argument("--plane", default="laser_plane_calibration.npz")
    parser.add_argument("--axis", default="turntable_axis.npz")
    parser.add_argument("--min_brightness", type=int, default=60)
    parser.add_argument("--channel", type=int, default=2,
                         help="Farbkanal für Lasererkennung: 0=Blau,1=Grün,2=Rot")
    parser.add_argument("--out", default="scan_result.ply")
    args = parser.parse_args()
    main(args)
