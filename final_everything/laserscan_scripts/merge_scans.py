"""
Verbindet zwei Punktwolken desselben Objekts (z. B. aufrecht + auf der Seite).

Idee in einem Satz:
    Scan 2 wird so gedreht und verschoben, bis seine Oberflaeche genau
    auf der von Scan 1 liegt. Winkel und Position muessen dafuer NICHT bekannt sein.

Ablauf:
    1. Beide Wolken ausduennen und "Fingerabdruecke" (FPFH) berechnen
    2. Grobe Ausrichtung (RANSAC): Stellen mit gleichem Fingerabdruck zuordnen
    3. Feine Ausrichtung (ICP): in kleinen Schritten Oberflaechen aufeinander legen
    4. Beide Wolken zusammenfuegen und speichern

Nutzung:
    python merge_scans.py scan1.ply scan2.ply --out merged.ply

Benoetigt: pip install open3d
"""

import argparse
import sys

import open3d as o3d

reg = o3d.pipelines.registration


def vorbereiten(pfad: str, voxel: float):
    """Laedt die Wolke, duennt sie aus und berechnet Normalen + FPFH-Fingerabdruck."""
    pcd = o3d.io.read_point_cloud(pfad)
    if len(pcd.points) == 0:
        sys.exit(f"Fehler: {pfad} ist leer oder konnte nicht gelesen werden.")

    # Pro Wuerfel der Kantenlaenge 'voxel' bleibt nur ein Punkt -> schneller
    pcd_klein = pcd.voxel_down_sample(voxel)

    # Normale = "Wohin zeigt die Oberflaeche an diesem Punkt?"
    pcd_klein.estimate_normals(
        o3d.geometry.KDTreeSearchParamHybrid(radius=voxel * 3, max_nn=30))

    # FPFH = Zahlen, die die Form der Umgebung eines Punkts beschreiben
    fpfh = reg.compute_fpfh_feature(
        pcd_klein, o3d.geometry.KDTreeSearchParamHybrid(radius=voxel * 5, max_nn=100))
    return pcd, pcd_klein, fpfh


def main():
    parser = argparse.ArgumentParser(description="Zwei Scans desselben Objekts verbinden")
    parser.add_argument("scan1", help="Referenz-Scan (bleibt wo er ist)")
    parser.add_argument("scan2", help="Scan, der an Scan 1 angelegt wird")
    parser.add_argument("--out", default="merged.ply")
    parser.add_argument("--voxel", type=float, default=1.0,
                        help="Rastergroesse in mm fuer die Ausrichtung (groesser = schneller, gröber)")
    parser.add_argument("--min-fitness", type=float, default=0.5,
                        help="Unter diesem Wert (0-1) gilt die Ausrichtung als gescheitert")
    args = parser.parse_args()

    v = args.voxel
    voll1, klein1, f1 = vorbereiten(args.scan1, v)
    voll2, klein2, f2 = vorbereiten(args.scan2, v)
    print(f"Scan 1: {len(voll1.points)} Punkte, Scan 2: {len(voll2.points)} Punkte")

    # --- Schritt 1: grobe Ausrichtung -------------------------------------
    # RANSAC probiert sehr viele zufaellige Zuordnungen (Punkt in Scan 2 <-> Punkt
    # in Scan 1 mit aehnlichem Fingerabdruck) und behaelt die beste.
    grob = reg.registration_ransac_based_on_feature_matching(
        klein2, klein1, f2, f1, True, v * 3,
        reg.TransformationEstimationPointToPoint(False), 3,
        [reg.CorrespondenceCheckerBasedOnDistance(v * 3)],
        reg.RANSACConvergenceCriteria(100000, 0.999))
    print(f"Grob:  fitness={grob.fitness:.3f}  rmse={grob.inlier_rmse:.3f} mm")

    # --- Schritt 2: feine Ausrichtung -------------------------------------
    # ICP startet bei der groben Loesung und schiebt Scan 2 in kleinen Schritten,
    # bis der mittlere Abstand der Oberflaechen minimal ist.
    fein = reg.registration_icp(
        klein2, klein1, v * 1.5, grob.transformation,
        reg.TransformationEstimationPointToPlane())
    print(f"Fein:  fitness={fein.fitness:.3f}  rmse={fein.inlier_rmse:.3f} mm")
    print("  (fitness = Anteil der Punkte mit Partner im anderen Scan, nahe 1 = gut)")

    if fein.fitness < args.min_fitness:
        print("\nWARNUNG: Ausrichtung wahrscheinlich gescheitert. Moegliche Gruende:\n"
              "  - zu wenig gemeinsame Oberflaeche in beiden Scans\n"
              "  - Objekt (fast) rotationssymmetrisch -> Marker aus Knete/Klebeband aufkleben\n"
              "  - Drehteller-Punkte noch in der Wolke (--min-height beim Punktwolken-Skript)\n"
              "Die zusammengefuegte Datei wird trotzdem gespeichert, bitte ansehen!",
              file=sys.stderr)

    # --- Schritt 3: zusammenfuegen ----------------------------------------
    # Die Transformation wurde mit den ausgeduennten Wolken berechnet,
    # gilt aber genauso fuer die vollen Wolken.
    voll2.transform(fein.transformation)
    merged = voll1 + voll2
    o3d.io.write_point_cloud(args.out, merged)
    print(f"\nGespeichert: {args.out} ({len(merged.points)} Punkte)")

    # Zum Kontrollieren: Scan 1 rot, Scan 2 blau einfaerben und anzeigen
    voll1.paint_uniform_color([1, 0.2, 0.2])
    voll2.paint_uniform_color([0.2, 0.2, 1])
    o3d.visualization.draw_geometries([voll1, voll2], window_name="Rot = Scan 1, Blau = Scan 2")


if __name__ == "__main__":
    main()
