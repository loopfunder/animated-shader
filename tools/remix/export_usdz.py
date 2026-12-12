"""Convert one glTF/GLB piece into USDZ with Blender (headless).

    blender -b --factory-startup -noaudio --python tools/remix/export_usdz.py -- IN.gltf OUT.usdz

The USDZ is Y up, metres (metersPerUnit = 1), with UsdPreviewSurface materials and
the textures packed inside the archive. Keep cameras, lights and the selected animation.
"""
import json
import math
import sys
from itertools import chain
from pathlib import Path

import bpy


def restore_gears():
    # Each shaft has its own clip. glTF import selects the first clip and
    # stashes the other shafts on muted tracks. Don't choose between takes.
    for obj in bpy.data.objects:
        anim = obj.animation_data
        if not anim or anim.action or len(anim.nla_tracks) != 1:
            continue
        track = anim.nla_tracks[0]
        if not track.mute or len(track.strips) != 1:
            continue
        strip = track.strips[0]
        if strip.action:
            anim.action = strip.action
            if getattr(strip, "action_slot", None):
                anim.action_slot = strip.action_slot


def set_playback_range(scene):
    # Sample the actions selected by the importer, not Blender's default
    # frames 1–250. In particular, a launch at t=0 must include frame zero.
    owners = chain(bpy.data.objects, bpy.data.shape_keys, bpy.data.cameras,
                   bpy.data.lights, bpy.data.materials,
                   (m.node_tree for m in bpy.data.materials if m.node_tree))
    ranges = [o.animation_data.action.frame_range for o in owners
              if o.animation_data and o.animation_data.action]
    if not ranges:
        return
    # Float32 seconds converted to frame numbers can just miss an integer.
    first = math.floor(min(lo for lo, _ in ranges) + 0.0001)
    last = math.ceil(max(hi for _, hi in ranges) - 0.0001)
    scene.frame_end = last
    scene.frame_start = first
    if (scene.frame_start, scene.frame_end) != (first, last):
        raise ValueError("Animation range exceeds Blender's scene limits")


class PreserveHold(bpy.types.USDHook):
    bl_idname = "LOOPFUNDER_USD_preserve_hold"
    bl_label = "Preserve final pose"
    complete = False

    @staticmethod
    def on_export(context):
        stage = context.get_stage()
        end = stage.GetEndTimeCode()
        for prim in stage.Traverse():
            for attr in prim.GetAuthoredAttributes():
                if not attr.GetName().startswith("xformOp:") or attr.GetNumTimeSamples() < 2:
                    continue
                # Sparse export omits repeated keys. RealityKit ends the clip
                # at its last sample even if the stage runs longer.
                if attr.GetTimeSamples()[-1] < end:
                    attr.Set(attr.Get(end), end)
        PreserveHold.complete = True
        return True


def load_gltf(src):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=src)
    if bpy.data.actions:
        project = Path(__file__).with_name("project.json")
        if project.is_file() and json.loads(project.read_text(encoding="utf-8")).get("slug") == "gear-museum":
            restore_gears()
        set_playback_range(bpy.context.scene)


def export_usdz(dst):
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
        # Interpolate quaternions across the ±180° seam. Linear interpolation
        # of Euler angles can send a shaft backwards between correct keys.
        xform_op_mode="TOS" if bpy.data.actions else "TRS",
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
    if not bpy.data.actions:
        bpy.ops.wm.usd_export(**export_kwargs)
        return
    bpy.utils.register_class(PreserveHold)
    try:
        bpy.ops.wm.usd_export(**export_kwargs)
        if not PreserveHold.complete:
            raise RuntimeError("Blender did not finish the USD animation pass")
    finally:
        bpy.utils.unregister_class(PreserveHold)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 2 or not args[1].endswith(".usdz"):
        sys.exit("usage: ... -- IN.gltf OUT.usdz")
    src, dst = args

    load_gltf(src)
    export_usdz(dst)
    print("USDZ_WRITTEN", dst)
