"""
Punktwolke -> Mesh (Dreiecksnetz)

Ablauf:
  1. Punktwolke laden
  2. Aufräumen (ausdünnen, Ausreißer entfernen)
  3. Normalen berechnen und nach außen ausrichten
  4. Oberfläche mit Poisson berechnen
  5. Speichern (.ply und .stl) und anzeigen

Benötigt: pip install open3d
"""

import argparse
import time

import numpy as np
import open3d as o3d
from pathlib import Path
import subprocess

BLENDER_EXE = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
BLENDER_SCRIPT = Path(__file__).resolve().parent / "setup_turntable.py"
# ---------------------------------------------------------------------------
# Einstellungen
# ---------------------------------------------------------------------------

INPUT_FILE = "pointcloud.ply"    # Punktwolke aus deinem Scan-Skript
OUTPUT_PLY = "model.ply"
OUTPUT_STL = "model.stl"

ANGLE_STEP_DEG = 5               # Winkelabstand der Fotos (wird von --step-degrees überschrieben)
VOXEL_SIZE = 0.5                 # mm; größer = schneller, aber weniger Details
POISSON_DEPTH = 8                # 7-8 bei großen Lücken, 9-10 bei vielen Details
CUT_WEAK_PARTS = 0.02            # die schwächsten 2 % des Netzes abschneiden
SMOOTH_ITERATIONS = 10           # Glättung des fertigen Netzes (0 = aus, 20-30 = stark)
KEEP_LARGEST_ONLY = True         # schwebende Inseln (z. B. Marker auf dem Teller) entfernen
SHOW_RESULT = True               # Ergebnis im Fenster anzeigen (--no-show schaltet es aus)

# Optionen von der Kommandozeile (die Pipeline ruft das Skript so auf).
# parse_known_args: unbekannte Angaben werden einfach ignoriert.
_parser = argparse.ArgumentParser()
_parser.add_argument("--step-degrees", type=float, default=ANGLE_STEP_DEG)
_parser.add_argument("--no-show", action="store_true")
_parser.add_argument("--smooth", type=int, default=SMOOTH_ITERATIONS,
                     help="Glättungs-Durchgänge am fertigen Netz (0 = aus)")
_parser.add_argument("--depth", type=int, default=POISSON_DEPTH,
                     help="Poisson-Tiefe: kleiner = glatter, größer = detailreicher")
_args, _ = _parser.parse_known_args()
ANGLE_STEP_DEG = _args.step_degrees
SMOOTH_ITERATIONS = _args.smooth
POISSON_DEPTH = _args.depth
if _args.no_show:
    SHOW_RESULT = False


# ---------------------------------------------------------------------------
# Hilfsfunktion zum Zeit messen
# ---------------------------------------------------------------------------

t_start = time.time()
t_step = time.time()


def lap(name):
    """Gibt aus, wie lange der letzte Schritt gedauert hat."""
    global t_step
    now = time.time()
    print(f"  {name}: {now - t_step:.1f} s")
    t_step = now


# ---------------------------------------------------------------------------
# 1. Punktwolke laden
# ---------------------------------------------------------------------------

pcd = o3d.io.read_point_cloud(INPUT_FILE)
print(f"Geladen: {len(pcd.points)} Punkte")
lap("Laden")

# ---------------------------------------------------------------------------
# 2. Aufräumen
# ---------------------------------------------------------------------------

# Pro Würfel der Kantenlänge VOXEL_SIZE bleibt nur ein Punkt übrig
pcd = pcd.voxel_down_sample(voxel_size=VOXEL_SIZE)

# Punkte entfernen, die weit weg von ihren 20 nächsten Nachbarn liegen
pcd, _ = pcd.remove_statistical_outlier(nb_neighbors=20, std_ratio=2.0)

# Schwebende Inseln entfernen: nur die größte zusammenhängende Punktgruppe bleibt.
# Zwei Punkte gelten als verbunden, wenn sie näher als EPS beieinander liegen.
# EPS = doppelter Abstand zweier Laserlinien (damit die Linien der Tasse
# zusammenhängen, die Marker auf dem Teller aber getrennt bleiben).
if KEEP_LARGEST_ONLY and len(pcd.points) > 0:
    radien = np.linalg.norm(np.asarray(pcd.points)[:, :2], axis=1)
    eps = max(3.0, 2 * np.percentile(radien, 75) * np.radians(ANGLE_STEP_DEG))
    labels = np.array(pcd.cluster_dbscan(eps=eps, min_points=10))
    if labels.size and labels.max() >= 0:
        groesste = np.argmax(np.bincount(labels[labels >= 0]))
        pcd = pcd.select_by_index(np.where(labels == groesste)[0])
        print(f"Nur größte Punktgruppe behalten (eps={eps:.1f} mm): {len(pcd.points)} Punkte")

