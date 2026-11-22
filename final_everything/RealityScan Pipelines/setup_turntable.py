import bpy
import sys
import math

# --- 1. Aufräumen & UI vorbereiten ---
bpy.context.preferences.view.show_splash = False

argv = sys.argv
argv = argv[argv.index("--") + 1:] 
ply_path = argv[0]

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

# --- 2. Modell importieren, zentrieren & MESSEN ---
bpy.ops.wm.ply_import(filepath=ply_path)
model = bpy.context.selected_objects[0]
bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
model.location = (0, 0, 0)

# DYNAMISCHER ZOOM: Wir suchen die längste Seite des Modells (X, Y oder Z)
max_dim = max(model.dimensions)

bpy.context.preferences.edit.keyframe_new_interpolation_type = 'LINEAR'

# --- 3. Animation ---
model.rotation_mode = 'XYZ'
model.rotation_euler[2] = 0
model.keyframe_insert(data_path="rotation_euler", index=2, frame=1)
model.rotation_euler[2] = math.radians(360) 
model.keyframe_insert(data_path="rotation_euler", index=2, frame=250)

# --- 4. Perfekte Kamera (Dynamischer Abstand & Steilerer Winkel) ---
cam_data = bpy.data.cameras.new('ShowcaseCamera')

# NEU: Schaltet den grauen Passepartout-Rahmen im Viewport komplett ab
cam_data.show_passepartout = False 

cam_obj = bpy.data.objects.new('ShowcaseCamera', cam_data)
bpy.context.collection.objects.link(cam_obj)
bpy.context.scene.camera = cam_obj

cam_distance = max_dim * 2.5
# HÖHE: Die Kamera wird deutlich höher aufgehängt (Faktor 1.2 statt 0.5)
cam_height = max_dim * 1.2 

cam_obj.location = (0, -cam_distance, cam_height) 

# WINKEL: 60 Grad statt 80 Grad lässt die Kamera steiler nach unten blicken
# (90 = komplett frontal, 0 = exakt senkrecht von oben)
cam_obj.rotation_euler = (math.radians(60), 0, 0)

# --- 5. Beleuchtung (Ebenfalls dynamisch skaliert) ---
light_data = bpy.data.lights.new(name="MainLight", type='SUN')
light_data.energy = 5
light_obj = bpy.data.objects.new("MainLight", light_data)
bpy.context.collection.objects.link(light_obj)

# Licht wird hoch über das Objekt gehängt, abhängig von der Scan-Größe
light_obj.location = (max_dim, -max_dim, max_dim * 2)
light_obj.rotation_euler = (math.radians(45), 0, math.radians(45))

# --- 6. Wiedergabe starten & UI bereinigen ---
bpy.context.scene.frame_end = 250

for area in bpy.context.screen.areas:
    if area.type == 'VIEW_3D':
        space = area.spaces.active
        space.overlay.show_overlays = False 
        space.region_3d.view_perspective = 'CAMERA'

bpy.ops.screen.animation_play()