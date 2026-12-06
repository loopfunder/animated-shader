"""Deterministic Blender 5.3.0 builder for a005: Optical Gimbal Telescope."""
import base64
import json
import math
import mimetypes
import pathlib
import struct
import sys
import tempfile
import zlib
from urllib.parse import unquote

import bmesh
import bpy
from mathutils import Vector

OUT_PATH = pathlib.Path(sys.argv[sys.argv.index("--") + 1]).resolve() if "--" in sys.argv else pathlib.Path(__file__).with_name("part.gltf")


def make_png_bytes(width: int, height: int, pixel_fn) -> bytes:
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            r, g, b, a = pixel_fn(x, y, width, height)
            raw.extend((r & 255, g & 255, b & 255, a & 255))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), 6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def load_temp_png(name: str, data: bytes, colorspace: str = "sRGB"):
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a005_{name}.png"
    tmp.write_bytes(data)
    img = bpy.data.images.load(str(tmp), check_existing=False)
    img.name = name
    img.colorspace_settings.name = colorspace
    img.pack()
    tmp.unlink(missing_ok=True)
    return img


def ensure_outward_normals(obj):
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()


def set_smooth_and_uv(obj):
    ensure_outward_normals(obj)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    if not obj.data.uv_layers:
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.02)
        bpy.ops.object.mode_set(mode="OBJECT")
        obj.select_set(False)


