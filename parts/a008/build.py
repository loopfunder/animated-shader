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

ARGS=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
OUT_PATH=pathlib.Path(ARGS[ARGS.index("--out")+1] if "--out" in ARGS else
                      ARGS[0] if ARGS else pathlib.Path(__file__).with_name("part.gltf")).resolve()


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
    # Canonical face order makes UV spheres repeatable across Blender processes.
    bm.verts.index_update()
    faces=sorted(bm.faces,key=lambda f:tuple(sorted(v.index for v in f.verts)))
    rank={f:i for i,f in enumerate(faces)}
    bm.faces.sort(key=rank.__getitem__)
    bm.to_mesh(me)
    bm.free()
    me.update()


def set_smooth_and_uv(obj):
    ensure_outward_normals(obj)
    # Bevel UV interpolation can drift below a texel across Blender processes.
    if obj.data.uv_layers.active:
        for uv in obj.data.uv_layers.active.data:
            uv.uv=tuple(round(k,5) for k in uv.uv)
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
    lbsdf.inputs["Base Color"].default_value = (0.12, 0.61, 0.93, 1.0)
    lbsdf.inputs["Roughness"].default_value = 0.04
    lbsdf.inputs["IOR"].default_value = 1.48
    lbsdf.inputs["Transmission Weight"].default_value = 0.79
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
    bpy.ops.object.transform_apply(location=True)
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
    ld.energy = .47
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

    # The lamp stays inside the refracting orb as the lens precesses.
    holder=arm_obj.pose.bones["CradleHead"]
    rest=holder.bone.matrix_local.inverted()
    for f in range(1,49):
        scene.frame_set(f)
        lobj.location=holder.matrix @ rest @ V((0,0,.65))
        lobj.keyframe_insert("location",frame=f)
    scene.frame_set(1)

    fit_details()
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
        # Some glTF readers play only the first take. Keep every original
        # channel, with the linked motions sharing one timeline.
        timeline=dict(name=' + '.join(a['name'] for a in doc['animations']),channels=[],samplers=[])
        for clip in doc['animations']:
            for channel in clip['channels']:
                channel['sampler']+=len(timeline['samplers'])
                timeline['channels'].append(channel)
            timeline['samplers'].extend(clip['samplers'])
        doc['animations']=[timeline]
        add_maps(doc)
        OUT_PATH.write_text(json.dumps(doc, separators=(",",":")) + "\n", encoding="utf-8")



# Fitted details for this edition. Paths use the same rest pose and
# animation rig as the original. Dimensions in millimetres.
import base64
import json
import struct
import zlib
import bmesh
import bpy
import numpy as np
from math import acos, atan2, cos, pi, radians, sin, sqrt, tau
from mathutils import Euler, Matrix, Vector as V

UNIT,TILE,MAPSIZE=.001,98,96
ORIGIN,X,Y,Z=[V(t) for t in ((0,0,0),(1,0,0),(0,1,0),(0,0,1))]
metalshop={}
rig=None
batches={}
pivots={None:ORIGIN}
objects=[]
bindings={}


def srgb(hexcode):
    return tuple(((int(hexcode[i:i+2], 16)/255 + .055)/1.055)**2.4 for i in (0,2,4))


def material(name, color, metallic, roughness, surface='brushed', *, coat=0., glow=None,
             iridescent=0., glass=0., nap=0.):
    """Physical base tints. Surface variation and microrelief are shared by stock type."""
    metalshop[name] = (color, metallic, roughness, surface, coat, glow, iridescent, glass, nap)
    return name


def attach(ob=None):
    global rig
    rig = ob


def frame(axis, along=None):
    w = V(axis).normalized()
    if along is None:
        along = Y if abs(w.dot(X)) > .91 else X
    u = (V(along)-w*V(along).dot(w)).normalized()
    return u, w.cross(u), w


def sample(n, fn):
    return [V(fn(i/n)) for i in range(n+1)]


