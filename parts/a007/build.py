"""Deterministic Blender 5.3.0 builder for a007: Velvet Cushion Reliquary."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a007_{name}.png"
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

    def walnut_albedo(x, y, w, h):
        g = int(12 * math.sin(y * 0.4 + 0.8 * math.sin(x * 0.1)))
        return (78 + g, 46 + g // 2, 28 + g // 3, 255)

    def velvet_albedo(x, y, w, h):
        v = int(14 * math.sin(x * 0.85) * math.cos(y * 0.85))
        return (142 + v, 24 + v // 3, 46 + v // 3, 255)

    def velvet_normal(x, y, w, h):
        nx = 128 + int(18 * math.sin(x * 0.85))
        ny = 128 + int(18 * math.cos(y * 0.85))
        return (nx, ny, 248, 255)

    img_walnut = load_temp_png("walnut", make_png_bytes(128, 128, walnut_albedo), "sRGB")
    img_velvet = load_temp_png("velvet", make_png_bytes(128, 128, velvet_albedo), "sRGB")
    img_vnorm = load_temp_png("velvet_norm", make_png_bytes(128, 128, velvet_normal), "Non-Color")

    # Walnut Plinth
    mat_walnut = bpy.data.materials.new("WalnutBase")
    mat_walnut.use_nodes = True
    mat_walnut.use_backface_culling = True
    wnt = mat_walnut.node_tree
    wbsdf = wnt.nodes["Principled BSDF"]
    wbsdf.inputs["Roughness"].default_value = 0.28
    wbsdf.inputs["Coat Weight"].default_value = 0.70
    wt = wnt.nodes.new("ShaderNodeTexImage")
    wt.image = img_walnut
    wnt.links.new(wt.outputs["Color"], wbsdf.inputs["Base Color"])

    # Velvet Sheen Cushion
    mat_velvet = bpy.data.materials.new("RoyalVelvet")
    mat_velvet.use_nodes = True
    mat_velvet.use_backface_culling = True
    vnt = mat_velvet.node_tree
    vbsdf = vnt.nodes["Principled BSDF"]
    vbsdf.inputs["Roughness"].default_value = 0.80
    vbsdf.inputs["Sheen Weight"].default_value = 1.0
    vbsdf.inputs["Sheen Roughness"].default_value = 0.32
    vbsdf.inputs["Sheen Tint"].default_value = (1.0, 0.72, 0.78, 1.0)
    vt = vnt.nodes.new("ShaderNodeTexImage")
    vt.image = img_velvet
    vnt.links.new(vt.outputs["Color"], vbsdf.inputs["Base Color"])
    vntex = vnt.nodes.new("ShaderNodeTexImage")
    vntex.image = img_vnorm
    vnmap = vnt.nodes.new("ShaderNodeNormalMap")
    vnmap.inputs["Strength"].default_value = 0.4
    vnt.links.new(vntex.outputs["Color"], vnmap.inputs["Color"])
    vnt.links.new(vnmap.outputs["Normal"], vbsdf.inputs["Normal"])

    # Brass Claw & Halo Material
    mat_brass = bpy.data.materials.new("RelicBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bbsdf = mat_brass.node_tree.nodes["Principled BSDF"]
    bbsdf.inputs["Base Color"].default_value = (0.84, 0.64, 0.28, 1.0)
    bbsdf.inputs["Metallic"].default_value = 0.94
    bbsdf.inputs["Roughness"].default_value = 0.20

    # Volumetric Ruby Glass Gem
    mat_ruby = bpy.data.materials.new("RubyGem")
    mat_ruby.use_nodes = True
    mat_ruby.use_backface_culling = True
    rnt = mat_ruby.node_tree
    rbsdf = rnt.nodes["Principled BSDF"]
    rbsdf.inputs["Base Color"].default_value = (0.98, 0.84, 0.86, 1.0)
    rbsdf.inputs["Roughness"].default_value = 0.04
    rbsdf.inputs["IOR"].default_value = 1.76
    rbsdf.inputs["Transmission Weight"].default_value = 0.90
    add_gltf_thickness_group(rnt, 0.24)
    rvol = rnt.nodes.new("ShaderNodeVolumeAbsorption")
    rvol.inputs["Color"].default_value = (0.92, 0.14, 0.24, 1.0)
    rvol.inputs["Density"].default_value = 2.8
    rnt.links.new(rvol.outputs["Volume"], rnt.nodes["Material Output"].inputs["Volume"])

    # Grounded Walnut Plinth (Z = 0.0 .. 0.12, origin at (0, 0, 0))
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.30, depth=0.12, location=(0, 0, 0.06))
    plinth = bpy.context.active_object
    plinth.name = "WalnutPlinth"
    bpy.ops.object.transform_apply(location=True)
    apply_bevel(plinth, 0.010, 3)
    plinth.data.materials.append(mat_walnut)
    set_smooth_and_uv(plinth)

    # Tufted Velvet Cushion seated on plinth (Z = 0.09 .. 0.22)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.14, minor_radius=0.065, major_segments=32, minor_segments=16, location=(0, 0, 0.155))
    cushion = bpy.context.active_object
    cushion.name = "VelvetCushion"
    cushion.data.materials.append(mat_velvet)
    set_smooth_and_uv(cushion)
    cushion.parent = plinth

    # Brass Claw Cradle + Twin Halo Support Posts (Z = 0.08 .. 0.44)
    brass_objs = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.05, depth=0.22, location=(0, 0, 0.19))
    ped_col = bpy.context.active_object
    brass_objs.append(ped_col)

    for i in range(4):
        ang = i * (math.pi * 0.5) + math.pi * 0.25
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.014, depth=0.24, location=(0.085 * math.cos(ang), 0.085 * math.sin(ang), 0.30))
        prong = bpy.context.active_object
        prong.rotation_euler = (-0.28 * math.sin(ang), 0.28 * math.cos(ang), 0)
        bpy.context.view_layer.objects.active = prong
        bpy.ops.object.transform_apply(rotation=True)
        brass_objs.append(prong)

    # Horizontal crossbar tying posts to center column
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.115))
    bar = bpy.context.active_object
    bar.scale = (0.48, 0.036, 0.03)
    bpy.context.view_layer.objects.active = bar
    bpy.ops.object.transform_apply(scale=True)
    brass_objs.append(bar)

    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.016, depth=0.34, location=(sign * 0.23, 0, 0.25))
        post = bpy.context.active_object
        brass_objs.append(post)

    for o in brass_objs:
        o.data.materials.append(mat_brass)
        set_smooth_and_uv(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in brass_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = ped_col
    bpy.ops.object.join()
    cradle = bpy.context.active_object
    cradle.name = "BrassCradle"
    bpy.ops.object.transform_apply(location=True)
    cradle.parent = plinth

    # Faceted Ruby Gem seated in claws (Z = 0.26 .. 0.52)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.13)
    for v in bm.verts:
        v.co.z = v.co.z * 1.12 + 0.38
    me_gem = bpy.data.meshes.new("RubyGemMesh")
    bm.to_mesh(me_gem)
    bm.free()
    gem = bpy.data.objects.new("RubyGem", me_gem)
    scene.collection.objects.link(gem)
    gem.data.materials.append(mat_ruby)
    set_smooth_and_uv(gem)
    gem.parent = plinth

    # Rotating Outer Brass Halo Ring mounted on twin post bearings (center (0, 0, 0.40), radius 0.23)
    bpy.ops.mesh.primitive_torus_add(major_radius=0.23, minor_radius=0.018, major_segments=36, minor_segments=12, location=(0, 0, 0.40), rotation=(math.pi * 0.5, 0, 0))
    halo = bpy.context.active_object
    halo.name = "RotatingHalo"
    halo.data.materials.append(mat_brass)
    set_smooth_and_uv(halo)
    halo.parent = plinth

    # Animate halo spinning around X-axis (so bearing points at (+/-0.23, 0, 0.40) remain pinned to posts!)
    halo.rotation_mode = "XYZ"
    for frame, rx in ((1, math.pi * 0.5), (24, math.pi * 1.5), (48, math.pi * 2.5)):
        halo.rotation_euler = (rx, 0.0, 0.0)
        halo.keyframe_insert(data_path="rotation_euler", frame=frame)

    # Embedded Camera & Warm Accent Light
    cd = bpy.data.cameras.new("ReliquaryCam")
    cd.lens = 55.0
    cam = bpy.data.objects.new("ReliquaryCam", cd)
    cam.location = (0.65, -0.75, 0.55)
    cam.rotation_euler = (Vector((0, 0, 0.34)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    cam.parent = plinth

    ld = bpy.data.lights.new("RelicGlow", type="POINT")
    ld.energy = 16.0
    ld.color = (1.0, 0.55, 0.58)
    lobj = bpy.data.objects.new("RelicGlow", ld)
    lobj.location = (0, -0.18, 0.38)
    scene.collection.objects.link(lobj)
    lobj.parent = plinth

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