def apply_bevel(obj, width=0.005, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 48

    def brass_albedo(x, y, w, h):
        ring = int(10 * math.sin(y * 0.8))
        return (196 + ring, 148 + ring // 2, 62 + ring // 3, 255)

    def enamel_normal(x, y, w, h):
        nx = 128 + int(14 * math.sin(x * 0.6))
        ny = 128 + int(14 * math.cos(y * 0.6))
        return (nx, ny, 248, 255)

    img_brass = load_temp_png("brass_albedo", make_png_bytes(128, 128, brass_albedo), "sRGB")
    img_enorm = load_temp_png("enamel_normal", make_png_bytes(128, 128, enamel_normal), "Non-Color")

    # Polished Brass Material
    mat_brass = bpy.data.materials.new("OpticalBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bnt = mat_brass.node_tree
    bbsdf = bnt.nodes["Principled BSDF"]
    bbsdf.inputs["Metallic"].default_value = 0.92
    bbsdf.inputs["Roughness"].default_value = 0.22
    bt = bnt.nodes.new("ShaderNodeTexImage")
    bt.image = img_brass
    bnt.links.new(bt.outputs["Color"], bbsdf.inputs["Base Color"])

    # Dark Enamel Tripod Material (Clearcoat + Normal Map)
    mat_enamel = bpy.data.materials.new("CrackleEnamel")
    mat_enamel.use_nodes = True
    mat_enamel.use_backface_culling = True
    ent = mat_enamel.node_tree
    ebsdf = ent.nodes["Principled BSDF"]
    ebsdf.inputs["Base Color"].default_value = (0.08, 0.10, 0.13, 1.0)
    ebsdf.inputs["Metallic"].default_value = 0.25
    ebsdf.inputs["Roughness"].default_value = 0.36
    ebsdf.inputs["Coat Weight"].default_value = 0.75
    ebsdf.inputs["Coat Roughness"].default_value = 0.12
    et = ent.nodes.new("ShaderNodeTexImage")
    et.image = img_enorm
    enmap = ent.nodes.new("ShaderNodeNormalMap")
    enmap.inputs["Strength"].default_value = 0.35
    ent.links.new(et.outputs["Color"], enmap.inputs["Color"])
    ent.links.new(enmap.outputs["Normal"], ebsdf.inputs["Normal"])

    # Crown Glass Objective Lens (Transmission + IOR)
    mat_lens = bpy.data.materials.new("ObjectiveGlass")
    mat_lens.use_nodes = True
    mat_lens.use_backface_culling = True
    lbsdf = mat_lens.node_tree.nodes["Principled BSDF"]
    lbsdf.inputs["Base Color"].default_value = (0.90, 0.97, 1.0, 1.0)
    lbsdf.inputs["Roughness"].default_value = 0.03
    lbsdf.inputs["IOR"].default_value = 1.52
    lbsdf.inputs["Transmission Weight"].default_value = 0.96

    # Grounded Tripod Base (Z = 0.0 .. 0.42)
    tripod_parts = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.22, depth=0.04, location=(0, 0, 0.02))
    ring_base = bpy.context.active_object
    apply_bevel(ring_base, 0.005, 2)
    tripod_parts.append(ring_base)

    for i in range(3):
        ang = i * (math.tau / 3.0)
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.020, depth=0.42, location=(0.11 * math.cos(ang), 0.11 * math.sin(ang), 0.20))
        leg = bpy.context.active_object
        leg.rotation_euler = (0.42 * math.sin(ang), -0.42 * math.cos(ang), 0)
        bpy.context.view_layer.objects.active = leg
        bpy.ops.object.transform_apply(rotation=True)
        apply_bevel(leg, 0.003, 2)
        tripod_parts.append(leg)

    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.055, depth=0.14, location=(0, 0, 0.38))
    hub = bpy.context.active_object
    apply_bevel(hub, 0.005, 2)
    tripod_parts.append(hub)

    for obj in tripod_parts:
        obj.data.materials.append(mat_enamel)
        set_smooth_and_uv(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in tripod_parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = ring_base
    bpy.ops.object.join()
    tripod = bpy.context.active_object
    tripod.name = "TripodPier"
    bpy.ops.object.transform_apply(location=True)

    # Azimuth Yoke (Z = 0.42 .. 0.64, origin at (0, 0, 0.45), overlaps hub)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.052, depth=0.08, location=(0, 0, 0.45))
    yoke_base = bpy.context.active_object
    apply_bevel(yoke_base, 0.004, 2)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.465))
    crossbar = bpy.context.active_object
    crossbar.scale = (0.24, 0.055, 0.04)
    bpy.context.view_layer.objects.active = crossbar
    bpy.ops.object.transform_apply(scale=True)
    apply_bevel(crossbar, 0.004, 2)
    yoke_objs = [yoke_base, crossbar]
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sign * 0.10, 0, 0.545))
        arm = bpy.context.active_object
        arm.scale = (0.032, 0.052, 0.19)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.transform_apply(scale=True)
        apply_bevel(arm, 0.004, 2)
        yoke_objs.append(arm)
    bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.022, depth=0.25, location=(0, 0, 0.61), rotation=(0, math.pi * 0.5, 0))
    trunnion = bpy.context.active_object
    bpy.context.view_layer.objects.active = trunnion
    bpy.ops.object.transform_apply(rotation=True)
    yoke_objs.append(trunnion)

    for obj in yoke_objs:
        obj.data.materials.append(mat_brass)
        set_smooth_and_uv(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in yoke_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = yoke_base
    bpy.ops.object.join()
    yoke = bpy.context.active_object
    yoke.name = "AzimuthYoke"
    yoke.parent = tripod

    # Optical Brass Tube Assembly (pivots around local (0, 0, 0.16) = world (0, 0, 0.61))
    tube_pivot = bpy.data.objects.new("PitchPivot", None)
    tube_pivot.location = (0, 0, 0.16)
    scene.collection.objects.link(tube_pivot)
    tube_pivot.parent = yoke

    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.068, depth=0.52, location=(0, 0, 0), rotation=(math.pi * 0.5, 0, 0))
    tube = bpy.context.active_object
    bpy.context.view_layer.objects.active = tube
    bpy.ops.object.transform_apply(rotation=True)
    apply_bevel(tube, 0.005, 2)
    tube.data.materials.append(mat_brass)
    set_smooth_and_uv(tube)

    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.042, depth=0.16, location=(0, -0.28, 0), rotation=(math.pi * 0.5, 0, 0))
    eyepiece = bpy.context.active_object
    bpy.context.view_layer.objects.active = eyepiece
    bpy.ops.object.transform_apply(rotation=True)
    apply_bevel(eyepiece, 0.004, 2)
    eyepiece.data.materials.append(mat_enamel)
    set_smooth_and_uv(eyepiece)

    bpy.ops.object.select_all(action="DESELECT")
    tube.select_set(True)
    eyepiece.select_set(True)
    bpy.context.view_layer.objects.active = tube
    bpy.ops.object.join()
    scope_body = bpy.context.active_object
    scope_body.name = "TelescopeTube"
    scope_body.parent = tube_pivot

    # Biconvex Ground Glass Objective Lens seated inside front collar (y = +0.23)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.064, location=(0, 0.235, 0))
    lens = bpy.context.active_object
    lens.name = "ObjectiveLens"
    lens.scale = (1.0, 0.35, 1.0)
    bpy.context.view_layer.objects.active = lens
    bpy.ops.object.transform_apply(scale=True)
    lens.data.materials.append(mat_lens)
    set_smooth_and_uv(lens)
    lens.parent = scope_body

    # Embedded Eyepiece Camera looking down +Y optical axis
    cd = bpy.data.cameras.new("EyepieceCam")
    cd.lens = 70.0
    cam = bpy.data.objects.new("EyepieceCam", cd)
    cam.location = (0, -0.36, 0)
    cam.rotation_euler = (math.pi * 0.5, 0, math.pi)
    scene.collection.objects.link(cam)
    cam.parent = scope_body

    # Forward Spot Light
    ld = bpy.data.lights.new("ScopeSpotLight", type="SPOT")
    ld.energy = 32.0
    ld.color = (0.95, 0.98, 1.0)
    ld.spot_size = math.radians(32)
    lobj = bpy.data.objects.new("ScopeSpotLight", ld)
    lobj.location = (0, 0.26, 0)
    lobj.rotation_euler = (-math.pi * 0.5, 0, 0)
    scene.collection.objects.link(lobj)
    lobj.parent = scope_body

    # Keyframe azimuth sweep + pitch tracking (frames 1..48)
    yoke.rotation_mode = "XYZ"
    tube_pivot.rotation_mode = "XYZ"
    for frame, az, pitch in ((1, -0.35, 0.18), (24, 0.35, 0.38), (48, -0.35, 0.18)):
        yoke.rotation_euler = (0.0, 0.0, az)
        yoke.keyframe_insert(data_path="rotation_euler", frame=frame)
        tube_pivot.rotation_euler = (pitch, 0.0, 0.0)
        tube_pivot.keyframe_insert(data_path="rotation_euler", frame=frame)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_gltf = pathlib.Path(tmpdir) / "part.gltf"
        bpy.ops.export_scene.gltf(
            filepath=str(tmp_gltf),
            export_format="GLTF_SEPARATE",
            export_apply=False,
            export_animations=True,
            export_skins=True,
            export_cameras=True,
            export_lights=True,
            export_normals=True,
            export_texcoords=True,
            export_materials="EXPORT",
            export_yup=True,
        )
        doc = json.loads(tmp_gltf.read_text(encoding="utf-8"))
        for buf in doc.get("buffers", []):
            uri = buf.get("uri", "")
            if uri and not uri.startswith("data:"):
                raw = (pathlib.Path(tmpdir) / unquote(uri)).read_bytes()
                buf["uri"] = "data:application/octet-stream;base64," + base64.b64encode(raw).decode("ascii")
        for img in doc.get("images", []):
            uri = img.get("uri", "")
            if uri and not uri.startswith("data:"):
                img_file = pathlib.Path(tmpdir) / unquote(uri)
                mime = img.get("mimeType") or mimetypes.guess_type(img_file.name)[0] or "image/png"
                img["uri"] = f"data:{mime};base64," + base64.b64encode(img_file.read_bytes()).decode("ascii")
        OUT_PATH.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    build()