def bezier(a, b, c, d, n=14):
    return sample(n, lambda t: V(a)*(1-t)**3 + V(b)*(3*t*(1-t)**2) + V(c)*(3*t*t*(1-t)) + V(d)*t**3)


def loft(mat, sections, closed=False, caps=True, smooth=True, uv=None):
    """Sweep closed polygonal sections with a continuous UV seam and planar end caps."""
    vs, fs, tex, smooths = batches.setdefault((rig, mat), ([], [], [], []))
    seq = [[V(x) for x in section] for section in sections]
    n, r, start = len(seq[0]), len(seq), len(vs)
    vs.extend(x for section in seq for x in section)
    widths = [sum((row[(j+1)%n]-row[j]).length for j in range(n)) for row in seq]
    widest = seq[widths.index(max(widths))]
    arc = [0.]
    for j in range(n):
        arc.append(arc[-1]+(widest[(j+1)%n]-widest[j]).length)
    height = [0.]
    for i in range(r - (not closed)):
        height.append(height[-1]+sum((a-b).length for a,b in zip(seq[i],seq[(i+1)%r]))/n)
    scale = uv or TILE
    uu = max(1, round(arc[-1]/scale)) / max(.00001,arc[-1])
    vv = (max(1,round(height[-1]/scale))/height[-1] if closed else 1/scale)
    for i in range(r - (not closed)):
        lo, hi = start+i*n, start+(i+1)%r*n
        for j in range(n):
            k = (j+1)%n
            fs.append((lo+j, lo+k, hi+k, hi+j))
            tex.extend([(arc[j]*uu, height[i]*vv), (arc[j+1]*uu, height[i]*vv),
                        (arc[j+1]*uu,height[i+1]*vv), (arc[j]*uu,height[i+1]*vv)])
            smooths.append(smooth)
    if caps and not closed:
        for i, sign in ((0,-1), (r-1,1)):
            u = (seq[i][1]-seq[i][0]).normalized()
            v = u.cross(seq[i][-1]-seq[i][0]).normalized().cross(u)
            fs.append(tuple(start+i*n+j for j in range(n)[::sign]))
            tex.extend([(p.dot(u)/scale,p.dot(v)/scale) for p in seq[i][::sign]])
            smooths.append(False)


def turn(mat, pos, profile, n=32, axis=Z, *, closed=False, phase=0, scale=(1,1), smooth=True, along=None):
    u,v,w = frame(axis,along)
    ring = [u*(cos(tau*j/n+phase)*scale[0])+v*(sin(tau*j/n+phase)*scale[1]) for j in range(n)]
    loft(mat, [[V(pos)+w*z+p*r for p in ring] for z,r in profile], closed, smooth=smooth)


def rod(mat, a, b, r, n=10, end=None, bevel=0, smooth=True):
    d = (V(b)-V(a)).length
    other = r if end is None else end
    e = min(bevel,r*.8,other*.8,d*.48)
    contour = [(0,r-e),(e,r),(d-e,other),(d,other-e)] if e else [(0,r),(d,other)]
    turn(mat, a, contour, n, V(b)-V(a),smooth=smooth)


def bead(mat, c, radii, n=16, rings=9, axis=Z, along=None):
    x,y,z = radii if hasattr(radii,'__len__') else (radii,)*3
    angles = [-pi*.5+pi*(j+.5)/rings for j in range(rings)]
    turn(mat,c,[(z*sin(a),cos(a)) for a in angles],n,axis,scale=(x,y),along=along)


def tube(mat, pts, radius, n=8, ref=None, close=False):
    pts = list(map(V,pts))
    profiles = []
    for j,p in enumerate(pts):
        w = ((pts[(j+1)%len(pts)] if j<len(pts)-1 or close else p) -
             (pts[j-1] if j or close else p)).normalized()
        u,v,w = frame(w,ref)
        ref = u
        r = radius[j] if isinstance(radius,(list,tuple)) else radius
        profiles.append([p+(u*cos(tau*i/n)+v*sin(tau*i/n))*r for i in range(n)])
    loft(mat,profiles,closed=close)


