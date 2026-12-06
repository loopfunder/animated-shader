"""Deterministic Blender 5.3.0 builder for a004: Rigged Botanical Bloom."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a004_{name}.png"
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


def apply_bevel(obj, width=0.006, segments=2):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    obj.select_set(False)


def add_gltf_thickness_group(nt, thickness_val: float):
    ng = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    ng.interface.new_socket(name="Thickness", in_out="INPUT", socket_type="NodeSocketFloat")
    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.inputs["Thickness"].default_value = thickness_val
    return grp


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 48

    def clay_albedo(x, y, w, h):
        speck = int(10 * math.sin(x * 0.55) * math.cos(y * 0.4))
        return (176 + speck, 92 + speck // 2, 62 + speck // 3, 255)

    def petal_albedo(x, y, w, h):
        vein = int(18 * math.sin(x * 0.35 + 0.4 * math.sin(y * 0.15)))
        return (148 + vein, 42 + vein // 2, 118 + vein, 255)

    def petal_normal(x, y, w, h):
        nx = 128 + int(22 * math.cos(x * 0.35))
        ny = 128 + int(12 * math.sin(y * 0.25))
        return (nx, ny, 248, 255)

    img_clay = load_temp_png("clay_albedo", make_png_bytes(128, 128, clay_albedo), "sRGB")
    img_petal = load_temp_png("petal_albedo", make_png_bytes(128, 128, petal_albedo), "sRGB")
    img_pnorm = load_temp_png("petal_normal", make_png_bytes(128, 128, petal_normal), "Non-Color")

    # Terracotta Pot Material
    mat_pot = bpy.data.materials.new("TerracottaPot")
    mat_pot.use_nodes = True
    mat_pot.use_backface_culling = True
    pnt = mat_pot.node_tree
    pbsdf = pnt.nodes["Principled BSDF"]
    pbsdf.inputs["Roughness"].default_value = 0.78
    ptex = pnt.nodes.new("ShaderNodeTexImage")
    ptex.image = img_clay
    pnt.links.new(ptex.outputs["Color"], pbsdf.inputs["Base Color"])

    # Stem Green Material
    mat_stem = bpy.data.materials.new("BotanicalStem")
    mat_stem.use_nodes = True
    mat_stem.use_backface_culling = True
    sbsdf = mat_stem.node_tree.nodes["Principled BSDF"]
    sbsdf.inputs["Base Color"].default_value = (0.14, 0.36, 0.16, 1.0)
    sbsdf.inputs["Roughness"].default_value = 0.55

    # Velvet Sheen Petal Material
    mat_petal = bpy.data.materials.new("VelvetPetal")
    mat_petal.use_nodes = True
    mat_petal.use_backface_culling = True
    vnt = mat_petal.node_tree
    vbsdf = vnt.nodes["Principled BSDF"]
    vbsdf.inputs["Roughness"].default_value = 0.72
    vbsdf.inputs["Sheen Weight"].default_value = 1.0
    vbsdf.inputs["Sheen Roughness"].default_value = 0.38
    vbsdf.inputs["Sheen Tint"].default_value = (0.98, 0.74, 0.94, 1.0)
    vt = vnt.nodes.new("ShaderNodeTexImage")
    vt.image = img_petal
    vnt.links.new(vt.outputs["Color"], vbsdf.inputs["Base Color"])
    vntex = vnt.nodes.new("ShaderNodeTexImage")
    vntex.image = img_pnorm
    vnmap = vnt.nodes.new("ShaderNodeNormalMap")
    vnmap.inputs["Strength"].default_value = 0.4
    vnt.links.new(vntex.outputs["Color"], vnmap.inputs["Color"])
    vnt.links.new(vnmap.outputs["Normal"], vbsdf.inputs["Normal"])

    # Volumetric Glass Dew-Drop Core
    mat_dew = bpy.data.materials.new("DewDropCore")
    mat_dew.use_nodes = True
    mat_dew.use_backface_culling = True
    dnt = mat_dew.node_tree
    dbsdf = dnt.nodes["Principled BSDF"]
    dbsdf.inputs["Base Color"].default_value = (0.90, 0.98, 1.0, 1.0)
    dbsdf.inputs["Roughness"].default_value = 0.05
    dbsdf.inputs["IOR"].default_value = 1.49
    dbsdf.inputs["Transmission Weight"].default_value = 0.92
    add_gltf_thickness_group(dnt, 0.16)
    dvol = dnt.nodes.new("ShaderNodeVolumeAbsorption")
    dvol.inputs["Color"].default_value = (0.55, 0.88, 0.98, 1.0)
    dvol.inputs["Density"].default_value = 2.0
    dnt.links.new(dvol.outputs["Volume"], dnt.nodes["Material Output"].inputs["Volume"])

    # Grounded Terracotta Pot (Z = 0.0 .. 0.28)
    bpy.ops.mesh.primitive_cone_add(vertices=28, radius1=0.14, radius2=0.20, depth=0.26, location=(0, 0, 0.13))
    pot = bpy.context.active_object
    pot.name = "TerracottaPot"
    apply_bevel(pot, 0.008, 2)
    pot.data.materials.append(mat_pot)
    set_smooth_and_uv(pot)

    # Rigged Botanical Stem + Calyx + 6 Overlapping Petals + Dew Orb
    # Stem base seated 0.008m into pot top (pot top Z = 0.26 -> stem Z = 0.252 .. 0.64)
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.026, depth=0.39, location=(0, 0, 0.447))
    stem = bpy.context.active_object
    stem.data.materials.append(mat_stem)
    set_smooth_and_uv(stem)

    bpy.ops.mesh.primitive_cone_add(vertices=18, radius1=0.028, radius2=0.085, depth=0.10, location=(0, 0, 0.66))
    calyx = bpy.context.active_object
    apply_bevel(calyx, 0.004, 2)
    calyx.data.materials.append(mat_stem)
    set_smooth_and_uv(calyx)

    # Dew-drop orb seated inside calyx (Z = 0.66 .. 0.78)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.065, location=(0, 0, 0.72))
    dew = bpy.context.active_object
    dew.data.materials.append(mat_dew)
    set_smooth_and_uv(dew)

    # 6 Petals overlapping calyx rim
    petal_objs = []
    for i in range(6):
        ang = i * (math.tau / 6.0)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
        pet = bpy.context.active_object
        pet.scale = (0.09, 0.024, 0.22)
        bpy.context.view_layer.objects.active = pet
        bpy.ops.object.transform_apply(scale=True)
        # Subdivide for smooth skinning bend
        sub = pet.modifiers.new("Sub", "SUBSURF")
        sub.levels = 2
        sub.render_levels = 2
        bpy.ops.object.modifier_apply(modifier=sub.name)
        pet.location = (0.075 * math.cos(ang), 0.075 * math.sin(ang), 0.76)
        pet.rotation_euler = (0.38 * math.sin(ang), -0.38 * math.cos(ang), ang + math.pi * 0.5)
        bpy.ops.object.transform_apply(location=True, rotation=True)
        pet.data.materials.append(mat_petal)
        set_smooth_and_uv(pet)
        petal_objs.append((i, ang, pet))

    # Create Armature: StemBase -> StemMid -> Calyx -> Petal_0..5
    arm_data = bpy.data.armatures.new("BloomArmature")
    arm_obj = bpy.data.objects.new("BloomArmature", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b_base = arm_data.edit_bones.new("StemBase")
    b_base.head = (0, 0, 0.25)
    b_base.tail = (0, 0, 0.45)
    b_mid = arm_data.edit_bones.new("StemMid")
    b_mid.head = (0, 0, 0.42)
    b_mid.tail = (0, 0, 0.66)
    b_mid.parent = b_base
    b_calyx = arm_data.edit_bones.new("CalyxHead")
    b_calyx.head = (0, 0, 0.66)
    b_calyx.tail = (0, 0, 0.76)
    b_calyx.parent = b_mid

    for i, ang, _ in petal_objs:
        bp = arm_data.edit_bones.new(f"Petal_{i}")
        bp.head = (0.055 * math.cos(ang), 0.055 * math.sin(ang), 0.67)
        bp.tail = (0.14 * math.cos(ang), 0.14 * math.sin(ang), 0.86)
        bp.parent = b_calyx
    bpy.ops.object.mode_set(mode="OBJECT")

    # Assign vertex groups before joining into one skinned mesh
    vg_sb = stem.vertex_groups.new(name="StemBase")
    vg_sm = stem.vertex_groups.new(name="StemMid")
    for v in stem.data.vertices:
        if v.co.z < 0.42:
            vg_sb.add([v.index], 1.0, "REPLACE")
        else:
            vg_sm.add([v.index], 1.0, "REPLACE")

    for obj in (calyx, dew):
        vg_c = obj.vertex_groups.new(name="CalyxHead")
        vg_c.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")

    for i, _, pet in petal_objs:
        vg_p = pet.vertex_groups.new(name=f"Petal_{i}")
        vg_c = pet.vertex_groups.new(name="CalyxHead")
        for v in pet.data.vertices:
            if v.co.z <= 0.69:
                vg_c.add([v.index], 1.0, "REPLACE")
            else:
                vg_p.add([v.index], 1.0, "REPLACE")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in [stem, calyx, dew] + [p for _, _, p in petal_objs]:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = stem
    bpy.ops.object.join()
    bloom_mesh = bpy.context.active_object
    bloom_mesh.name = "BotanicalBloomMesh"
    bloom_mesh.parent = arm_obj
    mod_arm = bloom_mesh.modifiers.new("Armature", "ARMATURE")
    mod_arm.object = arm_obj

    # Animate blooming & stem sway across frames 1..48
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pb_mid = arm_obj.pose.bones["StemMid"]
    pb_mid.rotation_mode = "XYZ"
    petal_pbs = [arm_obj.pose.bones[f"Petal_{i}"] for i in range(6)]
    for pb in petal_pbs:
        pb.rotation_mode = "XYZ"

    for frame, sway, open_ang in ((1, 0.0, -0.22), (24, 0.14, 0.42), (48, 0.0, -0.22)):
        pb_mid.rotation_euler = (sway, 0.05 * sway, 0.0)
        pb_mid.keyframe_insert(data_path="rotation_euler", frame=frame)
        for pb in petal_pbs:
            pb.rotation_euler = (open_ang, 0.0, 0.0)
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
