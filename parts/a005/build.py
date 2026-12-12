"""Deterministic Blender 5.3.0 builder for a005: Optical Gimbal Telescope."""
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
    tmp = pathlib.Path(tempfile.gettempdir()) / f"lf_a005_{name}.png"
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


def apply_bevel(obj, width=0.005, segments=2):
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

    def brass_albedo(x, y, w, h):
        ring = int(10 * math.sin(y * 0.8))
        return (196 + ring, 148 + ring // 2, 62 + ring // 3, 255)

    def enamel_normal(x, y, w, h):
        nx = 128 + int(14 * math.sin(x * 0.6))
        ny = 128 + int(14 * math.cos(y * 0.6))
        return (nx, ny, 248, 255)

    img_brass = load_temp_png("brass_albedo", make_png_bytes(128, 128, brass_albedo), "sRGB")
    img_enorm = load_temp_png("enamel_normal", make_png_bytes(128, 128, enamel_normal), "Non-Color")

    # Polished Brass Material
    mat_brass = bpy.data.materials.new("OpticalBrass")
    mat_brass.use_nodes = True
    mat_brass.use_backface_culling = True
    bnt = mat_brass.node_tree
    bbsdf = bnt.nodes["Principled BSDF"]
    bbsdf.inputs["Metallic"].default_value = 0.92
    bbsdf.inputs["Roughness"].default_value = 0.22
    bt = bnt.nodes.new("ShaderNodeTexImage")
    bt.image = img_brass
    bnt.links.new(bt.outputs["Color"], bbsdf.inputs["Base Color"])

    # Dark Enamel Tripod Material (Clearcoat + Normal Map)
    mat_enamel = bpy.data.materials.new("CrackleEnamel")
    mat_enamel.use_nodes = True
    mat_enamel.use_backface_culling = True
    ent = mat_enamel.node_tree
    ebsdf = ent.nodes["Principled BSDF"]
    ebsdf.inputs["Base Color"].default_value = (0.08, 0.10, 0.13, 1.0)
    ebsdf.inputs["Metallic"].default_value = 0.25
    ebsdf.inputs["Roughness"].default_value = 0.36
    ebsdf.inputs["Coat Weight"].default_value = 0.75
    ebsdf.inputs["Coat Roughness"].default_value = 0.12
    et = ent.nodes.new("ShaderNodeTexImage")
    et.image = img_enorm
    enmap = ent.nodes.new("ShaderNodeNormalMap")
    enmap.inputs["Strength"].default_value = 0.35
    ent.links.new(et.outputs["Color"], enmap.inputs["Color"])
    ent.links.new(enmap.outputs["Normal"], ebsdf.inputs["Normal"])

    # Crown Glass Objective Lens (Transmission + IOR)
    mat_lens = bpy.data.materials.new("ObjectiveGlass")
    mat_lens.use_nodes = True
    mat_lens.use_backface_culling = True
    lbsdf = mat_lens.node_tree.nodes["Principled BSDF"]
    lbsdf.inputs["Base Color"].default_value = (0.90, 0.97, 1.0, 1.0)
    lbsdf.inputs["Roughness"].default_value = 0.03
    lbsdf.inputs["IOR"].default_value = 1.52
    lbsdf.inputs["Transmission Weight"].default_value = 0.96

    # Grounded Tripod Base (Z = 0.0 .. 0.42)
    tripod_parts = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.22, depth=0.04, location=(0, 0, 0.02))
    ring_base = bpy.context.active_object
    apply_bevel(ring_base, 0.005, 2)
    tripod_parts.append(ring_base)

    for i in range(3):
        ang = i * (math.tau / 3.0)
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.020, depth=0.42, location=(0.11 * math.cos(ang), 0.11 * math.sin(ang), 0.20))
        leg = bpy.context.active_object
        leg.rotation_euler = (0.42 * math.sin(ang), -0.42 * math.cos(ang), 0)
        bpy.context.view_layer.objects.active = leg
        bpy.ops.object.transform_apply(rotation=True)
        apply_bevel(leg, 0.003, 2)
        tripod_parts.append(leg)

    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.055, depth=0.14, location=(0, 0, 0.38))
    hub = bpy.context.active_object
    apply_bevel(hub, 0.005, 2)
    tripod_parts.append(hub)

    for obj in tripod_parts:
        obj.data.materials.append(mat_enamel)
        set_smooth_and_uv(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in tripod_parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = ring_base
    bpy.ops.object.join()
    tripod = bpy.context.active_object
    tripod.name = "TripodPier"
    bpy.ops.object.transform_apply(location=True)

    # Azimuth Yoke (Z = 0.42 .. 0.64, origin at (0, 0, 0.45), overlaps hub)
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.052, depth=0.08, location=(0, 0, 0.45))
    yoke_base = bpy.context.active_object
    apply_bevel(yoke_base, 0.004, 2)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.465))
    crossbar = bpy.context.active_object
    crossbar.scale = (0.24, 0.055, 0.04)
    bpy.context.view_layer.objects.active = crossbar
    bpy.ops.object.transform_apply(scale=True)
    apply_bevel(crossbar, 0.004, 2)
    yoke_objs = [yoke_base, crossbar]
    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(sign * 0.10, 0, 0.545))
        arm = bpy.context.active_object
        arm.scale = (0.032, 0.052, 0.19)
        bpy.context.view_layer.objects.active = arm
        bpy.ops.object.transform_apply(scale=True)
        apply_bevel(arm, 0.004, 2)
        yoke_objs.append(arm)
    bpy.ops.mesh.primitive_cylinder_add(vertices=18, radius=0.022, depth=0.25, location=(0, 0, 0.61), rotation=(0, math.pi * 0.5, 0))
    trunnion = bpy.context.active_object
    bpy.context.view_layer.objects.active = trunnion
    bpy.ops.object.transform_apply(rotation=True)
    yoke_objs.append(trunnion)

    for obj in yoke_objs:
        obj.data.materials.append(mat_brass)
        set_smooth_and_uv(obj)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in yoke_objs:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = yoke_base
    bpy.ops.object.join()
    yoke = bpy.context.active_object
    yoke.name = "AzimuthYoke"
    yoke.parent = tripod

    # Optical Brass Tube Assembly (pivots around local (0, 0, 0.16) = world (0, 0, 0.61))
    tube_pivot = bpy.data.objects.new("PitchPivot", None)
    tube_pivot.location = (0, 0, 0.16)
    scene.collection.objects.link(tube_pivot)
    tube_pivot.parent = yoke

    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.068, depth=0.52, location=(0, 0, 0), rotation=(math.pi * 0.5, 0, 0))
    tube = bpy.context.active_object
    bpy.context.view_layer.objects.active = tube
    bpy.ops.object.transform_apply(rotation=True)
    apply_bevel(tube, 0.005, 2)
    tube.data.materials.append(mat_brass)
    set_smooth_and_uv(tube)

    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.042, depth=0.16, location=(0, -0.28, 0), rotation=(math.pi * 0.5, 0, 0))
    eyepiece = bpy.context.active_object
    bpy.context.view_layer.objects.active = eyepiece
    bpy.ops.object.transform_apply(rotation=True)
    apply_bevel(eyepiece, 0.004, 2)
    eyepiece.data.materials.append(mat_enamel)
    set_smooth_and_uv(eyepiece)

    bpy.ops.object.select_all(action="DESELECT")
    tube.select_set(True)
    eyepiece.select_set(True)
    bpy.context.view_layer.objects.active = tube
    bpy.ops.object.join()
    scope_body = bpy.context.active_object
    scope_body.name = "TelescopeTube"
    scope_body.parent = tube_pivot

    # Biconvex Ground Glass Objective Lens seated inside front collar (y = +0.276)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=0.064, location=(0, 0.276, 0))
    lens = bpy.context.active_object
    lens.name = "ObjectiveLens"
    lens.scale = (1.0, 0.35, 1.0)
    bpy.context.view_layer.objects.active = lens
    bpy.ops.object.transform_apply(scale=True)
    lens.data.materials.append(mat_lens)
    set_smooth_and_uv(lens)
    lens.parent = scope_body

    # Embedded Eyepiece Camera looking down +Y optical axis
    cd = bpy.data.cameras.new("EyepieceCam")
    cd.lens = 70.0
    cam = bpy.data.objects.new("EyepieceCam", cd)
    cam.location = (0, -0.36, 0)
    cam.rotation_euler = (math.pi * 0.5, 0, 0)
    cd.clip_start = .80
    scene.collection.objects.link(cam)
    cam.parent = scope_body

    # Forward Spot Light
    ld = bpy.data.lights.new("ScopeSpotLight", type="SPOT")
    ld.energy = 1.75
    ld.color = (0.95, 0.98, 1.0)
    ld.spot_size = math.radians(32)
    lobj = bpy.data.objects.new("ScopeSpotLight", ld)
    lobj.location = (0, 0.426, 0)
    lobj.rotation_euler = (math.pi * 0.5, 0, 0)
    scene.collection.objects.link(lobj)
    lobj.parent = scope_body

    # Keyframe azimuth sweep + pitch tracking (frames 1..48)
    yoke.rotation_mode = "XYZ"
    tube_pivot.rotation_mode = "XYZ"
    for frame, az, pitch in ((1, -0.35, 0.18), (24, 0.35, 0.38), (48, -0.35, 0.18)):
        yoke.rotation_euler = (0.0, 0.0, az)
        yoke.keyframe_insert(data_path="rotation_euler", frame=frame)
        tube_pivot.rotation_euler = (pitch, 0.0, 0.0)
        tube_pivot.keyframe_insert(data_path="rotation_euler", frame=frame)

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