def loop(mat, c, radius, thickness, axis=Z, n=40, seg=6, scale=(1,1)):
    u,v,w = frame(axis)
    pts = [V(c)+radius*(u*cos(tau*j/n)*scale[0]+v*sin(tau*j/n)*scale[1]) for j in range(n)]
    tube(mat,pts,thickness,seg,ref=w,close=True)


def block(mat, c, dims, bevel=0, rot=(0.,0.,0.)):
    m = rot if isinstance(rot,Matrix) else Euler(rot).to_matrix()
    x,y,z = [s/2 for s in dims]
    e = min(x*.75,y*.75,z*.75,bevel)
    def row(h,d,k):
        a,b = x-d,y-d
        pts = [(a,-b),(a,b),(-a,b),(-a,-b)] if not k else [
            (a,-b+k),(a,b-k),(a-k,b),(-a+k,b),(-a,b-k),(-a,-b+k),(-a+k,-b),(a-k,-b)]
        return [V(c)+m@V((u,v,h)) for u,v in pts]
    rows = [row(-z,0,0),row(z,0,0)] if e==0 else [
        row(-z,e,e*.42),row(-z+e,0,e),row(z-e,0,e),row(z,e,e*.42)]
    loft(mat,rows,smooth=False)


def mesh_objects():
    """Build editor-friendly material batches with analytic UVs and crease-aware normals."""
    for (parent,name),(vs,fs,tex,smooths) in batches.items():
        binding = parent if isinstance(parent,str) else None
        label = ((binding or parent.name)+' - ' if parent else '')+name
        mesh = bpy.data.meshes.new(label)
        mesh.from_pydata([(p-pivots[parent])*UNIT for p in vs],[],fs)
        uv = mesh.uv_layers.new(name='Grain')
        uv.data.foreach_set('uv',np.asarray(tex,dtype='f').reshape(-1))
        mesh.polygons.foreach_set('use_smooth', np.array(smooths, dtype=bool))
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        bm.normal_update()
        for edge in bm.edges:
            if edge.is_manifold and edge.calc_face_angle() > radians(51):
                edge.smooth = False
        bm.to_mesh(mesh)
        bm.free()
        mesh.update()
        ob = bpy.data.objects.new(label,mesh)
        scene.collection.objects.link(ob)
        ob.parent = None if binding else parent
        mat = bpy.data.materials.get(name)
        if not mat:
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            mat.use_backface_culling = True
            m = mat.node_tree.nodes['Principled BSDF']
            tint,metal,rough = metalshop[name][:3]
            m.inputs['Base Color'].default_value = (*srgb(tint),1)
            m.inputs['Metallic'].default_value = metal
            m.inputs['Roughness'].default_value = rough
        mesh.materials.append(mat)
        if binding:
            bindings[ob]=binding
        objects.append(ob)
    print('Mesh triangles:',sum(len(o.data.loop_triangles) for o in objects))


def png(rows):
    """Encode an RGB8 texture without any non-Blender dependencies."""
    def chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data))
    n=len(rows)
    raw=b''.join(b'\0'+a.tobytes() for a in np.clip(rows,0,255).astype('u1'))
    return (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,2,0,0,0))+
            chunk(b'IDAT',zlib.compress(raw,8))+chunk(b'IEND',b''))


