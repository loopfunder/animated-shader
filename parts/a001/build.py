"""Deterministic Blender 5.3.0 builder for a001: Kinetic Prism Beacon."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a001_{name}.png"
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


def add_gltf_thickness_group(nt, thickness_val: float):
    # Manual glTF Material Output with ONLY Thickness (avoids KHR_materials_dispersion).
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

    # Procedural brushed bronze textures (128x128)
    def bronze_albedo(x, y, w, h):
        streak = int(12 * math.sin(y * 0.65) + 6 * math.cos(x * 0.25))
        return (138 + streak, 98 + streak // 2, 54 + streak // 3, 255)

    def bronze_normal(x, y, w, h):
        nx = 128 + int(16 * math.cos(x * 0.35))
        ny = 128 + int(22 * math.sin(y * 0.75))
        return (nx, ny, 250, 255)

    img_albedo = load_temp_png("bronze_albedo", make_png_bytes(128, 128, bronze_albedo), "sRGB")
    img_normal = load_temp_png("bronze_normal", make_png_bytes(128, 128, bronze_normal), "Non-Color")

    # Bronze Material
    mat_bronze = bpy.data.materials.new("BrushedBronze")
    mat_bronze.use_nodes = True
    mat_bronze.use_backface_culling = True
    nt = mat_bronze.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Metallic"].default_value = 0.88
    bsdf.inputs["Roughness"].default_value = 0.28
    tex_a = nt.nodes.new("ShaderNodeTexImage")
    tex_a.image = img_albedo
    nt.links.new(tex_a.outputs["Color"], bsdf.inputs["Base Color"])
    tex_n = nt.nodes.new("ShaderNodeTexImage")
    tex_n.image = img_normal
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.35
    nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    # Volumetric Transmissive Crystal Material
    mat_crystal = bpy.data.materials.new("EmeraldCrystal")
    mat_crystal.use_nodes = True
    mat_crystal.use_backface_culling = True
    cnt = mat_crystal.node_tree
    cbsdf = cnt.nodes["Principled BSDF"]
    cbsdf.inputs["Base Color"].default_value = (0.86, 0.98, 0.96, 1.0)
    cbsdf.inputs["Roughness"].default_value = 0.06
    cbsdf.inputs["IOR"].default_value = 1.54
    cbsdf.inputs["Transmission Weight"].default_value = 0.92
    add_gltf_thickness_group(cnt, 0.28)
    vol = cnt.nodes.new("ShaderNodeVolumeAbsorption")
    vol.inputs["Color"].default_value = (0.30, 0.90, 0.82, 1.0)
    vol.inputs["Density"].default_value = 2.4
    cnt.links.new(vol.outputs["Volume"], cnt.nodes["Material Output"].inputs["Volume"])

    # Emissive Core Material
    mat_core = bpy.data.materials.new("BeaconFilament")
    mat_core.use_nodes = True
    mat_core.use_backface_culling = True
    ent = mat_core.node_tree
    ebsdf = ent.nodes["Principled BSDF"]
    ebsdf.inputs["Base Color"].default_value = (0.75, 0.98, 1.0, 1.0)
    ebsdf.inputs["Emission Color"].default_value = (0.35, 0.95, 1.0, 1.0)
    ebsdf.inputs["Emission Strength"].default_value = 4.5

    # Grounded Bronze Plinth (Z = 0.0 .. 0.14)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.28, depth=0.08, location=(0, 0, 0.04))
    plinth_low = bpy.context.active_object
    plinth_low.name = "BeaconPlinthBase"
    apply_bevel(plinth_low, 0.008, 2)

    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.22, depth=0.08, location=(0, 0, 0.10))
    plinth_top = bpy.context.active_object
    plinth_top.name = "BeaconPlinthStep"
    apply_bevel(plinth_top, 0.006, 2)

    # Twin Yoke Pillars + Top Arch Bridge (intersecting plinth and crystal bearings)
    yoke_parts = [plinth_low, plinth_top]
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.026, depth=0.62, location=(sign * 0.18, 0, 0.42))
        p = bpy.context.active_object
        p.name = f"YokePillar_{'R' if sign > 0 else 'L'}"
        apply_bevel(p, 0.004, 2)
        yoke_parts.append(p)

    # Top bridge bar (Z = 0.70 .. 0.76)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.73))
    bridge = bpy.context.active_object
    bridge.scale = (0.42, 0.06, 0.05)
    bpy.context.view_layer.objects.active = bridge
    bpy.ops.object.transform_apply(scale=True)
    apply_bevel(bridge, 0.008, 2)
    yoke_parts.append(bridge)

    # Lower & Upper Spindle Pins intersecting crystal
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.032, depth=0.22, location=(0, 0, 0.21))
    sp_bot = bpy.context.active_object
    apply_bevel(sp_bot, 0.004, 2)
    yoke_parts.append(sp_bot)

    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.028, depth=0.14, location=(0, 0, 0.67))
    sp_top = bpy.context.active_object
    apply_bevel(sp_top, 0.004, 2)
    yoke_parts.append(sp_top)

    for obj in yoke_parts:
        obj.data.materials.append(mat_bronze)
        set_smooth_and_uv(obj)

    # Join static bronze frame into one grounded base object
    bpy.ops.object.select_all(action="DESELECT")
    for obj in yoke_parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = plinth_low
    bpy.ops.object.join()
    plinth = bpy.context.active_object
    plinth.name = "BeaconFrame"
    bpy.ops.object.transform_apply(location=True)

    # Faceted Crystal Prism (Z = 0.24 .. 0.68, overlaps bottom and top spindle pins)
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.19)
    for v in bm.verts:
        v.co.z *= 1.28
        v.co.z += 0.46
    me_c = bpy.data.meshes.new("CrystalPrismMesh")
    bm.to_mesh(me_c)
    bm.free()
    prism = bpy.data.objects.new("CrystalPrism", me_c)
    scene.collection.objects.link(prism)
    prism.data.materials.append(mat_crystal)
    set_smooth_and_uv(prism)
    prism.parent = plinth

    # Inner Emissive Core (overlaps lower spindle inside prism)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.055, location=(0, 0, 0.34))
    core = bpy.context.active_object
    core.name = "BeaconCore"
    core.data.materials.append(mat_core)
    set_smooth_and_uv(core)
    core.parent = prism

    # Punctual Point Light inside crystal
    ld = bpy.data.lights.new("BeaconPointLight", type="POINT")
    ld.energy = 18.0
    ld.color = (0.45, 0.96, 1.0)
    light_obj = bpy.data.objects.new("BeaconPointLight", ld)
    light_obj.location = (0, 0, 0.46)
    scene.collection.objects.link(light_obj)
    light_obj.parent = plinth

    # Embedded Camera looking at crystal prism
    cd = bpy.data.cameras.new("BeaconCam")
    cd.lens = 50.0
    cam_obj = bpy.data.objects.new("BeaconCam", cd)
    cam_obj.location = (0.75, -0.82, 0.58)
    cam_obj.rotation_euler = (Vector((0, 0, 0.40)) - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam_obj)
    cam_obj.parent = plinth

    # Keyframe animation on prism (360 deg spin + vertical bob within spindle overlap)
    prism.rotation_mode = "XYZ"
    for frame, ang, z_off in ((1, 0.0, 0.0), (24, math.pi, 0.015), (48, math.tau, 0.0)):
        prism.rotation_euler = (0.0, 0.0, ang)
        prism.location = (0.0, 0.0, z_off)
        prism.keyframe_insert(data_path="rotation_euler", frame=frame)
        prism.keyframe_insert(data_path="location", frame=frame)

    # Export GLTF_SEPARATE then inline data URIs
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
