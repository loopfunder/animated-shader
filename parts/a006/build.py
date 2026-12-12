"""Deterministic Blender 5.3.0 builder for a006: Skeletal Automaton Crane."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a006_{name}.png"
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


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = 48

    def steel_albedo(x, y, w, h):
        band = (x + y) % 32
        if band < 8:
            return (212, 162, 34, 255)
        return (54, 62, 72, 255)

    def steel_normal(x, y, w, h):
        nx = 128 + int(16 * math.sin(x * 0.5))
        ny = 128 + int(16 * math.cos(y * 0.5))
        return (nx, ny, 248, 255)

    img_steel = load_temp_png("steel_albedo", make_png_bytes(128, 128, steel_albedo), "sRGB")
    img_snorm = load_temp_png("steel_normal", make_png_bytes(128, 128, steel_normal), "Non-Color")

    # Anodized Steel Base Material
    mat_steel = bpy.data.materials.new("AnodizedSteel")
    mat_steel.use_nodes = True
    mat_steel.use_backface_culling = True
    snt = mat_steel.node_tree
    sbsdf = snt.nodes["Principled BSDF"]
    sbsdf.inputs["Base Color"].default_value = (0.18, 0.21, 0.25, 1.0)
    sbsdf.inputs["Metallic"].default_value = 0.86
    sbsdf.inputs["Roughness"].default_value = 0.34
    stn = snt.nodes.new("ShaderNodeTexImage")
    stn.image = img_snorm
    snmap = snt.nodes.new("ShaderNodeNormalMap")
    snmap.inputs["Strength"].default_value = 0.35
    snt.links.new(stn.outputs["Color"], snmap.inputs["Color"])
    snt.links.new(snmap.outputs["Normal"], sbsdf.inputs["Normal"])

    # Safety Yellow Clearcoat Boom Material
    mat_boom = bpy.data.materials.new("HazardCoatBoom")
    mat_boom.use_nodes = True
    mat_boom.use_backface_culling = True
    bnt = mat_boom.node_tree
    bbsdf = bnt.nodes["Principled BSDF"]
    bbsdf.inputs["Metallic"].default_value = 0.30
    bbsdf.inputs["Roughness"].default_value = 0.28
    bbsdf.inputs["Coat Weight"].default_value = 0.85
    bbsdf.inputs["Coat Roughness"].default_value = 0.10
    bt = bnt.nodes.new("ShaderNodeTexImage")
    bt.image = img_steel
    bnt.links.new(bt.outputs["Color"], bbsdf.inputs["Base Color"])

    # Worklamp Emissive Bulb
    mat_lamp = bpy.data.materials.new("WorklampBulb")
    mat_lamp.use_nodes = True
    mat_lamp.use_backface_culling = True
    lbsdf = mat_lamp.node_tree.nodes["Principled BSDF"]
    lbsdf.inputs["Base Color"].default_value = (1.0, 0.96, 0.85, 1.0)
    lbsdf.inputs["Emission Color"].default_value = (1.0, 0.90, 0.65, 1.0)
    lbsdf.inputs["Emission Strength"].default_value = 4.0

    # Grounded Steel Turntable Base (Z = 0.0 .. 0.14)
    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.28, depth=0.08, location=(0, 0, 0.04))
    plate = bpy.context.active_object
    apply_bevel(plate, 0.006, 2)
    plate.data.materials.append(mat_steel)
    set_smooth_and_uv(plate)
    plate.name = "TurntableBase"

    # Articulated Crane Segments (with overlapping cylindrical collar joints)
    # 1. Turret drum (TurntableBase top Z = 0.08 -> Z = 0.072 .. 0.22)
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.14, depth=0.15, location=(0, 0, 0.147))
    turret = bpy.context.active_object
    apply_bevel(turret, 0.006, 2)
    turret.data.materials.append(mat_steel)
    set_smooth_and_uv(turret)

    # 2. Lower Boom (Turret top Z = 0.222 -> Z = 0.214 .. 0.545)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.379))
    boom1 = bpy.context.active_object
    boom1.scale = (0.09, 0.09, 0.33)
    bpy.context.view_layer.objects.active = boom1
    bpy.ops.object.transform_apply(scale=True)
    apply_bevel(boom1, 0.008, 2)
    boom1.data.materials.append(mat_boom)
    set_smooth_and_uv(boom1)

    # Elbow Joint Sphere (Z = 0.54)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.068, location=(0, 0, 0.54))
    elbow = bpy.context.active_object
    elbow.data.materials.append(mat_steel)
    set_smooth_and_uv(elbow)

    # 3. Upper Boom extending forward (+Y, Z = 0.54 -> Y = 0.34, Z = 0.70)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0.17, 0.62))
    boom2 = bpy.context.active_object
    boom2.scale = (0.075, 0.42, 0.075)
    boom2.rotation_euler = (0.42, 0, 0)
    bpy.context.view_layer.objects.active = boom2
    bpy.ops.object.transform_apply(rotation=True, scale=True)
    apply_bevel(boom2, 0.006, 2)
    boom2.data.materials.append(mat_boom)
    set_smooth_and_uv(boom2)

    # Wrist Joint & Grapple Head (Y = 0.34, Z = 0.70 -> Grapple Z = 0.512 .. 0.652)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.056, location=(0, 0.34, 0.70))
    wrist = bpy.context.active_object
    wrist.data.materials.append(mat_steel)
    set_smooth_and_uv(wrist)

    bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.042, depth=0.14, location=(0, 0.34, 0.582))
    grapple = bpy.context.active_object
    apply_bevel(grapple, 0.005, 2)
    grapple.data.materials.append(mat_steel)
    set_smooth_and_uv(grapple)

    # Worklamp bulb seated 0.01m inside wrist front
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=10, radius=0.030, location=(0, 0.415, 0.70))
    bulb = bpy.context.active_object
    bulb.data.materials.append(mat_lamp)
    set_smooth_and_uv(bulb)

    # 4-bone Armature
    arm_data = bpy.data.armatures.new("CraneArmature")
    arm_obj = bpy.data.objects.new("CraneArmature", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    b_turret = arm_data.edit_bones.new("Turret")
    b_turret.head = (0, 0, 0.08)
    b_turret.tail = (0, 0, 0.20)
    b_b1 = arm_data.edit_bones.new("BoomLower")
    b_b1.head = (0, 0, 0.20)
    b_b1.tail = (0, 0, 0.54)
    b_b1.parent = b_turret
    b_b2 = arm_data.edit_bones.new("BoomUpper")
    b_b2.head = (0, 0, 0.54)
    b_b2.tail = (0, 0.34, 0.70)
    b_b2.parent = b_b1
    b_head = arm_data.edit_bones.new("GrappleHead")
    b_head.head = (0, 0.34, 0.70)
    b_head.tail = (0, 0.34, 0.54)
    b_head.parent = b_b2
    bpy.ops.object.mode_set(mode="OBJECT")

    # Assign vertex groups before joining into one skinned mesh
    for obj, gname in ((turret, "Turret"), (boom1, "BoomLower"), (elbow, "BoomLower"), (boom2, "BoomUpper"), (wrist, "BoomUpper"), (grapple, "GrappleHead"), (bulb, "GrappleHead")):
        vg = obj.vertex_groups.new(name=gname)
        vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")

    bpy.ops.object.select_all(action="DESELECT")
    for obj in (turret, boom1, elbow, boom2, wrist, grapple, bulb):
        obj.select_set(True)
    bpy.context.view_layer.objects.active = turret
    bpy.ops.object.join()
    crane_mesh = bpy.context.active_object
    crane_mesh.name = "AutomatonCraneMesh"
    bpy.ops.object.transform_apply(location=True)
    crane_mesh.parent = arm_obj
    mod_arm = crane_mesh.modifiers.new("Armature", "ARMATURE")
    mod_arm.object = arm_obj

    # Turret Camera + Worklamp Spot Light parented to Turret bone or Armature
    cd = bpy.data.cameras.new("CraneCam")
    cd.lens = 45.0
    cam = bpy.data.objects.new("CraneCam", cd)
    cam.location = (0.72, -0.78, 0.65)
    cam.rotation_euler = (Vector((0, 0.14, 0.48)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    cam.parent = arm_obj

    ld = bpy.data.lights.new("WorklampSpot", type="SPOT")
    ld.energy = 1.7
    ld.color = (1.0, 0.92, 0.75)
    ld.spot_size = math.radians(42)
    lobj = bpy.data.objects.new("WorklampSpot", ld)
    lobj.location = (0, 0.42, 0.70)
    lobj.rotation_euler = (Vector((0, 0.45, 0.0)) - lobj.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(lobj)
    lobj.parent = arm_obj

    # Animate articulation across frames 1..48
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")
    pt = arm_obj.pose.bones["Turret"]
    pb1 = arm_obj.pose.bones["BoomLower"]
    pb2 = arm_obj.pose.bones["BoomUpper"]
    ph = arm_obj.pose.bones["GrappleHead"]
    for pb in (pt, pb1, pb2, ph):
        pb.rotation_mode = "XYZ"

    for frame, yaw, p1, p2, ph_r in (
        (1, 0.0, 0.0, 0.0, 0.0),
        (16, 0.45, 0.18, -0.22, 0.25),
        (24, 0.65, 0.22, -0.28, 0.30),
        (36, -0.35, -0.10, 0.14, -0.15),
        (48, 0.0, 0.0, 0.0, 0.0),
    ):
        pt.rotation_euler = (0.0, yaw, 0.0)
        pb1.rotation_euler = (p1, 0.0, 0.0)
        pb2.rotation_euler = (p2, 0.0, 0.0)
        ph.rotation_euler = (ph_r, 0.0, 0.0)
        for pb in (pt, pb1, pb2, ph):
            pb.keyframe_insert(data_path="rotation_euler", frame=frame)
    bpy.ops.object.mode_set(mode="OBJECT")

    # The worklamp follows the wrist even when several joint axes move at once.
    # Bake the head-to-armature transform for portable glTF players.
    head=arm_obj.pose.bones["GrappleHead"]
    bind=head.bone.matrix_local.inverted()
    emitter=V((0,.447,.687))
    beam=V((0,.36,-1))
    lobj.rotation_mode="QUATERNION"
    for f in range(1,49):
        scene.frame_set(f)
        world=head.matrix @ bind
        lobj.location=world @ emitter
        lobj.rotation_quaternion=(world.to_3x3() @ beam).to_track_quat("-Z","Y")
        lobj.keyframe_insert("location",frame=f)
        lobj.keyframe_insert("rotation_quaternion",frame=f)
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
    # Bench crane with a shouldered turntable, pinned yellow outriggers
    # and an offset counterweight opposite the articulated lifting head.
    yellow=material('Saffron powder coat','f3a51f',.22,.34,'enamel',coat=.64,glow=('eaae32',.053))
    red=material('Signal vermilion','c83a22',.19,.32,'enamel',coat=.59)
    blue=material('Petroleum paint','104858',.25,.37,'enamel',coat=.46)
    black=material('Braided rubber','211f25',.05,.62,'hammered',nap=.3)
    steel=material('Turned steel','bbc4c4',.76,.23)
    graphite=material('Graphite bearing','37434f',.64,.31)
    lampglass=material('Running light','ffb342',.12,.2,'glass',glow=('ff8c23',2.43))
    turn(blue,ORIGIN,[(4,271),(9,287),(69,287),(76,277)],36)
    loop(steel,Z*67,284,4.6,n=36,seg=5)
    turn(black,ORIGIN,[(77,196),(84,206),(97,194)],32)
    turn(yellow,ORIGIN,[(94,182),(103,182),(110,176),(114,158)],32)
    for i in range(18):
        a=tau*i/18
        d=X*cos(a)+Y*sin(a)
        rod(steel,d*248+Z*75,d*248+Z*89,10.,6,smooth=False)
        block(lampglass if i%3==0 else graphite,d*286+Z*37,(8,42,15),rot=(0,0,a))
    for s in (-1,1):
        for q in (-1,1):
            a=atan2(q*171,s*526)
            d=V((cos(a),sin(a),0))
            c=X*526*s+Y*171*q
            block(graphite,d*393+Z*48,(345,97,74),9.,rot=(0,0,a))
            block(yellow,d*397+Z*68,(232,109,57),6.,rot=(0,0,a))
            for k in (-1,0,1):
                block(black,d*(396+55*k)+Z*97,(16,87,4),rot=(0,0,a+.38))
            turn(black,c,[(0,44),(5,51),(21,51),(25,41)],14)
            rod(steel,c+Z*21,c+Z*114,29.,12)
            rod(yellow,c+Z*36,c+Z*92,44.,14)
            rod(graphite,c+Z*111,c+Z*132,20.,6,smooth=False)
    skin('Turret')
    turn(graphite,ORIGIN,[(114,134),(124,149),(205,149),(223,132)],26)
    turn(yellow,ORIGIN,[(140,145),(144,154),(189,154),(194,146)],26)
    for i in range(20):
        a=tau*i/20
        block(black,(X*cos(a)+Y*sin(a))*153+Z*167,(8,23,43),rot=(.42,0,a))
    block(graphite,(0,-166,203),(226,151,112),11)
    block(blue,(0,-189,242),(235,129,103),10)
    for j in range(6):
        block(black,(-79+j*31,-252,247),(16,9,68))
    block(red,(0,-202,297),(151,68,14),4)
    for j in range(5):
        block(graphite,(j*25-50,-202,305),(13,54,7))
    for s in (-1,1):
        c=X*s*88-Y*202+Z*287
        rod(black,c,c+Z*23,16.,12)
        bead(lampglass,c+Z*25,(12,12,14),12,6)
        tube(steel,[X*s*42-Y*122+Z*252,X*s*42-Y*94+Z*252,X*s*42-Y*83+Z*200],8.,7)
    for s in [-1,1]:
        block(lampglass,(s*114,-201,246),(14,74,24))
    # Joint pins, covers and flexible looms follow the existing four bones.
    def pivot(c,r,w):
        rod(graphite,c-X*w,c+X*w,r,18)
        for s in (-1,1):
            p=c+X*w*s
            rod(yellow,p-X*s*4,p+X*s*15,r*.89,16)
            rod(steel,p+X*s*14,p+X*s*23,r*.63,14)
            for k in range(6):
                u=Y*sin(k*tau/6)+Z*cos(k*tau/6)
                rod(graphite,p+X*s*22+u*r*.52,p+X*s*26+u*r*.52,r*.067,6,smooth=False)
            rod(blue,p+X*s*21,p+X*s*29,r*.37,10)
            rod(steel,p+X*s*27,p+X*s*34,r*.245,6,smooth=False)
    pivot(Z*217,79,77)
    skin('BoomLower')
    for s in (-1,1):
        block(yellow,(s*48,0,376),(23,102,252),6)
        block(blue,(s*62,0,378),(11,71,152),3)
        for j in (-1,0,1):
            block(steel,(s*68,0,385+j*34),(7,51,11),rot=(.37,0,0))
        p=X*33*s
        rod(steel,p-Y*58+Z*244,p-Y*58+Z*469,12.,10)
        rod(blue,p-Y*58+Z*262,p-Y*58+Z*382,18.,12)
        tube(black,bezier(p-Y*58+Z*351,p-Y*191+Z*383,p-Y*164+Z*505,p-Y*25+Z*512,16),8.8,7)
    pivot(Z*540,72,73)
    skin('BoomUpper')
    ang=.442
    axis=Y*cos(ang)+Z*sin(ang)
    normal=Z*cos(ang)-Y*sin(ang)
    for s in (-1,1):
        p=X*39*s+Z*620+Y*170
        block(yellow,p,(22,305,92),6,rot=(ang,0,0))
        block(black,p+X*s*9,(13,175,71),rot=(ang,0,0))
        for j in range(-2,3):
            block(yellow,p+X*s*18+axis*33*j,(7,17,64),rot=(ang+.38,0,0))
        rod(steel,p-axis*145+normal*41,p+axis*145+normal*41,9.,8)
        tube(red,bezier(p-axis*155,p-axis*111+normal*98,p+axis*124+normal*125,p+axis*162,18),7.,6)
    wrist=Y*340+Z*700
    pivot(wrist,58,58)
    skin('GrappleHead')
    turn(blue,Y*340,[(506,43),(520,54),(560,54),(571,43)],18)
    rod(yellow,(0,340,550),(0,340,568),56.,18)
    rod(graphite,(0,340,508),(0,340,522),58.,16)
    for i in range(3):
        a=tau*i/3
        d=X*cos(a)+Y*sin(a)
        t=Z.cross(d)
        c=Y*340
        p=c+d*42+Z*519
        rod(steel,p-t*22,p+t*22,17.,10)
        verts=[]
        for z,r in [(519,42),(480,89),(452,94),(393,57),(384,36)]:
            v=c+d*r+Z*z
            verts.append([v+d*x+t*y for x,y in [(-8,-12),(8,-12),(8,12),(-8,12)]])
        loft(yellow,verts,smooth=False)
        rod(graphite,c+d*89+Z*460-t*16,c+d*89+Z*460+t*16,13.,10)
        rod(steel,c+d*89+Z*460-t*20,c+d*89+Z*460+t*20,7.,8)
        p=c+d*37+Z*385
        block(black,p,(18,29,24),3.,rot=(0,.46,a))
    turn(graphite,wrist,[(39,31),(57,39),(83,39),(87,31),(74,28),(53,28)],18,Y,closed=True)
    loop(yellow,wrist+Y*81,37,4.,Y,n=20,seg=5)
    mesh_objects()
    bind_details('AutomatonCraneMesh')
    # Centre the sweep after joining the independent meshes in the unrotated rest pose.
    bpy.data.objects["CraneArmature"].rotation_euler.z=-1.38
    exhibition_view((1880,-1930,1270),(0,76,377),55)


if __name__ == "__main__":
    build()
