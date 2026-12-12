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
    sbsdf.inputs["Base Color"].default_value = (0.038, 0.15, 0.066, 1.0)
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
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.047, location=(0, 0, 0.742))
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
        pet.location = (0.082 * math.cos(ang), 0.082 * math.sin(ang), 0.749)
        pet.rotation_euler = (0.51, 0., ang + math.pi * 0.5)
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
        bp.align_roll(V((math.cos(ang),math.sin(ang),0)))
    bpy.ops.object.mode_set(mode="OBJECT")

    # Assign vertex groups before joining into one skinned mesh
    vg_sb = stem.vertex_groups.new(name="StemBase")
    vg_sm = stem.vertex_groups.new(name="StemMid")
    for v in stem.data.vertices:
        if (stem.matrix_world @ v.co).z < 0.42:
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
            if v.co.z <= 0.677:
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
    bpy.ops.object.transform_apply(location=True)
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

    for frame, sway, open_ang in ((1, 0.0, -0.22), (24, 0.12, 0.70), (48, 0.0, -0.22)):
        pb_mid.rotation_euler = (sway, 0.05 * sway, 0.0)
        pb_mid.keyframe_insert(data_path="rotation_euler", frame=frame)
        for i,pb in enumerate(petal_pbs):
            # Stagger each opening, keeping the first and last poses identical.
            delay=(0,3,-3,2,-2,1)[i] if frame==24 else 0
            spread=(.98,.79,.94,.86,1.,.88)[i]
            pb.rotation_euler=(spread*open_ang,.12*math.sin(i*2.44)*open_ang,0.)
            pb.keyframe_insert(data_path="rotation_euler",frame=frame+delay)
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
    # Blush petals and a jade glazed, gold-inlaid rim. All organic shapes
    # use changing chord, camber and curl along a radial centreline.
    teal=material('Kingfisher glaze','14585b',.12,.25,'enamel',coat=.86)
    ivory=material('Slip painting','e1ce96',.03,.36,'enamel',coat=.62)
    amber=material('Leaf gilding','dfa557',.71,.3)
    soil=material('Earth','452a1c',.015,.93,'hammered')
    petal=material('Coral velvet','e0556f',.025,.62,'canvas',nap=.84,glow=('dd4258',.071))
    blush=material('Orchid velvet','f78da1',.025,.59,'canvas',nap=.84,glow=('f76a98',.045))
    pollen=material('Saffron pollen','ffc03f',.07,.62,'canvas',nap=.35,glow=('ffa909',.27))
    forest=material('Waxed jade','146147',.06,.4,'enamel',coat=.51)
    green=material('New growth','58a65d',.03,.36,'enamel',coat=.42)
    vein=material('Leaf ribs','abc96f',.02,.52,'canvas')
    dew=material('Dew','b7f7ee',.02,.09,'glass',glass=.76,coat=.64,iridescent=.42)
    # Saucer, mineral lip and hand-painted slip diamonds.
    turn(teal,ORIGIN,[(0,169),(6,174),(13,174),(22,211),(42,219),(45,205),
                      (34,198),(21,148),(18,136)],36,closed=True)
    loop(amber,Z*40,217,4.9,n=36,seg=6)
    turn(teal,ORIGIN,[(162,174),(169,187),(217,201),(239,195)],36)
    turn(amber,ORIGIN,[(164,180),(169,191),(175,191),(176,181)],32)
    turn(ivory,ORIGIN,[(215,189),(220,207),(241,207),(244,196)],36)
    turn(teal,ORIGIN,[(239,196),(244,213),(258,213),(268,207),(271,187),
                      (270,171),(254,171)],36,closed=True)
    turn(soil,ORIGIN,[(245,182),(264,177),(274,116),(278,22)],28)
    for j in range(24):
        a=tau*j/24
        d=X*cos(a)+Y*sin(a)
        p=d*194+Z*195
        turn(ivory,p,[(-7,18),(5,18)],4,d,along=Z,smooth=False)
        turn(teal,p,[(4,10),(7,10)],4,d,along=Z,smooth=False)
        if j%2==0:
            r=78+47*sin(j*1.84)
            bead(soil,d*r+Z*274,(17,12,10),7,4)
    # Broad lanceolate leaves. The pale centre vein follows every bend.
    for i,(a,length,rise,sag,start,twist) in enumerate([
        (.15,528,132,97,391,.36),(3.24,526,115,118,386,-.34),
        (1.17,289,145,90,327,.43),(-1.83,305,95,70,317,-.37),
        (-.69,279,131,42,482,-.22),(2.52,297,110,47,486,.19)]):
        skin('StemBase' if start<420 else 'StemMid')
        d=X*cos(a)+Y*sin(a)
        w=Z.cross(d)
        rows=[]
        mid=[]
        for j in range(16):
            t=j/15
            v=sin(pi*t)
            h=start+rise*t+sag*v
            c=Z*h+d*(length*t)+w*(31*sin(t*pi*1.21))
            r=4+(99 if i<2 else 75)*v**.89*(.8+t*.36)
            row=[]
            for k in range(10):
                phi=tau*k/10
                q=cos(phi)
                row.append(c+w*(q*r)+Z*(r*(twist*q+.24*q*q)+sin(phi)*(3+2*v)))
            rows.append(row)
            mid.append(c+Z*(4+2*v))
        loft(green if i in (2,4) else forest,rows)
        tube(vein,mid,[4.3-j*.225 for j in range(len(mid))],5)
        if i in (0,1,3,4):
            bead(dew,mid[8]+Z*8,(17,14,12),10,5)
    # Each of six radial hinges opens an additional cupped outer petal.
    for i in range(6):
        a=tau*i/6
        d=X*cos(a)+Y*sin(a)
        w=Z.cross(d)
        skin('Petal_%d'%i)
        rows=[]
        for j in range(16):
            t=j/15
            c=Z*(668+173*t-26*t**4)+d*(48+161*t+19*t*t)+w*9*sin(pi*t)
            r=7+101*sin(pi*t)**.62
            row=[]
            for k in range(12):
                phi=tau*k/12
                q=cos(phi)
                cup=q*q*27*sin(pi*t)+sin(phi)*5.7
                edge=sin(t*10+i)*abs(q)**3*6
                row.append(c+w*q*r+(Z-d*.34)*(cup+edge))
            rows.append(row)
        loft(blush if i%2==0 else petal,rows)
        skin('CalyxHead')
        # The curled sepals sit under the opening petals.
        rows=[]
        for j in range(7):
            t=j/6
            c=d*(31+106*t)+Z*(641+30*sin(pi*t)+7*t)
            rows.append([c+w*(q*(5+22*sin(pi*t)))+Z*h for q,h in
                         [(-1,0),(-.5,5),(.5,5),(1,0),(.5,-4),(-.5,-4)]])
        loft(green,rows)
        a+=pi/6
        u=X*cos(a)+Y*sin(a)
        p=u*53+Z*(805+7*sin(i*2.7))
        rod(ivory,u*36+Z*678,p,3.1,7,2.7)
        bead(pollen,p,(8.,8.,13),9,5)
        tip=u*73+Z*763
        rod(ivory,u*51+Z*694,tip,3.6,7,2.8)
        bead(pollen,tip,(9,8,12),9,5)
    lamp('Pearl glow',(0,-47,793),'ffaf70',.08)
    mesh_objects()
    bind_details('BotanicalBloomMesh')
    exhibition_view((975,-2480,1255),(0,0,445),55)


if __name__ == "__main__":
    build()
