"""
Erzeugt aus einem Video (statisches Objekt, bewegter Linienlaser) eine erste
3D-Punktwolke mittels Laser-Triangulation.

Voraussetzung: Kamera-Intrinsics und die Ebenengleichung des Lasers im
Kamerakoordinatensystem sind bekannt (siehe --help fuer die Parameter).
Falls du diese Werte noch nicht hast: unten im Code liegt ein
UNCALIBRATED-Modus, der stattdessen einen reinen "Vorschau"-Punkte-Stack
(x, y, frame_index) erzeugt - nicht metrisch korrekt, aber gut, um zu pruefen,
ob die Linienerkennung ueber das ganze Video stabil funktioniert, bevor du
Zeit in die Kalibrierung steckst.

Nutzung (unkalibrierte Vorschau):
    python video_to_pointcloud.py video.mp4 --preview --out preview.ply

Nutzung (kalibriert, echte Triangulation):
    python video_to_pointcloud.py video.mp4 \\
        --fx 1400 --fy 1400 --cx 960 --cy 540 \\
        --plane 0.0 0.0 1.0 -500.0 \\
        --out scan.ply
"""

import argparse
import sys

import cv2
import numpy as np


# ---------------------------------------------------------------------------
# Laserlinien-Erkennung (wie im vorherigen Skript)
# ---------------------------------------------------------------------------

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
    points = []
    for y in range(height):
        row = weighted[y]
        total_weight = row.sum()
        if total_weight <= min_brightness:
            continue
        xs = np.arange(width, dtype=np.float32)
        x_centroid = float((xs * row).sum() / total_weight)
        points.append((x_centroid, y))
    return points


# ---------------------------------------------------------------------------
# Triangulation: Bildpunkt (u,v) -> 3D-Punkt auf der Laserebene
# ---------------------------------------------------------------------------

def pixel_ray(u: float, v: float, fx: float, fy: float, cx: float, cy: float) -> np.ndarray:
    """Sichtstrahl-Richtung (Kamerakoordinaten, Kamera im Ursprung, Blick entlang +z)."""
    x = (u - cx) / fx
    y = (v - cy) / fy
    z = 1.0
    d = np.array([x, y, z], dtype=np.float64)
    return d / np.linalg.norm(d)


def ray_plane_intersection(ray_dir: np.ndarray, plane: tuple[float, float, float, float]) -> np.ndarray | None:
    """
    Schnittpunkt des Strahls (Ursprung = Kamera = [0,0,0]) mit der Ebene
    a*x + b*y + c*z + d = 0. Gibt None zurueck, falls der Strahl parallel
    zur Ebene liegt.
    """
    a, b, c, d = plane
    normal = np.array([a, b, c], dtype=np.float64)
    denom = float(np.dot(normal, ray_dir))
    if abs(denom) < 1e-9:
        return None
    t = -d / denom
    if t <= 0:
        return None  # Schnittpunkt liegt hinter der Kamera
    return ray_dir * t


def process_video_calibrated(video_path: str, fx: float, fy: float, cx: float, cy: float,
                              plane: tuple[float, float, float, float],
                              frame_step: int, sat_min: int, val_min: int,
                              min_brightness: int) -> list[tuple[float, float, float]]:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Fehler: Video konnte nicht geoeffnet werden: {video_path}", file=sys.stderr)
        sys.exit(1)

    points_3d = []
    frame_idx = 0
    processed = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx % frame_step == 0:
            mask = detect_red_mask(frame, sat_min=sat_min, val_min=val_min)
            line_points = extract_subpixel_line(frame, mask, min_brightness=min_brightness)
            for u, v in line_points:
                ray = pixel_ray(u, v, fx, fy, cx, cy)
                point = ray_plane_intersection(ray, plane)
                if point is not None:
                    points_3d.append((float(point[0]), float(point[1]), float(point[2])))
            processed += 1
        frame_idx += 1

    cap.release()
    print(f"Verarbeitete Frames: {processed}, Punkte: {len(points_3d)}")
    return points_3d


