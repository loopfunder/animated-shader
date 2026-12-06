"""Deterministic Blender 5.3.0 builder for a002: Articulated Velvet Pendulum."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a002_{name}.png"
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


def apply_bevel(obj, width=0.008, segments=2):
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

    def walnut_albedo(x, y, w, h):
        grain = int(14 * math.sin(y * 0.35 + 1.2 * math.sin(x * 0.08)))
        return (72 + grain, 40 + grain // 2, 24 + grain // 3, 255)

    def velvet_albedo(x, y, w, h):
        weave = int(10 * math.sin(x * 0.9) * math.cos(y * 0.9))
        return (132 + weave, 22 + weave // 3, 38 + weave // 3, 255)

    def velvet_normal(x, y, w, h):
        nx = 128 + int(18 * math.sin(x * 0.9))
        ny = 128 + int(18 * math.cos(y * 0.9))
        return (nx, ny, 248, 255)

    img_walnut = load_temp_png("walnut_albedo", make_png_bytes(128, 128, walnut_albedo), "sRGB")
    img_velvet = load_temp_png("velvet_albedo", make_png_bytes(128, 128, velvet_albedo), "sRGB")
    img_vnorm = load_temp_png("velvet_normal", make_png_bytes(128, 128, velvet_normal), "Non-Color")

    # Lacquered Walnut Pedestal (Clearcoat)
    mat_walnut = bpy.data.materials.new("LacqueredWalnut")
    mat_walnut.use_nodes = True
    mat_walnut.use_backface_culling = True
    wnt = mat_walnut.node_tree
    wbsdf = wnt.nodes["Principled BSDF"]
    wbsdf.inputs["Roughness"].default_value = 0.24
    wbsdf.inputs["Coat Weight"].default_value = 0.85
    wbsdf.inputs["Coat Roughness"].default_value = 0.08
    wtex = wnt.nodes.new("ShaderNodeTexImage")
    wtex.image = img_walnut
    wnt.links.new(wtex.outputs["Color"], wbsdf.inputs["Base Color"])

    # Brass Frame Material
    mat_brass = bpy.data.materials.new("ClockworkBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bbsdf = mat_brass.node_tree.nodes["Principled BSDF"]
    bbsdf.inputs["Base Color"].default_value = (0.78, 0.58, 0.24, 1.0)
    bbsdf.inputs["Metallic"].default_value = 0.92
    bbsdf.inputs["Roughness"].default_value = 0.24

    # Crimson Velvet Sheen Material
    mat_velvet = bpy.data.materials.new("CrimsonVelvet")
    mat_velvet.use_nodes = True
    mat_velvet.use_backface_culling = True
    vnt = mat_velvet.node_tree
    vbsdf = vnt.nodes["Principled BSDF"]
    vbsdf.inputs["Roughness"].default_value = 0.82
    vbsdf.inputs["Sheen Weight"].default_value = 1.0
    vbsdf.inputs["Sheen Roughness"].default_value = 0.35
    vbsdf.inputs["Sheen Tint"].default_value = (0.96, 0.72, 0.76, 1.0)
    vtex = vnt.nodes.new("ShaderNodeTexImage")
    vtex.image = img_velvet
    vnt.links.new(vtex.outputs["Color"], vbsdf.inputs["Base Color"])
    vntex = vnt.nodes.new("ShaderNodeTexImage")
    vntex.image = img_vnorm
    vnmap = vnt.nodes.new("ShaderNodeNormalMap")
    vnmap.inputs["Strength"].default_value = 0.4
    vnt.links.new(vntex.outputs["Color"], vnmap.inputs["Color"])
    vnt.links.new(vnmap.outputs["Normal"], vbsdf.inputs["Normal"])

    # Walnut Pedestal (Z = 0.0 .. 0.12)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.06))
    pedestal = bpy.context.active_object
    pedestal.name = "WalnutPedestal"
    pedestal.scale = (0.56, 0.32, 0.12)
    bpy.context.view_layer.objects.active = pedestal
    bpy.ops.object.transform_apply(scale=True)
    apply_bevel(pedestal, 0.012, 3)
    pedestal.data.materials.append(mat_walnut)
    set_smooth_and_uv(pedestal)

    # Brass Pillars & Top Axle (overlapping pedestal top Z = 0.12 within 0.008m -> Z = 0.112 .. 0.90)
    brass_objs = []
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.022, depth=0.79, location=(sign * 0.21, 0, 0.507))
        pil = bpy.context.active_object
        apply_bevel(pil, 0.004, 2)
        brass_objs.append(pil)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.024, depth=0.48, location=(0, 0, 0.88), rotation=(0, math.pi * 0.5, 0))
    axle = bpy.context.active_object
    apply_bevel(axle, 0.004, 2)
    brass_objs.append(axle)

    for o in brass_objs:
        o.data.materials.append(mat_brass)
        set_smooth_and_uv(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in brass_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = brass_objs[0]
    bpy.ops.object.join()
    frame = bpy.context.active_object
    frame.name = "BrassArchFrame"

    # Build Velvet Pendulum Banner (Z = 0.26 .. 0.91, wrapped around axle at Z = 0.88)
    bm = bmesh.new()
    segs_z = 24
    segs_x = 8
    width = 0.18
    depth = 0.028
    z_top = 0.91
    z_bot = 0.26
    grid_front = []
    grid_back = []
    for iz in range(segs_z + 1):
        t = iz / segs_z
        z = z_top - t * (z_top - z_bot)
        w_cur = width * (0.85 + 0.20 * math.sin(t * math.pi))
        row_f = []
        row_b = []
        for ix in range(segs_x + 1):
            u = (ix / segs_x) - 0.5
            x = u * w_cur
            y_off = 0.008 * math.sin(u * math.pi * 3.0) * t
            row_f.append(bm.verts.new((x, -depth * 0.5 + y_off, z)))
            row_b.append(bm.verts.new((x, depth * 0.5 + y_off, z)))
        grid_front.append(row_f)
        grid_back.append(row_b)
    for iz in range(segs_z):
        for ix in range(segs_x):
            bm.faces.new((grid_front[iz][ix], grid_front[iz][ix + 1], grid_front[iz + 1][ix + 1], grid_front[iz + 1][ix]))
            bm.faces.new((grid_back[iz][ix + 1], grid_back[iz][ix], grid_back[iz + 1][ix], grid_back[iz + 1][ix + 1]))
    for ix in range(segs_x):
        bm.faces.new((grid_back[0][ix], grid_back[0][ix + 1], grid_front[0][ix + 1], grid_front[0][ix]))
        bm.faces.new((grid_front[segs_z][ix], grid_front[segs_z][ix + 1], grid_back[segs_z][ix + 1], grid_back[segs_z][ix]))
    for iz in range(segs_z):
        bm.faces.new((grid_back[iz][0], grid_front[iz][0], grid_front[iz + 1][0], grid_back[iz + 1][0]))
        bm.faces.new((grid_front[iz][segs_x], grid_back[iz][segs_x], grid_back[iz + 1][segs_x], grid_front[iz + 1][segs_x]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me_banner = bpy.data.meshes.new("VelvetBannerMesh")
    bm.to_mesh(me_banner)
    bm.free()
    banner = bpy.data.objects.new("VelvetBanner", me_banner)
    scene.collection.objects.link(banner)
    banner.data.materials.append(mat_velvet)
    set_smooth_and_uv(banner)

    # Create 3-bone Armature anchored at Z = 0.88 (pivot)
    arm_data = bpy.data.armatures.new("PendulumArmature")
    arm_obj = bpy.data.objects.new("PendulumArmature", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b1 = arm_data.edit_bones.new("BoneTop")
    b1.head = (0, 0, 0.88)
    b1.tail = (0, 0, 0.66)
    b2 = arm_data.edit_bones.new("BoneMid")
    b2.head = (0, 0, 0.66)
    b2.tail = (0, 0, 0.44)
    b2.parent = b1
    b3 = arm_data.edit_bones.new("BoneTip")
    b3.head = (0, 0, 0.44)
    b3.tail = (0, 0, 0.24)
    b3.parent = b2
    bpy.ops.object.mode_set(mode="OBJECT")

    # Assign vertex weights to banner
    vg1 = banner.vertex_groups.new(name="BoneTop")
    vg2 = banner.vertex_groups.new(name="BoneMid")
    vg3 = banner.vertex_groups.new(name="BoneTip")
    for v in banner.data.vertices:
        z = v.co.z
        if z >= 0.72:
            vg1.add([v.index], 1.0, "REPLACE")
        elif z >= 0.56:
            w2 = (0.72 - z) / 0.16
            vg1.add([v.index], 1.0 - w2, "REPLACE")
            vg2.add([v.index], w2, "REPLACE")
        elif z >= 0.42:
            vg2.add([v.index], 1.0, "REPLACE")
        elif z >= 0.30:
            w3 = (0.42 - z) / 0.12
            vg2.add([v.index], 1.0 - w3, "REPLACE")
            vg3.add([v.index], w3, "REPLACE")
        else:
            vg3.add([v.index], 1.0, "REPLACE")

    banner.parent = arm_obj
    mod_arm = banner.modifiers.new("Armature", "ARMATURE")
    mod_arm.object = arm_obj

    # Animate swinging pose across frames 1..48
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb1 = arm_obj.pose.bones["BoneTop"]
    pb2 = arm_obj.pose.bones["BoneMid"]
    pb3 = arm_obj.pose.bones["BoneTip"]
    for pb in (pb1, pb2, pb3):
        pb.rotation_mode = "XYZ"

    keyframes = [
        (1, 0.0, 0.0, 0.0),
        (12, 0.28, 0.18, 0.22),
        (24, 0.0, 0.10, 0.14),
        (36, -0.28, -0.18, -0.22),
        (48, 0.0, 0.0, 0.0),
    ]
    for frame, r1, r2, r3 in keyframes:
        pb1.rotation_euler = (r1, 0.0, 0.0)
        pb2.rotation_euler = (r2, 0.0, 0.0)
        pb3.rotation_euler = (r3, 0.0, 0.0)
        for pb in (pb1, pb2, pb3):
            pb.keyframe_insert(data_path="rotation_euler", frame=frame)
    bpy.ops.object.mode_set(mode="OBJECT")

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