print(f"Nach Aufräumen: {len(pcd.points)} Punkte")
lap("Aufräumen")

# ---------------------------------------------------------------------------
# 3. Normalen berechnen
# ---------------------------------------------------------------------------

pts = np.asarray(pcd.points)

# Größter Abstand eines Punkts zur Drehachse (Z-Achse), Z wird ignoriert
max_radius = np.max(np.linalg.norm(pts[:, :2], axis=1))

# Lücke zwischen zwei Laserlinien am äußersten Rand: Radius * Winkel (im Bogenmaß)
luecke = max_radius * np.radians(ANGLE_STEP_DEG)
print(f"Größte Lücke zwischen zwei Linien: {luecke:.1f} mm")

# Suchradius = 2x Lücke, damit jeder Punkt auch die Nachbarlinien sieht
pcd.estimate_normals(
    search_param=o3d.geometry.KDTreeSearchParamHybrid(radius=2 * luecke, max_nn=50)
)

# Normalen nach außen ausrichten (weg von der Drehachse).
# Das geht in Millisekunden, die Alternative orient_normals_consistent_tangent_plane
# braucht bei 100k Punkten oft 5-30 s.
normals = np.asarray(pcd.normals)
radial = pts.copy()
radial[:, 2] = 0                                   # Richtung von der Achse weg

ist_flach = np.abs(normals[:, 2]) > 0.7            # Normale zeigt überwiegend hoch/runter
flip_flach = normals[:, 2] < 0                     # flach: soll nach oben zeigen
flip_seite = np.sum(normals * radial, axis=1) < 0  # Wand: soll von der Achse weg zeigen

falsch = np.where(ist_flach, flip_flach, flip_seite)
normals[falsch] *= -1
pcd.normals = o3d.utility.Vector3dVector(normals)

# ---------------------------------------------------------------------------
# 4. Oberfläche berechnen (Poisson)
# ---------------------------------------------------------------------------

mesh, densities = o3d.geometry.TriangleMesh.create_from_point_cloud_poisson(
    pcd, depth=POISSON_DEPTH
)
lap("Poisson")

# Poisson erfindet auch Flächen, wo keine Punkte waren (z. B. unten am Objekt).
# Die Dichte sagt, wie gut ein Bereich durch echte Punkte gestützt ist.
densities = np.asarray(densities)
mesh.remove_vertices_by_mask(densities < np.quantile(densities, CUT_WEAK_PARTS))

# Kleine losgelöste Netzstücke (weniger als 5 % vom größten) entfernen
tri_id, tri_count, _ = mesh.cluster_connected_triangles()
tri_id, tri_count = np.asarray(tri_id), np.asarray(tri_count)
if len(tri_count) > 1:
    mesh.remove_triangles_by_mask(tri_count[tri_id] < 0.05 * tri_count.max())
    mesh.remove_unreferenced_vertices()

# Glätten (Taubin: glättet, ohne dass das Modell dabei schrumpft)
if SMOOTH_ITERATIONS > 0:
    mesh = mesh.filter_smooth_taubin(number_of_iterations=SMOOTH_ITERATIONS)
mesh.compute_vertex_normals()
# 1) Alles abschneiden, was ausserhalb der Punktwolke liegt (Poisson blaeht gern auf)
box = pcd.get_axis_aligned_bounding_box()
mesh = mesh.crop(box)

# 2) Nur das groesste zusammenhaengende Stueck behalten, kleine Inseln/Lappen fliegen raus
labels, counts, _ = mesh.cluster_connected_triangles()
labels, counts = np.asarray(labels), np.asarray(counts)
mesh.remove_triangles_by_mask(labels != counts.argmax())
mesh.remove_unreferenced_vertices()
lap("Nacharbeiten")

# ---------------------------------------------------------------------------
# 5. Speichern und anzeigen
# ---------------------------------------------------------------------------

o3d.io.write_triangle_mesh(OUTPUT_PLY, mesh)
o3d.io.write_triangle_mesh(OUTPUT_STL, mesh)
print(f"Gespeichert: {OUTPUT_PLY}, {OUTPUT_STL}")
print(f"Gesamtzeit: {time.time() - t_start:.1f} s")

if SHOW_RESULT:
    ply_pfad = str(Path(OUTPUT_PLY).resolve())      # voller Pfad zur model.ply
    subprocess.Popen([BLENDER_EXE, "--python", str(BLENDER_SCRIPT), "--", ply_pfad])
