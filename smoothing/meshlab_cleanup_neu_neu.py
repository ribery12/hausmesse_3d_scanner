"""
MeshLab-Automatisierung für 3D-Scan-Aufbereitung
=================================================
Voraussetzung: pymeshlab installieren
    pip install pymeshlab

Nutzung:
    python meshlab_cleanup.py input.ply output.obj
"""

import sys
import pymeshlab


def ask_color_removal():
    """Fragt interaktiv, ob Faces nach Farbe entfernt werden sollen."""
    answer = input("Faces nach Farbe auswählen und löschen? (j/n): ").strip().lower()
    if answer not in ("j", "ja", "y", "yes"):
        return None

    print("Farbe eingeben (RGB-Werte 0-255), z.B. für Grün: 0 255 0")
    while True:
        raw = input("R G B: ").strip()
        parts = raw.split()
        if len(parts) == 3:
            try:
                r, g, b = (int(p) for p in parts)
                if all(0 <= v <= 255 for v in (r, g, b)):
                    break
            except ValueError:
                pass
        print("Ungültige Eingabe, bitte 3 Zahlen zwischen 0 und 255 angeben.")

    while True:
        raw_tol = input("Farbtoleranz in % (z.B. 15 = eher streng, 40 = großzügig): ").strip()
        try:
            tolerance = float(raw_tol)
            if 0 <= tolerance <= 100:
                break
        except ValueError:
            pass
        print("Ungültige Eingabe, bitte Zahl zwischen 0 und 100 angeben.")

    return (r, g, b), tolerance


def remove_faces_by_color(ms, color, tolerance_percent):
    """
    Wählt Faces aus, deren Farbe innerhalb der Toleranz zur Zielfarbe liegt,
    und löscht sie. Nutzt den MeshLab-Filter zur farbbasierten Selektion.

    Hinweis: Der Filtername kann sich je nach pymeshlab-Version leicht
    unterscheiden. Falls ein Fehler auftritt, hilft:
        ms.print_filter_list()
    um den exakten Namen in deiner installierten Version zu finden.
    """
    r, g, b = color
    print(f"Wähle Faces mit Farbe RGB({r},{g},{b}) ± {tolerance_percent}% Toleranz...")

    ms.compute_selection_by_color_per_face(
        color=pymeshlab.Color(r, g, b),
        colorspace='HSV',
        percentcolordeviation=tolerance_percent
    )

    selected = ms.current_mesh().selected_face_number()
    print(f"{selected} Faces ausgewählt.")

    if selected > 0:
        ms.meshing_remove_selected_faces()
        ms.meshing_remove_unreferenced_vertices()
        print(f"{selected} Faces gelöscht.")
    else:
        print("Keine passenden Faces gefunden, nichts gelöscht.")


def process_scan(input_path: str, output_path: str,
                  target_faces: int = 300000,
                  taubin_iterations: int = 15,
                  close_hole_size: int = 200,
                  color_removal: tuple | None = None):
    ms = pymeshlab.MeshSet()
    ms.load_new_mesh(input_path)

    print(f"Geladen: {input_path}")
    print(f"Vertices: {ms.current_mesh().vertex_number()}, "
          f"Faces: {ms.current_mesh().face_number()}")

    # 1. Grundreinigung
    ms.meshing_remove_duplicate_vertices()
    ms.meshing_remove_duplicate_faces()
    ms.meshing_remove_connected_component_by_diameter()
    ms.meshing_remove_unreferenced_vertices()
    print("Grundreinigung abgeschlossen.")

    # 1b. Optional: Faces nach Farbe löschen (z.B. Hintergrund, Marker, Scan-Tisch)
    if color_removal is not None:
        color, tolerance = color_removal
        remove_faces_by_color(ms, color, tolerance)

    # 2. Taubin Smooth (rauscharm, kein Schrumpfen)
    ms.apply_coord_taubin_smoothing(
        lambda_=0.5,
        mu=-0.53,
        stepsmoothnum=taubin_iterations
    )
    print(f"Taubin Smooth angewendet ({taubin_iterations} Iterationen).")

    # 2b. Non-manifold Kanten/Vertices reparieren (häufig bei Poisson-Reconstruction)
    ms.meshing_repair_non_manifold_edges(method='Remove Faces')
    ms.meshing_repair_non_manifold_vertices()
    print("Non-manifold Kanten/Vertices repariert.")

    # 3. Löcher schließen
    ms.meshing_close_holes(maxholesize=close_hole_size)
    print("Löcher geschlossen.")

    # 4. Decimation (nur falls nötig)
    current_faces = ms.current_mesh().face_number()
    if current_faces > target_faces:
        ms.meshing_decimation_quadric_edge_collapse(
            targetfacenum=target_faces,
            preserveboundary=True,
            preservenormal=True
        )
        print(f"Decimation auf ~{target_faces} Faces.")

    # 5. Export
    ms.save_current_mesh(output_path)
    print(f"Gespeichert: {output_path}")
    print(f"Finale Vertices: {ms.current_mesh().vertex_number()}, "
          f"Faces: {ms.current_mesh().face_number()}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Nutzung: python meshlab_cleanup.py input.ply output.obj")
        sys.exit(1)

    color_removal = ask_color_removal()

    process_scan(sys.argv[1], sys.argv[2], color_removal=color_removal)
