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
    # Round only sub-pixel bevel UV drift on the walnut block.
    for uv in pedestal.data.uv_layers.active.data:
        uv.uv=tuple(round(k,5) for k in uv.uv)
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


def lamp(name, pos, color, watts):
    data=bpy.data.lights.new(name,'POINT')
    data.energy=watts
    data.color=srgb(color)
    data.shadow_soft_size=.003
    ob=bpy.data.objects.new(name,data)
    ob.location=V(pos)*UNIT
    scene.collection.objects.link(ob)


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
    # The escapement and brass-capped pillars carry a lacquered arch.
    gilt=material('Antique gilding','e6ae55',.72,.29,coat=.21,glow=('ca8837',.10))
    wood=material('Burl moulding','863e25',.07,.34,'walnut',coat=.82)
    black=material('Midnight lacquer','192332',.17,.24,'enamel',coat=.82)
    red=material('Carmine cabochon','a51c35',.13,.19,'glass',coat=.68,glow=('bc1636',.25))
    thread=material('Spun silk','ffe279',.41,.39,'canvas',nap=.65,glow=('f7b04f',.21))
    light=material('Honey crystal','ffd46e',.08,.17,'glass',glow=('ffb639',1.38))
    for z,mat,sx,sy,h in [(11,black,594,359,21),(23,gilt,588,347,8),
            (101,gilt,584,345,10),(113,wood,590,349,17),(121,black,512,298,9)]:
        block(mat,(0,0,z),(sx,sy,h),3.)
    for s in (-1,1):
        p=X*210*s
        turn(black,p,[(118,57),(141,59),(154,50),(168,41),(211,30),(227,21)],16)
        turn(wood,p,[(202,26),(228,33),(251,33),(303,24),(729,24),(762,32),(818,24)],16)
        turn(black,p,[(775,29),(805,39),(822,44),(837,47),(869,40),(910,34)],16)
        for z,r in [(141,59),(222,34),(254,33),(761,33),(832,49)]:
            rod(gilt,p+Z*(z-6),p+Z*(z+6),r,14)
        for a in [k*tau/6 for k in range(6)]:
            d=X*cos(a)+Y*sin(a)
            rod(gilt,p+d*24+Z*255,p+d*24+Z*773,2.86,6)
        bearing=p+Z*881
        rod(gilt,bearing-X*55,bearing+X*55,39.,20)
        rod(black,bearing+X*51*s,bearing+X*63*s,32.,18)
        bead(red,bearing+X*62*s,(13,24,24),14,7)
        fin=bezier(p+Z*853,X*642*s+Z*884,X*668*s+Z*575,p+Z*236,29)
        tube(gilt,fin,8.,6)
        tube(black,[pt+X*13*s for pt in fin],9.,6)
        # The cast side wings carry seven graduated chimes each.
        for j in range(7):
            xx=278+39*j
            ends=[]
            for lo,hi in zip(fin,fin[1:]):
                if (lo.x*s-xx)*(hi.x*s-xx)<=0:
                    ends.append(lo.lerp(hi,(s*xx-lo.x)/(hi.x-lo.x)))
            a,b=ends
            rod(gilt,a,b,3.5,6)
            rod(black,b,b+Z*29,6.,6)
            rod(gilt,a-Z*29,a,6.,6)
        rod(black,p+Z*888,p+Z*931,22,16)
        bead(gilt,p+Z*934,(19,19,29),9,5)
        rod(black,X*84*s+Z*880,X*151*s+Z*880,31,18)
        for x in (91,106,133,149):
            rod(gilt,X*(x-3)*s+Z*880,X*(x+3)*s+Z*880,33,16)
        # Central dial and miniature engraved chapter ring.
        c=Y*161*s+Z*63
        rod(black,c-Y*4*s,c+Y*6*s,39,24)
        loop(gilt,c+Y*6*s,37,3.1,Y,n=24)
        for j in range(12):
            a=tau*j/12
            block(gilt,c+Y*7*s+(X*sin(a)+Z*cos(a))*29,(2.4,4,8),rot=(0,a,0))
        rod(gilt,c+Y*6*s,c+Y*10*s,6,10)
        block(light,c+Y*8*s+Z*10+X*5,(3,3,29),rot=(0,.48,0))
    lamp('Chapter glow',(0,-182,82),'ffa45c',.022)
    # Stitching follows the very same curved tapestry and skin weights.
    def fabric(q,z,face):
        t=(910-z)/650
        width=180*(.85+.20*sin(pi*t))
        return V((q*width,14*face+8*sin(q*pi*3)*t,z))
    skin('BoneTop')
    for s in (-1,1):
        edge=[]
        for i in range(31):
            z=902-637*i/30
            edge.append(fabric(.475*s,z,0))
        # A raised woven welt wraps both faces of the folded edge.
        for face in (-1,1):
            tube(thread,[p+Y*face*13.6 for p in edge],3.9,6)
        for j in range(3):
            z=430+145*j
            cx=0
            for k in range(8):
                a=tau*k/8
                r=49 if k%2==0 else 29
                pts=[]
                for theta,radius in [(a-.98,13),(a,r),(a+.98,13),(a+pi,3)]:
                    pts.append((sin(theta)*radius/183,z+cos(theta)*radius))
                loft(thread,[[fabric(q,h,s)+Y*y*s for q,h in pts] for y in (-3,4)],smooth=False)
            c=fabric(0,z,s)
            rod(black,c-Y*s,c+Y*5*s,15,14)
            rod(gilt,c+Y*4*s,c+Y*7*s,11,14)
            bead(red,c+Y*7*s,(7,4,7),8,4)
    # Weighted hem and nine miniature tassels follow the bottom bone.
    skin('BoneTip')
    rod(gilt,(-102,0,264),(102,0,264),18.,16)
    for i in range(-3,4):
        c=X*24*i+Z*264
        z=56+(4-abs(i))*8
        rod(black,c-Z*12,c-Z*39,5.3,8)
        turn(gilt,c,[(-z,8),(-z+7,8.5),(-32,4.5),(-28,6),(-22,5)],10)
        bead(red,c-Z*23,6.,8,5)
    def weights(bone,p):
        if bone=='BoneTip' or p.z<=300:
            return [('BoneTip',1.)]
        if p.z>=720:
            return [('BoneTop',1.)]
        if p.z>=560:
            t=(720-p.z)/160
            return [('BoneTop',1-t),('BoneMid',t)]
        if p.z>=420:
            return [('BoneMid',1.)]
        t=(420-p.z)/120
        return [('BoneMid',1-t),('BoneTip',t)]
    mesh_objects()
    bind_details('VelvetBanner',weights)
    exhibition_view((1130,-2640,1050),(0,0,482),53)


if __name__ == "__main__":
    build()
