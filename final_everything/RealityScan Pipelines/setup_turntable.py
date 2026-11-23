import bpy
import bmesh
import sys
import os
import math
import traceback
from mathutils import Vector, Matrix

# ==============================================================================
# BLENDER 5.2 TURNTABLE, AUTO-AUSRICHTUNG, AUTO-BODENSCHNITT & TEXTUR-VORSCHAU
# ==============================================================================
# Aufruf aus Pipeline:
# blender.exe --python setup_turntable.py -- <model_path> [output_blend] [floor_cut_margin] [clean_stl_path]

bpy.context.preferences.view.show_splash = False

# --- 1. Argumente einlesen ---
argv = sys.argv
argv = argv[argv.index("--") + 1:] if "--" in argv else []
if not argv:
    raise SystemExit("FEHLER: Kein Modellpfad an setup_turntable.py uebergeben!")

model_path       = argv[0]
output_blend     = argv[1] if len(argv) > 1 and argv[1] else ""
floor_cut_margin = float(argv[2]) if len(argv) > 2 and argv[2] else 0.015
clean_stl_path   = argv[3] if len(argv) > 3 and argv[3] else ""

log_dir = os.path.dirname(output_blend) if output_blend else os.path.dirname(model_path)
log_path = os.path.join(log_dir, "blender_log.txt") if log_dir else ""

def log(msg):
    print(f"[Turntable] {msg}")
    if log_path:
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass

if log_path:
    try:
        with open(log_path, "w", encoding="utf-8") as f:
            f.write("=== Blender setup_turntable.py Log ===\n")
    except Exception:
        pass

