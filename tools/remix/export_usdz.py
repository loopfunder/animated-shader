"""Convert one glTF/GLB piece into USDZ with Blender (headless).

    blender -b --factory-startup -noaudio --python tools/remix/export_usdz.py -- IN.gltf OUT.usdz

The USDZ is Y up, metres (metersPerUnit = 1), with UsdPreviewSurface materials and
the textures packed inside the archive. Cameras, lights and animation are skipped.
"""
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
if len(args) != 2 or not args[1].endswith(".usdz"):
    sys.exit("usage: ... -- IN.gltf OUT.usdz")
src, dst = args

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=src)
has_animation = bool(bpy.data.actions) or any(o.type == "ARMATURE" for o in bpy.data.objects)
has_cameras = any(o.type == "CAMERA" for o in bpy.data.objects)
has_lights = any(o.type == "LIGHT" for o in bpy.data.objects)
rna_props = bpy.ops.wm.usd_export.get_rna_type().properties
desired = dict(
    filepath=dst,
    selected_objects_only=False,
    export_animation=has_animation,
    export_materials=True,
    generate_preview_surface=True,
    overwrite_textures=True,
    usdz_downscale_size="KEEP",
    convert_orientation=True,
    export_global_up_selection="Y",
    export_global_forward_selection="NEGATIVE_Z",
    convert_scene_units="METERS",
    export_cameras=has_cameras,
    export_lights=has_lights,
)
if "export_textures_mode" in rna_props:
    desired["export_textures_mode"] = "NEW"
elif "export_textures" in rna_props:
    desired["export_textures"] = True
export_kwargs = {k: v for k, v in desired.items() if k in rna_props}
bpy.ops.wm.usd_export(**export_kwargs)
print("USDZ_WRITTEN", dst)
