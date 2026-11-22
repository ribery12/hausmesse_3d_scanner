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
SHOW_RESULT = True               # Ergebnis im Fenster anzeigen (--no-show schaltet es aus)

# Optionen von der Kommandozeile (die Pipeline ruft das Skript so auf).
# parse_known_args: unbekannte Angaben werden einfach ignoriert.
_parser = argparse.ArgumentParser()
_parser.add_argument("--step-degrees", type=float, default=ANGLE_STEP_DEG)
_parser.add_argument("--no-show", action="store_true")
_args, _ = _parser.parse_known_args()
ANGLE_STEP_DEG = _args.step_degrees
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
nach_aussen = pts.copy()
nach_aussen[:, 2] = 0                                   # Z ignorieren
falsch = np.sum(normals * nach_aussen, axis=1) < 0      # zeigt zur Achse hin?
normals[falsch] *= -1                                   # dann umdrehen
pcd.normals = o3d.utility.Vector3dVector(normals)
lap("Normalen")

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
mesh.compute_vertex_normals()
lap("Nacharbeiten")

# ---------------------------------------------------------------------------
# 5. Speichern und anzeigen
# ---------------------------------------------------------------------------

o3d.io.write_triangle_mesh(OUTPUT_PLY, mesh)
o3d.io.write_triangle_mesh(OUTPUT_STL, mesh)
print(f"Gespeichert: {OUTPUT_PLY}, {OUTPUT_STL}")
print(f"Gesamtzeit: {time.time() - t_start:.1f} s")

if SHOW_RESULT:
    o3d.visualization.draw_geometries([mesh])