try:
    log(f"Blender Version: {bpy.app.version_string}")
    log(f"Modell: {model_path}")
    log(f"FloorCutMargin: {floor_cut_margin}")

    # --- 2. Standard-Szene komplett leeren ---
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)

    # --- 3. Modell importieren (OBJ mit Textur, PLY oder STL) ---
    ext = os.path.splitext(model_path)[1].lower()
    if ext == ".obj":
        bpy.ops.wm.obj_import(filepath=model_path, forward_axis='Y', up_axis='Z')
    elif ext == ".ply":
        bpy.ops.wm.ply_import(filepath=model_path, forward_axis='Y', up_axis='Z')
    elif ext == ".stl":
        bpy.ops.wm.stl_import(filepath=model_path, forward_axis='Y', up_axis='Z')
    else:
        raise SystemExit(f"FEHLER: Nicht unterstuetztes Dateiformat: {ext}")

    mesh_objs = [o for o in bpy.context.selected_objects if o.type == 'MESH']
    if not mesh_objs:
        raise SystemExit("FEHLER: Kein Mesh-Objekt nach Import gefunden!")

    bpy.ops.object.select_all(action='DESELECT')
    for o in mesh_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = mesh_objs[0]
    if len(mesh_objs) > 1:
        bpy.ops.object.join()

    model = bpy.context.active_object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # --- 4. Automatische Kopf-ueber-Pruefung, Teller-Erkennung & Bodenschnitt ---
    def auto_orient_and_cut_floor(obj, margin):
        mesh = obj.data
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        bm.normal_update()

        if len(bm.verts) < 10 or len(bm.faces) < 10:
            bm.free()
            return

        xs = [v.co.x for v in bm.verts]
        ys = [v.co.y for v in bm.verts]
        zs = [v.co.z for v in bm.verts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        min_z, max_z = min(zs), max(zs)
        span_x = max(max_x - min_x, 1e-6)
        span_y = max(max_y - min_y, 1e-6)
        span_z = max(max_z - min_z, 1e-6)

        log(f"Vor Korrektur: {len(bm.faces)} Faces, X={span_x:.3f}, Y={span_y:.3f}, Z=[{min_z:.4f}, {max_z:.4f}]")

        # 4a) Kopf-ueber-Erkennung:
        # Die massive Klotz-Unterseite fuellt ~100% der XY-Flaeche, das Objekt darueber ist schmaler.
        def xy_footprint(z_lo, z_hi):
            pts = [v.co for v in bm.verts if z_lo <= v.co.z <= z_hi]
            if len(pts) < 4:
                return 0.0
            dx = max(p.x for p in pts) - min(p.x for p in pts)
            dy = max(p.y for p in pts) - min(p.y for p in pts)
            return dx * dy

        bot_area = xy_footprint(min_z, min_z + 0.12 * span_z)
        top_area = xy_footprint(max_z - 0.12 * span_z, max_z)
        log(f"XY-Flaeche unten={bot_area:.4f} vs oben={top_area:.4f}")

        if top_area > bot_area * 1.25 and bot_area > 0.0:
            log("Modell steht auf dem Kopf -> drehe automatisch um 180 Grad (X-Achse).")
            bmesh.ops.rotate(
                bm,
                verts=bm.verts,
                cent=(0.0, 0.0, 0.0),
                matrix=Matrix.Rotation(math.pi, 3, 'X')
            )
            bm.normal_update()
            zs = [v.co.z for v in bm.verts]
            min_z, max_z = min(zs), max(zs)
            span_z = max(max_z - min_z, 1e-6)
            log(f"Nach 180-Grad-Drehung: Z=[{min_z:.4f}, {max_z:.4f}]")

        # 4b) Exakte Z-Hoehe der flachen Drehteller-Ebene finden
        num_bins = 200
        bin_area = [0.0] * num_bins
        bin_minx = [1e9] * num_bins
        bin_maxx = [-1e9] * num_bins
        bin_miny = [1e9] * num_bins
        bin_maxy = [-1e9] * num_bins

        for f in bm.faces:
            if f.normal.z > 0.80:
                c = f.calc_center_median()
                b = int((c.z - min_z) / span_z * (num_bins - 1))
                b = max(0, min(num_bins - 1, b))
                bin_area[b] += f.calc_area()
                if c.x < bin_minx[b]: bin_minx[b] = c.x
                if c.x > bin_maxx[b]: bin_maxx[b] = c.x
                if c.y < bin_miny[b]: bin_miny[b] = c.y
                if c.y > bin_maxy[b]: bin_maxy[b] = c.y

        best_bin = -1
        best_score = 0.0
        for b in range(2, num_bins - 3):
            b_minx = min(bin_minx[b-1:b+2])
            b_maxx = max(bin_maxx[b-1:b+2])
            b_miny = min(bin_miny[b-1:b+2])
            b_maxy = max(bin_maxy[b-1:b+2])
            if (b_maxx - b_minx) >= 0.60 * span_x and (b_maxy - b_miny) >= 0.60 * span_y:
                score = bin_area[b-1] + bin_area[b] + bin_area[b+1]
                if score > best_score:
                    best_score = score
                    best_bin = b

        if best_bin >= 0:
            turntable_z = min_z + (best_bin + 0.5) / num_bins * span_z
            cut_z = turntable_z + margin
            log(f"Teller-Ebene erkannt bei Z = {turntable_z:.4f} -> schneide bei Z = {cut_z:.4f}")
        else:
            cut_z = margin
            log(f"Keine klare Teller-Ebene gefunden -> Fallback-Schnitt bei Z = {cut_z:.4f}")

        # 4c) Alles unterhalb von cut_z wegschneiden (OHNE ungueltiges use_fill!)
        if max_z > cut_z + 0.008:
            geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
            bmesh.ops.bisect_plane(
                bm,
                geom=geom,
                dist=0.0001,
                plane_co=(0.0, 0.0, cut_z),
                plane_no=(0.0, 0.0, 1.0),
                clear_inner=True,
                clear_outer=False
            )

            # Indizes nach bisect_plane aktualisieren
            bm.faces.ensure_lookup_table()
            bm.faces.index_update()

            # Nur die groesste zusammenhaengende Mesh-Insel behalten
            visited = set()
            islands = []
            for f in bm.faces:
                if f.index in visited:
                    continue
                stack = [f]
                island = []
                visited.add(f.index)
                while stack:
                    cur = stack.pop()
                    island.append(cur)
                    for e in cur.edges:
                        for lf in e.link_faces:
                            if lf.index not in visited:
                                visited.add(lf.index)
                                stack.append(lf)
                islands.append(island)

            if len(islands) > 1:
                islands.sort(key=len, reverse=True)
                keep_faces = set(islands[0])
                del_faces = [f for f in bm.faces if f not in keep_faces]
                if del_faces:
                    bmesh.ops.delete(bm, geom=del_faces, context='FACES')
                loose_verts = [v for v in bm.verts if not v.link_faces]
                if loose_verts:
                    bmesh.ops.delete(bm, geom=loose_verts, context='VERTS')

            # Offene Schnittkante am Boden sauber schliessen (fuer 3D-Druck / geschlossenes Mesh)
            try:
                bm.edges.ensure_lookup_table()
                cut_boundary_edges = [
                    e for e in bm.edges
                    if e.is_boundary
                    and abs(e.verts[0].co.z - cut_z) < 0.003
                    and abs(e.verts[1].co.z - cut_z) < 0.003
                ]
                if len(cut_boundary_edges) >= 3:
                    bmesh.ops.triangle_fill(bm, edges=cut_boundary_edges)
                    log(f"Boden-Schnittflaeche geschlossen ({len(cut_boundary_edges)} Randkanten).")
            except Exception as cap_err:
                log(f"Hinweis: Boden-Fuellung uebersprungen ({cap_err}).")

            if len(bm.faces) >= 30:
                bm.to_mesh(mesh)
                mesh.update()
                log(f"Auto-Cut erfolgreich: {len(bm.faces)} Faces uebrig.")
            else:
                log("WARNUNG: Schnitt haette zu viel entfernt -> behalte Original-Mesh.")
                bm.free()
                return
        else:
            bm.to_mesh(mesh)
            mesh.update()
            log("HINWEIS: Objekt zu flach fuer Schnitt -> Schnitt uebersprungen.")

        bm.free()

    auto_orient_and_cut_floor(model, floor_cut_margin)

    # --- 5. Modell sauber zentrieren & gerade auf Z = 0 absetzen ---
    bpy.ops.object.select_all(action='DESELECT')
    model.select_set(True)
    bpy.context.view_layer.objects.active = model

    bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
    model.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    bbox_world = [model.matrix_world @ Vector(corner) for corner in model.bound_box]
    min_z_world = min(v.z for v in bbox_world)
    max_z_world = max(v.z for v in bbox_world)
    model.location.z -= min_z_world
    bpy.context.view_layer.update()

    obj_height = max(max_z_world - min_z_world, 0.01)
    max_dim    = max(model.dimensions.x, model.dimensions.y, model.dimensions.z, 0.01)
    log(f"Finale Groesse: X={model.dimensions.x:.3f}, Y={model.dimensions.y:.3f}, Z={model.dimensions.z:.3f}")

    # --- 6. Bereinigte STL fuer 3D-Druck speichern ---
    if clean_stl_path:
        try:
            bpy.ops.wm.stl_export(filepath=clean_stl_path, export_selected_objects=True)
            log(f"Bereinigte STL gespeichert: {clean_stl_path}")
        except Exception as e:
            log(f"WARNUNG beim STL-Export: {e}")

    # --- 7. Material sicher pruefen (Blender 5.2 kompatibel) ---
    try:
        if len(model.data.materials) == 0:
            mat = bpy.data.materials.new(name="ScanMaterial")
            nt = getattr(mat, "node_tree", None)
            if nt:
                bsdf = nt.nodes.get("Principled BSDF")
                if bsdf:
                    bsdf.inputs["Roughness"].default_value = 0.75
                    if len(model.data.color_attributes) > 0:
                        vcol = nt.nodes.new(type="ShaderNodeVertexColor")
                        vcol.layer_name = model.data.color_attributes[0].name
                        nt.links.new(vcol.outputs["Color"], bsdf.inputs["Base Color"])
            model.data.materials.append(mat)
            log("Kein Material im Modell -> ScanMaterial angelegt.")
        else:
            tex_names = []
            for mat in model.data.materials:
                nt = getattr(mat, "node_tree", None) if mat else None
                if nt:
                    for node in nt.nodes:
                        if node.type == 'TEX_IMAGE' and node.image:
                            tex_names.append(node.image.name)
                    bsdf = nt.nodes.get("Principled BSDF")
                    if bsdf and "Roughness" in bsdf.inputs and not bsdf.inputs["Roughness"].is_linked:
                        bsdf.inputs["Roughness"].default_value = 0.75
            log(f"Importierte Materialien: {len(model.data.materials)} | Texturen: {tex_names}")
    except Exception as e:
        log(f"WARNUNG bei Material-Setup: {e}")

    # --- 8. 360-Grad Turntable-Animation (linear, Blender 5.2 sicher) ---
    try:
        bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'
    except Exception as e:
        log(f"Hinweis keyframe_new_interpolation_type: {e}")

    model.rotation_mode = 'XYZ'
    model.rotation_euler[2] = 0.0
    model.keyframe_insert(data_path="rotation_euler", index=2, frame=1)
    model.rotation_euler[2] = math.radians(360.0)
    model.keyframe_insert(data_path="rotation_euler", index=2, frame=250)

    bpy.context.scene.frame_start = 1
    bpy.context.scene.frame_end = 250
    bpy.context.scene.frame_set(1)

    # --- 9. Zielpunkt & dynamische Kamera ---
    target = bpy.data.objects.new("CameraTarget", None)
    target.location = (0.0, 0.0, obj_height * 0.45)
    bpy.context.collection.objects.link(target)

    cam_data = bpy.data.cameras.new('ShowcaseCamera')
    try:
        cam_data.show_passepartout = False
    except Exception:
        pass
    cam_data.lens = 50.0
    cam_data.clip_start = max(max_dim * 0.005, 0.001)
    cam_data.clip_end = max(max_dim * 100.0, 100.0)

    cam_obj = bpy.data.objects.new('ShowcaseCamera', cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    cam_distance = max_dim * 2.2
    cam_height   = max_dim * 1.25
    cam_obj.location = (0.0, -cam_distance, cam_height)

    track = cam_obj.constraints.new(type='TRACK_TO')
    track.target = target
    track.track_axis = 'TRACK_NEGATIVE_Z'
    track.up_axis = 'UP_Y'

    # --- 10. Licht ---
    light_data = bpy.data.lights.new(name="MainLight", type='SUN')
    light_data.energy = 3.5
    light_obj = bpy.data.objects.new("MainLight", light_data)
    bpy.context.collection.objects.link(light_obj)
    light_obj.location = (max_dim, -max_dim, max_dim * 2.0)
    light_obj.rotation_euler = (math.radians(45), 0.0, math.radians(45))

    # --- 11. Viewport & Animation verzoegert starten (wichtig fuer Blender 5.x UI-Init!) ---
    def apply_viewport_and_play():
        try:
            wm = bpy.context.window_manager
            for win in wm.windows:
                for area in win.screen.areas:
                    if area.type == 'VIEW_3D':
                        space = area.spaces.active
                        space.shading.type = 'MATERIAL'
                        space.shading.use_scene_lights = False
                        space.shading.use_scene_world = False
                        space.overlay.show_overlays = False
                        space.region_3d.view_perspective = 'CAMERA'

                        region = next((r for r in area.regions if r.type == 'WINDOW'), None)
                        override_kwargs = {"window": win, "screen": win.screen, "area": area}
                        if region:
                            override_kwargs["region"] = region
                        with bpy.context.temp_override(**override_kwargs):
                            if not win.screen.is_animation_playing:
                                bpy.ops.screen.animation_play()
            log("Viewport auf MATERIAL + CAMERA gesetzt und Animation gestartet.")
        except Exception as e:
            log(f"WARNUNG im Viewport-Timer: {e}\n{traceback.format_exc()}")
        return None  # Timer nur einmal ausfuehren

    apply_viewport_and_play()
    bpy.app.timers.register(apply_viewport_and_play, first_interval=0.25)

    if output_blend:
        try:
            bpy.ops.wm.save_as_mainfile(filepath=output_blend)
            log(f"Blender-Szene gespeichert: {output_blend}")
        except Exception as e:
            log(f"WARNUNG beim Speichern der .blend: {e}")

except Exception as exc:
    log(f"KRITISCHER FEHLER: {exc}\n{traceback.format_exc()}")
    raise