def process_video_preview(video_path: str, frame_step: int, sat_min: int, val_min: int,
                           min_brightness: int) -> list[tuple[float, float, float]]:
    """
    Unkalibrierter Modus: nutzt (x, frame_index, y) direkt als Pseudo-3D-Koordinaten.
    NICHT metrisch korrekt - nur zur visuellen Kontrolle, ob die Linie ueber
    das Video stabil erkannt wird (z.B. ob der Laser durchgehend sichtbar war).
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print(f"Fehler: Video konnte nicht geoeffnet werden: {video_path}", file=sys.stderr)
        sys.exit(1)

    points_3d = []
    frame_idx = 0
    processed = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_idx % frame_step == 0:
            mask = detect_red_mask(frame, sat_min=sat_min, val_min=val_min)
            line_points = extract_subpixel_line(frame, mask, min_brightness=min_brightness)
            for u, v in line_points:
                # x, y aus dem Bild, z = Frame-Index (als Platzhalter fuer "Zeit"/Laserposition)
                points_3d.append((float(u), float(v), float(frame_idx)))
            processed += 1
        frame_idx += 1

    cap.release()
    print(f"Verarbeitete Frames: {processed}, Punkte: {len(points_3d)}")
    return points_3d


# ---------------------------------------------------------------------------
# PLY-Export
# ---------------------------------------------------------------------------

def save_ply(points: list[tuple[float, float, float]], out_path: str) -> None:
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("ply\n")
        f.write("format ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\n")
        f.write("property float y\n")
        f.write("property float z\n")
        f.write("end_header\n")
        for x, y, z in points:
            f.write(f"{x} {y} {z}\n")
    print(f"Punktwolke gespeichert: {out_path} ({len(points)} Punkte)")


def main():
    parser = argparse.ArgumentParser(description="Video mit bewegtem Laser -> Punktwolke")
    parser.add_argument("video", help="Pfad zum Video")
    parser.add_argument("--frame-step", type=int, default=1,
                         help="Nur jeden n-ten Frame verarbeiten (default: 1 = alle)")
    parser.add_argument("--sat-min", type=int, default=80)
    parser.add_argument("--val-min", type=int, default=60)
    parser.add_argument("--min-brightness", type=int, default=30)
    parser.add_argument("--out", default="pointcloud.ply", help="Ausgabe-PLY-Datei")

    parser.add_argument("--preview", action="store_true",
                         help="Unkalibrierte Vorschau statt echter Triangulation (siehe Docstring oben)")

    parser.add_argument("--fx", type=float, help="Kamera-Intrinsic fx")
    parser.add_argument("--fy", type=float, help="Kamera-Intrinsic fy")
    parser.add_argument("--cx", type=float, help="Kamera-Intrinsic cx (Bildmitte x)")
    parser.add_argument("--cy", type=float, help="Kamera-Intrinsic cy (Bildmitte y)")
    parser.add_argument("--plane", type=float, nargs=4, metavar=("A", "B", "C", "D"),
                         help="Laserebene als a b c d fuer a*x+b*y+c*z+d=0")

    args = parser.parse_args()

    if args.preview:
        points = process_video_preview(args.video, args.frame_step, args.sat_min,
                                        args.val_min, args.min_brightness)
    else:
        missing = [name for name, val in
                   [("--fx", args.fx), ("--fy", args.fy), ("--cx", args.cx),
                    ("--cy", args.cy), ("--plane", args.plane)] if val is None]
        if missing:
            print(f"Fehler: Fuer die kalibrierte Triangulation fehlen: {', '.join(missing)}\n"
                  f"Tipp: nutze --preview fuer eine erste unkalibrierte Kontrolle.", file=sys.stderr)
            sys.exit(1)
        points = process_video_calibrated(args.video, args.fx, args.fy, args.cx, args.cy,
                                           tuple(args.plane), args.frame_step,
                                           args.sat_min, args.val_min, args.min_brightness)

    save_ply(points, args.out)


if __name__ == "__main__":
    main()
