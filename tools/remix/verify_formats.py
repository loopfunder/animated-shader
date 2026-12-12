"""Re-import pieces in Blender and report what survived, one JSON line per file.

    blender -b --factory-startup -noaudio --python tools/remix/verify_formats.py -- FILE [FILE ...]

Reports mesh objects, triangles, materials, images that decoded to real pixels,
and the world bounding box size in Blender axes (Z up), so the .gltf, .glb and
.usdz of one piece can be compared side by side.
"""
import json
import sys
from pathlib import Path
from runpy import run_path

import bpy
from mathutils import Vector


# Reproduce the exact selection of simultaneous actions used for export.
load_gltf = run_path(str(Path(__file__).with_name("export_usdz.py")))["load_gltf"]


def load(path):
    if path.endswith((".gltf", ".glb")):
        load_gltf(path)
    elif path.endswith((".usd", ".usda", ".usdc", ".usdz")):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.wm.usd_import(filepath=path)
    else:
        raise SystemExit(f"unknown format: {path}")
    # Evaluate the same instant in each file, including clips starting at zero.
    bpy.context.scene.frame_set(1)


def report(path):
    load(path)
    bone_shapes = {
        pb.custom_shape
        for o in bpy.context.scene.objects
        if o.type == "ARMATURE" and o.pose
        for pb in o.pose.bones
        if pb.custom_shape is not None
    }
    meshes = [
        o for o in bpy.context.scene.objects
        if o.type == "MESH"
        and o not in bone_shapes
        and not o.hide_render
        and not any(c.name == "glTF_not_exported" or c.hide_render for c in o.users_collection)
    ]
    lo = Vector((float("inf"),) * 3)
    hi = Vector((float("-inf"),) * 3)
    tris = 0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in meshes:
        for corner in obj.bound_box:
            p = obj.matrix_world @ Vector(corner)
            lo = Vector(map(min, lo, p))
            hi = Vector(map(max, hi, p))
        mesh = obj.evaluated_get(depsgraph).data
        mesh.calc_loop_triangles()
        tris += len(mesh.loop_triangles)
    images = [i for i in bpy.data.images if i.type == "IMAGE"]
    decoded = [i for i in images if i.size[0] > 0 and i.size[1] > 0]
    used = {m.name for o in meshes for m in o.data.materials if m}
    return {
        "file": path,
        "meshes": len(meshes),
        "triangles": tris,
        "materials": len(used),
        "images": len(images),
        "images_with_pixels": len(decoded),
        "animations": len(bpy.data.actions),
        "armatures": sum(1 for o in bpy.context.scene.objects if o.type == "ARMATURE"),
        "cameras": sum(1 for o in bpy.context.scene.objects if o.type == "CAMERA"),
        "lights": sum(1 for o in bpy.context.scene.objects if o.type == "LIGHT"),
        "size_m": [round(v, 4) for v in (hi - lo)] if meshes else None,
        "min_z": round(lo.z, 4) if meshes else None,
    }


for f in sys.argv[sys.argv.index("--") + 1:]:
    print("VERIFY " + json.dumps(report(f)), flush=True)
