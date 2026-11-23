"""
Version 2 (zwei Laser) von pc_pipeline.py - laeuft auf dem RECHNER.

Macht nacheinander:
    1. scan_to_pointcloud.py fuer Laser 1  -> pointcloud_laser1.ply
    2. scan_to_pointcloud.py fuer Laser 2  -> pointcloud_laser2.ply
    3. beide Punktwolken zu pointcloud.ply zusammenfuegen
    4. 05_pointcloud_to_mesh.py            -> model.ply + model.stl

scan_to_pointcloud.py bleibt UNVERAENDERT - es wird einfach zweimal
aufgerufen, jeweils mit dem Foto-Ordner und der Laserebene des Lasers.

Ordnerstruktur auf dem Rechner:
    scanner/
        pc_pipeline_two_lasers.py
        scan_to_pointcloud.py
        05_pointcloud_to_mesh.py
        calibration/
            camera_calibration.npz
            laser_plane_1.npz        <- Laser 1
            laser_plane_2.npz        <- Laser 2
            turntable_axis.npz
        scans/<scan-ordner>/laser1/...   <- vom Raspi kopiert
        scans/<scan-ordner>/laser2/...

Nutzung:
    python pc_pipeline_two_lasers.py --scan-dir scans/scan_20261105_143000 --step-degrees 5
"""

import argparse
import subprocess
import sys
import open3d as o3d
from pathlib import Path

import numpy as np

BLENDER_EXE = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
BLENDER_SCRIPT = Path(__file__).resolve().parent / "setup_turntable.py"
BASE = Path(__file__).resolve().parent
CALIB = BASE / "calibration"

# --align-to-z ist wichtig: das Mesh-Skript erwartet die Drehachse als Z-Achse!
# Beide Laser bekommen dieselben Optionen, damit ihre Punktwolken im selben
# Koordinatensystem landen und sich sauber zusammenfuegen lassen.
EXTRA_POINTCLOUD_ARGS = ["--align-to-z", "--min-height", "1", "--max-radius","112"]

# Nach dem Mesh das Ergebnis in einem Fenster zeigen? Das Fenster oeffnet sich in
# einem eigenen Prozess, die Pipeline wartet also nicht darauf (der Raspi bekommt sein "OK").
SHOW_RESULT = True



def run(cmd: list, cwd=None) -> None:
    # Alles in Text umwandeln: subprocess mag keine Zahlen (z.B. 5.0) oder Path-Objekte
    # in der Liste, das fuehrt je nach Python-Version zu einem TypeError.
    cmd = [str(c) for c in cmd]
    print(">>", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=cwd)


def load_ply_points(path: Path) -> np.ndarray:
    """Liest die einfache ASCII-.ply aus scan_to_pointcloud.py (Header = 7 Zeilen)."""
    return np.loadtxt(path, skiprows=7)


def save_ply_points(points: np.ndarray, path: Path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write("ply\nformat ascii 1.0\n")
        f.write(f"element vertex {len(points)}\n")
        f.write("property float x\nproperty float y\nproperty float z\n")
        f.write("end_header\n")
        for x, y, z in points:
            f.write(f"{x} {y} {z}\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan-dir", required=True, help="Scan-Ordner (relativ zu BASE)")
    parser.add_argument("--step-degrees", type=float, required=True)
    args = parser.parse_args()

    scan_dir = BASE / args.scan_dir

    # Schritt 1 + 2: pro Laser eine eigene Punktwolke
    plys = []
    for n in (1, 2):
        ply = scan_dir / f"pointcloud_laser{n}.ply"
        run([sys.executable, BASE / "scan_to_pointcloud.py",
             "--images-dir", scan_dir / f"laser{n}",
             "--calib", CALIB / "camera_calibration.npz",
             "--plane", CALIB / f"laser_plane_{n}.npz",
             "--axis", CALIB / "turntable_axis.npz",
             "--step-degrees", args.step_degrees,
             "--out", ply,
             *EXTRA_POINTCLOUD_ARGS])
        if not ply.exists():
            sys.exit(f"Fehler: {ply} wurde nicht erstellt.")
        plys.append(ply)

    # Schritt 3: beide Punktwolken untereinander in eine Liste schreiben
    a = o3d.io.read_point_cloud(str(plys[0]))
    b = o3d.io.read_point_cloud(str(plys[1]))
    b.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=5, max_nn=30))
    a.estimate_normals(o3d.geometry.KDTreeSearchParamHybrid(radius=5, max_nn=30))

    # Suchabstand 3 mm: nur kleine Verschiebungen werden korrigiert
    icp = o3d.pipelines.registration.registration_icp(
        b, a, 3.0, np.eye(4),
        o3d.pipelines.registration.TransformationEstimationPointToPlane())
    print(f"ICP: fitness={icp.fitness:.2f}, Fehler={icp.inlier_rmse:.2f} mm")
    print(icp.transformation[:3, 3], "<- Verschiebung in mm")
    b.transform(icp.transformation)

    merged = np.vstack([np.asarray(a.points), np.asarray(b.points)])

    # Schritt 4: Mesh. Das Mesh-Skript sucht "pointcloud.ply" im aktuellen
    # Ordner - deshalb wird es mit cwd=scan_dir gestartet, dann liegen auch
    # model.ply und model.stl direkt im Scan-Ordner.
    run([sys.executable, BASE / "05_pointcloud_to_mesh.py",
         "--step-degrees", args.step_degrees, "--no-show"], cwd=scan_dir)

    if SHOW_RESULT and (scan_dir / "model.ply").exists():
        subprocess.Popen([BLENDER_EXE, "--python", str(BASE / "setup_turntable.py"),
                            "--", str(scan_dir / "model.ply")])

    print("Pipeline fertig.")


if __name__ == "__main__":
    main()
