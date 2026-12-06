"""Deterministic Blender 5.3.0 builder for a008: Hydro-Kinetic Lens Orrery (All 7 Features)."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a008_{name}.png"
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

    def slate_albedo(x, y, w, h):
        v = int(8 * math.sin(x * 0.25 + y * 0.15))
        return (42 + v, 48 + v, 58 + v, 255)

    def indigo_velvet_albedo(x, y, w, h):
        v = int(12 * math.sin(x * 0.85) * math.cos(y * 0.85))
        return (36 + v // 2, 46 + v // 2, 128 + v, 255)

    def velvet_normal(x, y, w, h):
        nx = 128 + int(18 * math.sin(x * 0.85))
        ny = 128 + int(18 * math.cos(y * 0.85))
        return (nx, ny, 248, 255)

    img_slate = load_temp_png("slate", make_png_bytes(128, 128, slate_albedo), "sRGB")
    img_velvet = load_temp_png("indigo_velvet", make_png_bytes(128, 128, indigo_velvet_albedo), "sRGB")
    img_vnorm = load_temp_png("velvet_norm", make_png_bytes(128, 128, velvet_normal), "Non-Color")

    # Slate Astrolabe Base
    mat_slate = bpy.data.materials.new("AstrolabeSlate")
    mat_slate.use_nodes = True
    mat_slate.use_backface_culling = True
    snt = mat_slate.node_tree
    sbsdf = snt.nodes["Principled BSDF"]
    sbsdf.inputs["Roughness"].default_value = 0.52
    st = snt.nodes.new("ShaderNodeTexImage")
    st.image = img_slate
    snt.links.new(st.outputs["Color"], sbsdf.inputs["Base Color"])

    # Indigo Velvet Collar (Sheen)
    mat_velvet = bpy.data.materials.new("IndigoVelvet")
    mat_velvet.use_nodes = True
    mat_velvet.use_backface_culling = True
    vnt = mat_velvet.node_tree
    vbsdf = vnt.nodes["Principled BSDF"]
    vbsdf.inputs["Roughness"].default_value = 0.78
    vbsdf.inputs["Sheen Weight"].default_value = 1.0
    vbsdf.inputs["Sheen Roughness"].default_value = 0.36
    vbsdf.inputs["Sheen Tint"].default_value = (0.68, 0.82, 1.0, 1.0)
    vt = vnt.nodes.new("ShaderNodeTexImage")
    vt.image = img_velvet
    vnt.links.new(vt.outputs["Color"], vbsdf.inputs["Base Color"])
    vntex = vnt.nodes.new("ShaderNodeTexImage")
    vntex.image = img_vnorm
    vnmap = vnt.nodes.new("ShaderNodeNormalMap")
    vnmap.inputs["Strength"].default_value = 0.38
    vnt.links.new(vntex.outputs["Color"], vnmap.inputs["Color"])
    vnt.links.new(vnmap.outputs["Normal"], vbsdf.inputs["Normal"])

    # Brass Articulated Arm Material
    mat_brass = bpy.data.materials.new("OrreryBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bbsdf = mat_brass.node_tree.nodes["Principled BSDF"]
    bbsdf.inputs["Base Color"].default_value = (0.85, 0.66, 0.30, 1.0)
    bbsdf.inputs["Metallic"].default_value = 0.92
    bbsdf.inputs["Roughness"].default_value = 0.22
    bbsdf.inputs["Coat Weight"].default_value = 0.5

    # Volumetric Sapphire-Teal Glass Lens Orb (Transmission + Volume + IOR)
    mat_lens = bpy.data.materials.new("HydroLensGlass")
    mat_lens.use_nodes = True
    mat_lens.use_backface_culling = True
    lnt = mat_lens.node_tree
    lbsdf = lnt.nodes["Principled BSDF"]
    lbsdf.inputs["Base Color"].default_value = (0.88, 0.98, 1.0, 1.0)
    lbsdf.inputs["Roughness"].default_value = 0.04
    lbsdf.inputs["IOR"].default_value = 1.48
    lbsdf.inputs["Transmission Weight"].default_value = 0.94
    add_gltf_thickness_group(lnt, 0.30)
    lvol = lnt.nodes.new("ShaderNodeVolumeAbsorption")
    lvol.inputs["Color"].default_value = (0.20, 0.78, 0.94, 1.0)
    lvol.inputs["Density"].default_value = 2.2
    lnt.links.new(lvol.outputs["Volume"], lnt.nodes["Material Output"].inputs["Volume"])

    # Emissive Core Bead
    mat_core = bpy.data.materials.new("OrreryCoreEmissive")
    mat_core.use_nodes = True
    mat_core.use_backface_culling = True
    cbsdf = mat_core.node_tree.nodes["Principled BSDF"]
    cbsdf.inputs["Base Color"].default_value = (0.85, 0.98, 1.0, 1.0)
    cbsdf.inputs["Emission Color"].default_value = (0.38, 0.92, 1.0, 1.0)
    cbsdf.inputs["Emission Strength"].default_value = 3.5

    # Grounded Slate Astrolabe Base (Z = 0.0 .. 0.14)
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.30, depth=0.14, location=(0, 0, 0.07))
    base = bpy.context.active_object
    base.name = "AstrolabeBase"
    bpy.ops.object.transform_apply(location=True)
    apply_bevel(base, 0.010, 3)
    base.data.materials.append(mat_slate)
    set_smooth_and_uv(base)

    # Indigo Velvet Collar seated on base (base top Z = 0.14 -> min_z = 0.132)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.18, minor_radius=0.042, major_segments=32, minor_segments=14, location=(0, 0, 0.174))
    velvet_ring = bpy.context.active_object
    velvet_ring.name = "VelvetCollarRing"
    velvet_ring.data.materials.append(mat_velvet)
    set_smooth_and_uv(velvet_ring)
    velvet_ring.parent = base

    # 3-Bone Articulated Orrery Arm + Cradle + Volumetric Glass Orb + Inner Core
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.068, depth=0.11, location=(0, 0, 0.187))
    hub = bpy.context.active_object
    apply_bevel(hub, 0.005, 2)
    hub.data.materials.append(mat_brass)
    set_smooth_and_uv(hub)

    bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.036, depth=0.28, location=(0, 0, 0.374))
    arm_seg = bpy.context.active_object
    apply_bevel(arm_seg, 0.004, 2)
    arm_seg.data.materials.append(mat_brass)
    set_smooth_and_uv(arm_seg)

    # Connecting cup from arm_seg top (0.514) -> cup Z = 0.506 .. 0.566
    bpy.ops.mesh.primitive_cone_add(vertices=20, radius1=0.042, radius2=0.115, depth=0.06, location=(0, 0, 0.536))
    cup = bpy.context.active_object
    cup.data.materials.append(mat_brass)
    set_smooth_and_uv(cup)

    bpy.ops.mesh.primitive_torus_add(major_radius=0.125, minor_radius=0.022, major_segments=28, minor_segments=12, location=(0, 0, 0.568))
    cradle_ring = bpy.context.active_object
    cradle_ring.data.materials.append(mat_brass)
    set_smooth_and_uv(cradle_ring)

    # Volumetric Lens Orb seated inside cup & cradle ring (center 0.64 -> touches cradle & cup rim)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=28, ring_count=18, radius=0.135, location=(0, 0, 0.64))
    orb = bpy.context.active_object
    orb.data.materials.append(mat_lens)
    set_smooth_and_uv(orb)

    # Inner glowing core seated 0.008m into cup top face (0.566) -> Z = 0.558 .. 0.654
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.048, location=(0, 0, 0.606))
    core = bpy.context.active_object
    core.data.materials.append(mat_core)
    set_smooth_and_uv(core)

    # 3-Bone Armature: BaseCollar -> ArmLower -> CradleHead
    arm_data = bpy.data.armatures.new("OrreryArmature")
    arm_obj = bpy.data.objects.new("OrreryArmature", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b0 = arm_data.edit_bones.new("BaseCollar")
    b0.head = (0, 0, 0.12)
    b0.tail = (0, 0, 0.24)
    b1 = arm_data.edit_bones.new("ArmLower")
    b1.head = (0, 0, 0.24)
    b1.tail = (0, 0, 0.51)
    b1.parent = b0
    b2 = arm_data.edit_bones.new("CradleHead")
    b2.head = (0, 0, 0.51)
    b2.tail = (0, 0, 0.74)
    b2.parent = b1
    bpy.ops.object.mode_set(mode="OBJECT")

    for obj, gname in ((hub, "BaseCollar"), (arm_seg, "ArmLower"), (cradle_ring, "CradleHead"), (cup, "CradleHead"), (orb, "CradleHead"), (core, "CradleHead")):
        vg = obj.vertex_groups.new(name=gname)
        vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in (hub, arm_seg, cradle_ring, cup, orb, core):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = hub
    bpy.ops.object.join()
    orrery_mesh = bpy.context.active_object
    orrery_mesh.name = "OrreryKineticAssembly"
    orrery_mesh.parent = arm_obj
    mod_arm = orrery_mesh.modifiers.new("Armature", "ARMATURE")
    mod_arm.object = arm_obj

    # Embedded Orrery Camera + Core Point Light
    cd = bpy.data.cameras.new("OrreryCam")
    cd.lens = 52.0
    cam = bpy.data.objects.new("OrreryCam", cd)
    cam.location = (0.78, -0.82, 0.68)
    cam.rotation_euler = (Vector((0, 0, 0.42)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    cam.parent = base

    ld = bpy.data.lights.new("OrreryPointLight", type="POINT")
    ld.energy = 22.0
    ld.color = (0.45, 0.90, 1.0)
    lobj = bpy.data.objects.new("OrreryPointLight", ld)
    lobj.location = (0, 0, 0.65)
    scene.collection.objects.link(lobj)
    lobj.parent = base

    # Keyframe skeletal animation (frames 1..48)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    p0 = arm_obj.pose.bones["BaseCollar"]
    p1 = arm_obj.pose.bones["ArmLower"]
    p2 = arm_obj.pose.bones["CradleHead"]
    for pb in (p0, p1, p2):
        pb.rotation_mode = "XYZ"

    for frame, yaw, tilt1, tilt2 in (
        (1, 0.0, 0.0, 0.0),
        (16, 0.75, 0.16, -0.18),
        (24, 1.10, 0.22, -0.24),
        (36, -0.60, -0.14, 0.16),
        (48, 0.0, 0.0, 0.0),
    ):
        p0.rotation_euler = (0.0, yaw, 0.0)
        p1.rotation_euler = (tilt1, 0.0, 0.0)
        p2.rotation_euler = (tilt2, 0.0, 0.0)
        for pb in (p0, p1, p2):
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