def srgb(hexcode):
    return tuple(((int(hexcode[i:i+2], 16)/255 + .055)/1.055)**2.4 for i in (0,2,4))


def material(name, color, metallic, roughness, surface='brushed', *, coat=0., glow=None,
             iridescent=0., glass=0., nap=0.):
    """Physical base tints. Surface variation and microrelief are shared by stock type."""
    metalshop[name] = (color, metallic, roughness, surface, coat, glow, iridescent, glass, nap)
    return name


def joint(name, pos, parent=None):
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_size = .01
    scene.collection.objects.link(ob)
    ob.parent = parent
    pivots[ob] = V(pos)
    ob.location = (V(pos) - pivots[parent]) * UNIT
    return ob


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
        label = (parent.name+' - ' if parent else '')+name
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
        ob.parent = parent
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


def follow(name, origin=(0,0,0)):
    parent=bpy.data.objects[name]
    pivots[parent]=V(origin)
    attach(parent)


def fit_details():
    global scene
    scene=bpy.context.scene
    scene.frame_set(scene.frame_start)
    # A portable brass observatory on lacquered ash legs.
    dark=material('Midnight enamel','182738',.23,.27,'enamel',coat=.81)
    teak=material('Oiled ash','b96328',.09,.4,'walnut',coat=.54)
    leather=material('Cordovan leather','672619',.04,.48,'hammered',nap=.51)
    gold=material('Vernier brass','eab463',.79,.26,coat=.22,glow=('c2893a',.075))
    nickel=material('Brushed nickel','cad0dc',.77,.29)
    lens=material('Blue anti-reflection film','2645a6',.36,.16,'glass',coat=.97,iridescent=.41,glow=('2244c1',.26))
    mint=material('Luminous index','94d9bc',.06,.19,'enamel',glow=('9dd8ab',.93))
    # Tubular leg ends use the original inclination, with an adjustable spreader.
    turn(dark,ORIGIN,[(0,221),(6,229),(29,229),(35,218)],36)
    loop(gold,Z*26,228,4.2,n=36,seg=6)
    turn(teak,ORIGIN,[(35,211),(41,219),(46,211)],36)
    turn(dark,ORIGIN,[(42,97),(48,106),(54,98)],32)
    for j in range(3):
        a=tau*j/3
        d=X*cos(a)+Y*sin(a)
        c=d*110+Z*200
        axis=V((-cos(.42*sin(a))*sin(.42*cos(a)),-sin(.42*sin(a)),cos(.42*sin(a))*cos(.42*cos(a))))
        turn(teak,c,[(-158,21),(-151,28),(53,28),(66,23)],14,axis)
        for h in (-153,47,146):
            rod(gold,c+axis*(h-12),c+axis*(h+12),31.,14)
            rod(dark,c+axis*(h-3),c+axis*(h+3),32.,14)
        rod(dark,c+axis*52,c+axis*161,22.,14)
        rod(nickel,c-axis*42,Z*110,6.2,8)
        for t in (-1,1):
            p=c+axis*46+t*Z.cross(d)*28
            rod(gold,p-Z.cross(d)*7,p+Z.cross(d)*7,9.,8)
    rod(gold,Z*89,Z*127,22.,14)
    rod(dark,Z*45,Z*119,11.,14)
    turn(dark,ORIGIN,[(330,49),(346,67),(400,65),(416,80),(433,78)],26)
    turn(gold,ORIGIN,[(405,68),(414,84),(426,84),(432,71)],28)
    for j in range(24):
        a=tau*j/24
        block(mint if j%6==0 else dark,(X*cos(a)+Y*sin(a))*83+Z*421,
              (6,4,16 if j%6==0 else 9),rot=(0,0,a))

    follow('AzimuthYoke',(0,0,450))
    pivot=Z*610
    turn(dark,ORIGIN,[(430,58),(437,63),(450,63),(454,51)],24)
    for s in (-1,1):
        p=X*100*s
        block(dark,p+Z*531,(38,59,143),5)
        turn(gold,p,[(450,34),(463,41),(490,36),(498,29)],18)
        turn(gold,pivot,[(84,39),(91,45),(117,45),(121,41)],23,X*s)
        turn(dark,pivot,[(119,36),(126,39),(139,35)],20,X*s)
        rod(gold,pivot+X*s*138,pivot+X*s*147,23,16)
        rod(nickel,pivot+X*s*145,pivot+X*s*152,13,6,smooth=False)
        for j in range(11):
            a=(j-5)*.36
            p=pivot+X*s*139+(Y*sin(a)+Z*cos(a))*31
            block(mint if j==5 else gold,p,(4,4,10),rot=(-a,0,0))
    # Both the small finder and the focus wheel track elevation with the main tube.
    follow('PitchPivot',(0,0,610))
    def section(mat,profile,n=24):
        turn(mat,pivot,profile,n,Y)
    section(dark,[(-296,46),(-265,58),(-260,67),(-235,71),(-224,66)])
    section(leather,[(-213,67),(-209,71),(-103,71),(-98,67)])
    section(leather,[(83,67),(90,71),(176,71),(182,67)])
    for y in [-210,-101,-49,45,89,176,232]:
        rod(gold,pivot+Y*(y-6),pivot+Y*(y+6),74,22)
    section(dark,[(-399,25),(-394,41),(-380,47),(-340,45),(-335,41)])
    section(gold,[(-385,41),(-381,47),(-373,47),(-369,44)])
    rod(lens,pivot-Y*399,pivot-Y*404,23.,18)
    for i in range(18):
        a=i*tau/18
        block(nickel,pivot+(X*cos(a)+Z*sin(a))*45-Y*351,(5,21,6),rot=(0,-a,0))
    wheel=pivot-Y*285-Z*26
    rod(nickel,wheel-X*71,wheel+X*71,7.,10)
    for s in (-1,1):
        rod(gold,wheel+X*s*58,wheel+X*s*75,23.,16,bevel=2.)
        rod(dark,wheel+X*s*72,wheel+X*s*79,14.,12)
    section(lens,[(259,63),(263,62),(274,44)])
    turn(dark,pivot,[(236,67),(240,78),(296,78),(307,87),(391,87),
                     (398,84),(399,77),(305,71),(275,64),(248,63)],28,Y,closed=True)
    for y,r in [(251,77),(315,87),(384,88)]:
        turn(gold,pivot,[(y,r-2),(y,r+3),(y+11,r+3),(y+11,r-2)],26,Y,closed=True)
    for s in (-1,1):
        block(gold,pivot+Y*s*106+Z*86,(21,17,61),3)
        rod(dark,pivot+Y*(s*106-12)+Z*119,pivot+Y*(s*106+12)+Z*119,23,14)
    find=pivot+Z*119
    rod(gold,find-Y*159,find+Y*161,16.,16)
    rod(dark,find-Y*196,find-Y*135,19.,16)
    rod(dark,find+Y*120,find+Y*194,24.,16)
    rod(lens,find+Y*192,find+Y*198,19.,16)
    rod(lens,find-Y*194,find-Y*199,12.,14)
    # The folding star atlas is inset in the supporting board. Pin pricks
    # and ruled lines are geometry, including the two free-form star groups.
    board=joint('Fold-out atlas',(0,0,0))
    board.rotation_euler.z=.55
    attach(board)
    paper=material('Indigo chart paper','233c60',.05,.66,'canvas',nap=.31)
    block(teak,(0,0,5),(1120,467,10),3.)
    block(paper,(0,0,12),(1105,453,5),1.)
    for s in (-1,1):
        block(gold,(s*539,0,15),(4,427,2))
        block(gold,(0,s*211,15),(1080,3,2))
        block(leather,(s*556,0,9),(17,462,18),3.)
        for t in (-1,1):
            p=V((s*525,t*197,15))
            rod(gold,p-Z*2,p+Z*4,7.,8)
        center=V((387*s,0,15))
        loop(gold,center,117,.95,n=28,seg=4,scale=(1,1.45))
        order=[(-57,-81),(-21,-43),(21,-75),(46,-6),(53,60),(6,94),(-38,56)]
        stars=[]
        for i,(x,y) in enumerate(order):
            p=center+X*(x*s)+Y*(y*s)+Z*.8
            stars.append(p)
            rod(mint,p-Z*2,p+Z*2,7 if i%3==0 else 4.,5)
        for a,b in zip(stars,stars[1:]):
            rod(gold,a,b,1.4,5)
        for j in range(9):
            p=center+X*(sin(37*j+s)*84)+Y*(cos(13*j-2*s)*121)
            rod(gold,p-Z*2,p+Z,2.35,4)

    mesh_objects()


if __name__ == "__main__":
    build()
