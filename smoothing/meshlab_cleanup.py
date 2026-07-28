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


def process_scan(input_path: str, output_path: str,
                  target_faces: int = 300000,
                  taubin_iterations: int = 15,
                  close_hole_size: int = 200):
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

    # 2. Taubin Smooth (rauscharm, kein Schrumpfen)
    ms.apply_coord_taubin_smoothing(
        lambda_=0.5,
        mu=-0.53,
        stepsmoothnum=taubin_iterations
    )
    print(f"Taubin Smooth angewendet ({taubin_iterations} Iterationen).")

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

    process_scan(sys.argv[1], sys.argv[2])
