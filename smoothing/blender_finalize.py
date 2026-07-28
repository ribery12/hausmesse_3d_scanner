"""
Blender-Automatisierung: Feinschliff + STL-Export
==================================================
Führt Corrective Smooth, optionales Decimate, Manifold-Reparatur
und STL-Export headless (ohne GUI) aus.

Voraussetzung: Blender muss installiert sein (nutzt Blenders
eigenen Python-Interpreter, kein extra pip install nötig fuer bpy).

Nutzung (Kommandozeile):
    blender --background --python blender_finalize.py -- input.obj output.stl

Optional mit eigenen Werten:
    blender --background --python blender_finalize.py -- input.obj output.stl --factor 0.7 --repeat 10 --decimate 0.8
"""

import bpy
import sys
import argparse


def parse_args():
    # Alles nach "--" sind unsere eigenen Argumente
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []

    parser = argparse.ArgumentParser()
    parser.add_argument("input", help="Pfad zur Input-.obj")
    parser.add_argument("output", help="Pfad zur Output-.stl")
    parser.add_argument("--factor", type=float, default=0.7,
                         help="Corrective Smooth Factor (default 0.7)")
    parser.add_argument("--repeat", type=int, default=10,
                         help="Corrective Smooth Repeat (default 10)")
    parser.add_argument("--decimate", type=float, default=None,
                         help="Decimate Ratio 0.0-1.0, z.B. 0.5 fuer 50%% weniger Faces. "
                              "Weglassen = kein Decimate.")
    return parser.parse_args(argv)


def clear_scene():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()


def import_obj(path):
    bpy.ops.wm.obj_import(filepath=path)
    return bpy.context.selected_objects[0]


def apply_scale(obj):
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)


def add_corrective_smooth(obj, factor, repeat):
    mod = obj.modifiers.new(name="CorrectiveSmooth", type='CORRECTIVE_SMOOTH')
    mod.factor = factor
    mod.iterations = repeat
    mod.smooth_type = 'LENGTH_WEIGHTED'
    mod.use_only_smooth = False
    mod.scale = 1.0
    mod.use_pin_boundary = False
    return mod


def add_decimate(obj, ratio):
    mod = obj.modifiers.new(name="Decimate", type='DECIMATE')
    mod.ratio = ratio
    return mod


def apply_all_modifiers(obj):
    bpy.context.view_layer.objects.active = obj
    for mod in list(obj.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)


def make_manifold(obj):
    # Nutzt den integrierten "Fill Holes" + Cleanup-Ansatz via Edit Mode
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.fill_holes(sides=0)
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode='OBJECT')


def export_stl(obj, path):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True)


def main():
    args = parse_args()

    clear_scene()

    print(f"Importiere: {args.input}")
    obj = import_obj(args.input)

    print("Fixiere Skalierung...")
    apply_scale(obj)

    print(f"Corrective Smooth (factor={args.factor}, repeat={args.repeat})...")
    add_corrective_smooth(obj, args.factor, args.repeat)

    if args.decimate:
        print(f"Decimate (ratio={args.decimate})...")
        add_decimate(obj, args.decimate)

    print("Wende Modifier an...")
    apply_all_modifiers(obj)

    print("Manifold-Reparatur...")
    make_manifold(obj)

    print(f"Exportiere: {args.output}")
    export_stl(obj, args.output)

    print("Fertig.")


if __name__ == "__main__":
    main()