def stocks(kind):
    """Bake seamless local grain, pigment loss, packed metal/roughness and tangent normals."""
    n=MAPSIZE
    rng=np.random.default_rng(sum(kind.encode())+207)
    v,u=np.mgrid[:n,:n]/n
    def noise(nx,ny):
        g=rng.uniform(-1,1,(ny,nx))
        i,j=(u*nx).astype(int),(v*ny).astype(int)
        x,y=u*nx-i,v*ny-j
        x,y=x*x*(3-2*x),y*y*(3-2*y)
        return ((1-y)*((1-x)*g[j,i]+x*g[j,(i+1)%nx])+
                y*((1-x)*g[(j+1)%ny,i]+x*g[(j+1)%ny,(i+1)%nx]))
    cloud=noise(5,5)*.6+noise(10,10)*.25+noise(22,22)*.15
    grain=noise(6,n//2)*.48+noise(3,n)*.52
    grit=noise(n,n)
    rough=cloud*.55+grain*.24+grit*.21
    h=.3*grain+.08*grit+.14*cloud
    albedo=225+17*cloud+16*grain+4*grit
    if kind=='walnut':
        whorl=np.sin(tau*(12*v+cloud*.93+.29*np.sin(2*tau*u)+.17*grain))
        albedo=199+22*whorl+19*grain+22*cloud+6*grit
        rough=whorl*.33+.43*grain+.20*grit
        h=.4*whorl+.32*grain+.13*grit
    elif kind=='enamel':
        fleck=np.clip(grit*9-7.3,0,1)
        albedo=231+15*cloud+7*grit+18*fleck
        h=.31*cloud+.09*grit+.19*fleck
        rough=.32*cloud+.11*grit+.2*fleck
    elif kind=='hammered':
        dimples=noise(21,21)+noise(42,42)*.38
        verdigris=np.clip(-2*cloud-.28,0,1)
        albedo=227+13*dimples-49*verdigris+11*grit
        rough=.44*verdigris+.3*grit+.45*dimples
        h=.64*dimples+.08*grit+.23*cloud
    elif kind=='canvas':
        warp=np.cos(tau*30*v)
        weft=np.cos(tau*30*u)
        weave=.5*(warp+weft)+.57*warp*weft
        albedo=231+10*cloud+14*weave+8*grit
        h=.38*weave+.13*grain
        rough=.21*grit+.44*weave
    elif kind=='ceramic':
        rim=np.minimum(np.abs(u-.5),np.abs(v-.5))
        edge=np.clip(1-rim*n*.67,0,1)
        albedo=235-57*edge+16*cloud+8*grit
        rough=.32*grit+.18*edge+.39*cloud
        h=.04*grit+.11*cloud-.76*edge
    elif kind=='glass':
        albedo=248+6*cloud+grit
        rough=cloud*.22+grit*.12
        h=.12*cloud+.012*grit
    dx=np.roll(h,1,axis=1)-np.roll(h,-1,axis=1)
    dy=np.roll(h,-1,axis=0)-np.roll(h,1,axis=0)
    norm=np.stack((dx,dy,np.ones_like(h)*2.1),axis=-1)
    norm/=np.linalg.norm(norm,axis=-1,keepdims=True)
    rgb=lambda a,b,c: np.stack((a,b,c),axis=-1)
    one=np.ones_like(h)
    # Preserve exact neutral grays in the tint map except for copper tarnish.
    if kind=='hammered':
        base=rgb(albedo-verdigris*34,albedo+verdigris*11,albedo+verdigris*6)
    else:
        base=rgb(albedo,albedo,albedo)
    return [png(base),png(rgb(one*255,202+68*rough,248+7*grit)),png(127.5*(1+norm))]


def add_maps(doc):
    assets={}
    def texture_set(kind):
        if kind not in assets:
            ids=[]
            for suffix,pixels in zip(['tint','occlusion-roughness-metal','normal'],stocks(kind)):
                i=len(doc.setdefault('images',[]))
                doc['images'].append(dict(name=kind+' '+suffix,mimeType='image/png',
                    uri='data:image/png;base64,'+base64.b64encode(pixels).decode()))
                ids.append(len(doc.setdefault('textures',[])))
                doc['textures'].append(dict(source=i))
            assets[kind]=ids
        return assets[kind]
    used=set(doc.get('extensionsUsed',[]))
    for mat in doc['materials']:
        if mat.get("name") not in metalshop:
            continue
        color,metal,rough,kind,coat,glow,irid,glass,nap=metalshop[mat['name']]
        base,mr,normal=texture_set(kind)
        mat['pbrMetallicRoughness']=dict(baseColorFactor=[*srgb(color),1],
            baseColorTexture={'index':base},metallicFactor=metal,
            metallicRoughnessTexture={'index':mr},roughnessFactor=min(1.,rough*1.25))
        mat['normalTexture']={'index':normal,'scale':{'glass':.1,'enamel':.22,'brushed':.32,
            'hammered':.42,'ceramic':.32,'walnut':.38}.get(kind,.35)}
        ex=mat.get('extensions',{})
        if coat:
            ex['KHR_materials_clearcoat']=dict(clearcoatFactor=coat,clearcoatRoughnessFactor=.18)
        if irid:
            ex['KHR_materials_iridescence']=dict(iridescenceFactor=irid,iridescenceIor=1.42,
                iridescenceThicknessMinimum=160,iridescenceThicknessMaximum=430)
        if glass:
            ex['KHR_materials_transmission']=dict(transmissionFactor=glass)
            ex['KHR_materials_ior']=dict(ior=1.51)
        if nap:
            ex['KHR_materials_sheen']=dict(sheenColorFactor=[v*nap for v in srgb(color)],sheenRoughnessFactor=.68)
        if glow:
            tint,strength=glow
            mat['emissiveFactor']=list(srgb(tint))
            ex['KHR_materials_emissive_strength']=dict(emissiveStrength=strength)
        if ex:
            mat['extensions']=ex
            used.update(ex)
    doc['extensionsUsed']=sorted(used)


def skin(bone):
    pivots[bone]=ORIGIN
    attach(bone)


def bind_details(mesh,weights=None):
    """Join fitted parts to the existing armature with matching bone weights."""
    target=bpy.data.objects[mesh]
    arm=target.parent
    bpy.ops.object.select_all(action='DESELECT')
    for ob,bone in bindings.items():
        ob.select_set(True)
        if weights is not None:
            groups={}
            for vertex in ob.data.vertices:
                for group,weight in weights(bone,vertex.co/UNIT):
                    if group not in groups:
                        groups[group]=ob.vertex_groups.new(name=group)
                    groups[group].add([vertex.index],weight,'REPLACE')
        else:
            group=ob.vertex_groups.new(name=bone)
            group.add(list(range(len(ob.data.vertices))),1.,'REPLACE')
    target.select_set(True)
    bpy.context.view_layer.objects.active=target
    bpy.ops.object.join()
    for group in target.vertex_groups:
        assert group.name in arm.data.bones,group.name


def exhibition_view(position, target, lens=53):
    cam=next((ob for ob in scene.objects if ob.type=='CAMERA'),None)
    if not cam:
        data=bpy.data.cameras.new('Exhibition lens')
        cam=bpy.data.objects.new('Exhibition lens',data)
        scene.collection.objects.link(cam)
    cam.data.lens=lens
    cam.data.clip_start=.002
    cam.location=V(position)*UNIT
    cam.rotation_euler=(V(target)-V(position)).to_track_quat('-Z','Y').to_euler()
    scene.camera=cam


def fit_details():
    global scene
    scene=bpy.context.scene
    scene.frame_set(scene.frame_start)
    # A pair of brass ecliptics precess with the existing three-bone mount.
    gold=material('Water gilding','f3b760',.68,.28,coat=.18,glow=('e39937',.105))
    dark=material('Lapis enamel','172447',.19,.27,'enamel',coat=.89,glow=('21357e',.09))
    bronze=material('Cast bronze','955936',.66,.37,'hammered')
    pearl=material('Mother of pearl','ece8c9',.15,.26,'glass',coat=.51,iridescent=.51)
    cyan=material('Tide markers','7cf2fc',.13,.19,'glass',glow=('51dbdb',1.61))
    rust=material('Carnelian','cd5033',.09,.35,'hammered',coat=.67,glow=('b64326',.11))
    purple=material('Cobalt moon','7543be',.18,.29,'hammered',coat=.66)
    turn(bronze,ORIGIN,[(0,291),(6,308),(14,308),(21,298)],36)
    turn(dark,ORIGIN,[(34,295),(40,304),(102,304),(109,297)],36)
    turn(gold,ORIGIN,[(108,297),(112,306),(119,306),(125,298)],36)
    loop(gold,Z*38,302,5,n=36,seg=6)
    loop(gold,Z*141,287,4.1,n=36,seg=6)
    for i in range(30):
        a=tau*i/30
        d=X*cos(a)+Y*sin(a)
        block(gold,d*267+Z*141,(31 if i%5==0 else 14,5,5),rot=(0,0,a))
        turn(gold,d*303+Z*74,[(-5,20),(4,20)],6,d,along=Z,smooth=False)
        turn(cyan if i%5==0 else pearl,d*304+Z*74,[(2,10),(6,10)],6,d,along=Z,smooth=False)
    # The moon-phase disk is inset into the front of the slate case.
    for s in [-1,1]:
        c=Y*s*302+Z*74
        rod(gold,c-Y*s*8,c+Y*s*12,51.,24)
        rod(dark,c+Y*s*10,c+Y*s*15,43.,24)
        rod(pearl,c+Y*s*14,c+Y*s*18,33.,20)
        rod(dark,c+Y*s*17+X*12,c+Y*s*21+X*12,29.,20)
    skin('BaseCollar')
    turn(bronze,ORIGIN,[(138,87),(156,111),(176,111),(194,79),(220,74)],22)
    turn(gold,ORIGIN,[(174,109),(182,116),(190,101)],22)
    skin('ArmLower')
    turn(dark,ORIGIN,[(212,51),(239,62),(266,58),(303,49),(449,48),(476,56),(506,49)],24)
    for z,r in [(267,60),(469,58)]:
        rod(gold,Z*(z-7),Z*(z+7),r,18)
    for i in range(8):
        a=tau*i/8
        d=X*cos(a)+Y*sin(a)
        rod(gold,d*46+Z*283,d*46+Z*464,5.,7)
    skin('CradleHead')
    turn(bronze,ORIGIN,[(488,39),(520,82),(538,109),(559,121)],24)
    loop(cyan,Z*546,111,4.7,n=32,seg=5)
    center=Z*640
    a=-.78
    d=X*cos(a)+Y*sin(a)
    v=Z.cross(d)
    for s in [-1,1]:
        # An arched bracket keeps the ecliptic clear of the luminous orb.
        tube(gold,bezier(Z*539+d*s*95,Z*521+d*s*198,Z*593+d*s*183,center+d*s*208,14),10.2,7)
        rod(bronze,center+d*s*197,center+d*s*512,7.6,8)
        rod(gold,center+d*s*199,center+d*s*243,14.,12)
        bead(cyan,center+d*s*208,16.,10,6)
    for radius,angle,mat,r in [(208,1.13,gold,8.3),(509,-.13,gold,6.2)]:
        ellipse=radius==509
        points=[center+d*(radius*cos(tau*i/48))+(v*cos(angle)+Z*sin(angle))*
                ((298 if ellipse else radius)*sin(tau*i/48)) for i in range(48)]
        tube(mat,points,r,7,close=True)
        for j in range(0,48,6):
            if j in (0,24):
                continue
            p=points[j]
            rod(dark,p-Z*13,p+Z*13,10.,8)
            rod(pearl,p+Z*10,p+Z*16,6.,7)
    # A ringed carnelian moon and an offset cobalt counterweight.
    for s,r,mat in [(-1,52,purple),(1,63,rust)]:
        p=center+d*s*509
        bead(mat,p,r,16,10)
        tilt=Z*cos(.34)+v*sin(.34)
        loop(gold,p,r,2.4,tilt,n=24,seg=5)
        if s==1:
            loop(gold,p,83.,5.,tilt,n=32,seg=6)
            rod(bronze,p-d*82,p+d*82,4.,7)
        else:
            rod(gold,p,p+tilt*90,4.,7)
            bead(pearl,p+tilt*91,19,10,6)
    mesh_objects()
    bind_details('OrreryKineticAssembly')
    exhibition_view((1190,-2380,1270),(0,0,423),54)


if __name__ == "__main__":
    build()
