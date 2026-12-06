"""Deterministic Blender 5.3.0 builder for a003: Subsurface Amber Lantern."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a003_{name}.png"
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

    def iron_albedo(x, y, w, h):
        pit = int(8 * math.sin(x * 0.45) * math.cos(y * 0.45))
        return (44 + pit, 46 + pit, 50 + pit, 255)

    def iron_normal(x, y, w, h):
        nx = 128 + int(20 * math.cos(x * 0.45))
        ny = 128 + int(20 * math.sin(y * 0.45))
        return (nx, ny, 248, 255)

    img_iron = load_temp_png("iron_albedo", make_png_bytes(128, 128, iron_albedo), "sRGB")
    img_inorm = load_temp_png("iron_normal", make_png_bytes(128, 128, iron_normal), "Non-Color")

    # Hammered Cast-Iron Material
    mat_iron = bpy.data.materials.new("CastIron")
    mat_iron.use_nodes = True
    mat_iron.use_backface_culling = True
    nt = mat_iron.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = 0.85
    bsdf.inputs["Roughness"].default_value = 0.48
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image = img_iron
    nt.links.new(ta.outputs["Color"], bsdf.inputs["Base Color"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img_inorm
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.45
    nt.links.new(tn.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    # Rotating Brass Shutter Collar Material
    mat_brass = bpy.data.materials.new("ShutterBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bbsdf = mat_brass.node_tree.nodes["Principled BSDF"]
    bbsdf.inputs["Base Color"].default_value = (0.82, 0.62, 0.28, 1.0)
    bbsdf.inputs["Metallic"].default_value = 0.90
    bbsdf.inputs["Roughness"].default_value = 0.26

    # Amber Subsurface + Volumetric Transmissive Dome
    mat_amber = bpy.data.materials.new("AmberDiffuser")
    mat_amber.use_nodes = True
    mat_amber.use_backface_culling = True
    ant = mat_amber.node_tree
    absdf = ant.nodes["Principled BSDF"]
    absdf.inputs["Base Color"].default_value = (1.0, 0.78, 0.38, 1.0)
    absdf.inputs["Roughness"].default_value = 0.14
    absdf.inputs["IOR"].default_value = 1.51
    absdf.inputs["Transmission Weight"].default_value = 0.85
    absdf.inputs["Subsurface Weight"].default_value = 0.35
    add_gltf_thickness_group(ant, 0.22)
    vol = ant.nodes.new("ShaderNodeVolumeAbsorption")
    vol.inputs["Color"].default_value = (0.96, 0.56, 0.14, 1.0)
    vol.inputs["Density"].default_value = 3.0
    ant.links.new(vol.outputs["Volume"], ant.nodes["Material Output"].inputs["Volume"])

    # Grounded Iron Base + Cage Ribs + Top Cap (Z = 0.0 .. 0.76)
    iron_parts = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.22, depth=0.08, location=(0, 0, 0.04))
    base = bpy.context.active_object
    apply_bevel(base, 0.006, 2)
    iron_parts.append(base)

    for i in range(4):
        ang = i * (math.pi * 0.5) + math.pi * 0.25
        rx, ry = 0.16 * math.cos(ang), 0.16 * math.sin(ang)
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.014, depth=0.58, location=(rx, ry, 0.35))
        rib = bpy.context.active_object
        apply_bevel(rib, 0.003, 2)
        iron_parts.append(rib)

    bpy.ops.mesh.primitive_cone_add(vertices=28, radius1=0.21, radius2=0.08, depth=0.12, location=(0, 0, 0.66))
    cap = bpy.context.active_object
    apply_bevel(cap, 0.005, 2)
    iron_parts.append(cap)

    bpy.ops.mesh.primitive_torus_add(major_radius=0.055, minor_radius=0.011, major_segments=24, minor_segments=10, location=(0, 0, 0.75), rotation=(math.pi * 0.5, 0, 0))
    ring = bpy.context.active_object
    iron_parts.append(ring)

    for obj in iron_parts:
        obj.data.materials.append(mat_iron)
        set_smooth_and_uv(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in iron_parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = base
    bpy.ops.object.join()
    lantern_frame = bpy.context.active_object
    lantern_frame.name = "LanternFrame"
    bpy.ops.object.transform_apply(location=True)

    # Rotating Brass Shutter Collar seated on base (Z = 0.07 .. 0.18)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.175, depth=0.11, location=(0, 0, 0.125))
    collar = bpy.context.active_object
    collar.name = "ShutterCollar"
    apply_bevel(collar, 0.006, 2)
    collar.data.materials.append(mat_brass)
    set_smooth_and_uv(collar)
    collar.parent = lantern_frame

    collar.rotation_mode = "XYZ"
    for frame, ang in ((1, 0.0), (24, math.pi), (48, math.tau)):
        collar.rotation_euler = (0.0, 0.0, ang)
        collar.keyframe_insert(data_path="rotation_euler", frame=frame)

    # Amber Glass Diffuser Dome (Z = 0.13 .. 0.63, overlaps collar and top cap)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.142, depth=0.50, location=(0, 0, 0.38))
    dome = bpy.context.active_object
    dome.name = "AmberDome"
    apply_bevel(dome, 0.018, 3)
    dome.data.materials.append(mat_amber)
    set_smooth_and_uv(dome)
    dome.parent = lantern_frame

    # Warm Punctual Point Light inside dome
    ld = bpy.data.lights.new("LanternWarmLight", type="POINT")
    ld.energy = 24.0
    ld.color = (1.0, 0.72, 0.32)
    lobj = bpy.data.objects.new("LanternWarmLight", ld)
    lobj.location = (0, 0, 0.38)
    scene.collection.objects.link(lobj)
    lobj.parent = lantern_frame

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
