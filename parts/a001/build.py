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
    cbsdf.inputs["Base Color"].default_value = (0.042, 0.56, 0.37, 1.0)
    cbsdf.inputs["Roughness"].default_value = 0.06
    cbsdf.inputs["IOR"].default_value = 1.54
    cbsdf.inputs["Transmission Weight"].default_value = 0.76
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
        v.co.x *= .658
        v.co.y *= .658
        v.co.z *= 1.15
        v.co.z += 0.46
    me_c = bpy.data.meshes.new("CrystalPrismMesh")
    bm.to_mesh(me_c)
    bm.free()
    prism = bpy.data.objects.new("CrystalPrism", me_c)
    scene.collection.objects.link(prism)
    prism.data.materials.append(mat_crystal)
    set_smooth_and_uv(prism)
    for polygon in prism.data.polygons:
        polygon.use_smooth = False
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
    ld.energy = .22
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
    # Bronze-framed prism, now held by a three-vane rotating jewel carriage.
    gold=material('Rolled brass','f2bf73',.76,.27,coat=.27,glow=('b8803c',.086))
    black=material('Blackened steel','342927',.53,.34,'hammered')
    jade=material('Malachite lacquer','0a5453',.17,.24,'enamel',coat=.91,glow=('147662',.079))
    glint=material('Luminous dial','93fff0',.08,.17,'glass',glow=('3aefd5',1.88))
    nickel=material('Bearing nickel','c8b998',.79,.25)
    turn(black,ORIGIN,[(0,271),(3,286),(13,286),(18,276)],36)
    turn(jade,ORIGIN,[(18,277),(21,283),(55,283),(61,278)],36)
    for z in (18,57,77):
        loop(gold,Z*z,280,3.7,n=36,seg=5)
    turn(black,ORIGIN,[(78,222),(82,225),(95,224),(98,218)],40)
    turn(jade,ORIGIN,[(97,218),(100,223),(132,223),(136,217)],40)
    for j in range(24):
        a=tau*j/24
        d=X*cos(a)+Y*sin(a)
        block(gold,d*251+Z*81,(31 if j%3==0 else 16,4,4),rot=(0,0,a))
        block(nickel,d*282+Z*39,(8,8,24 if j%3==0 else 11),rot=(0,0,a))
        if j%3==0:
            rod(glint,d*278+Z*39,d*288+Z*39,5.7,8)
    turn(black,ORIGIN,[(137,136),(145,138),(153,131),(157,117)],36)
    turn(gold,ORIGIN,[(155,112),(163,115),(167,99)],32)
    turn(jade,ORIGIN,[(162,99),(175,86),(189,56),(228,38)],28)
    loop(glint,Z*164,106,4.2,n=32,seg=6)
    for s in (-1,1):
        p=X*180*s
        turn(jade,p,[(117,42),(142,45),(161,43),(183,33),(202,24)],18)
        turn(jade,p,[(606,24),(648,34),(663,42),(682,43),(710,32)],18)
        for z,r in [(156,45),(196,31),(638,34),(669,45)]:
            rod(gold,p+Z*(z-4),p+Z*(z+4),r,16)
        # Loads transfer to a pair of curved outer outriggers at each shoulder.
        pts=bezier(p+Z*669,X*s*515+Z*627,X*s*543+Z*395,X*s*219+Z*115,27)
        tube(jade,pts,17.,8,ref=Y)
        tube(gold,[q+X*s*15 for q in pts],4.,6,ref=Y)
        for i in (5,13,21):
            q=pts[i]
            rod(black,q-Y*21,q+Y*21,18.,12)
            rod(gold,q-Y*24,q+Y*24,12.,12)
            rod(glint,q-Y*26,q+Y*26,5.,9)
        # The two stays tie the curved handles to the main bearing posts.
        q=pts[13]
        rod(black,p+Z*434,q,9.,9)
        rod(gold,q,q+X*s*25,21.,12)
        rod(nickel,q+X*s*20,q+X*s*36,16.,12)
        rod(gold,q+X*s*33,q+X*s*45,11.,10)
        tube(gold,bezier(p+Z*693,X*s*104+Z*699,X*s*120+Z*642,Z*641,15),6.,7)
    for z in (687,757):
        block(black,(0,0,z),(388,67,16),5)
        block(gold,(0,0,z),(331,72,6))
    turn(jade,ORIGIN,[(614,31),(642,51),(681,61),(692,50)],24)
    turn(gold,ORIGIN,[(757,52),(777,54),(789,32),(795,19)],24)
    bead(jade,Z*796,25.,16,8)
    loop(gold,Z*795,25,3.,n=20)
    follow('CrystalPrism')
    for s in (-1,1):
        c=Z*460
        axis=Z*s
        turn(gold,c,[(168,55),(184,62),(193,57),(207,43),(221,36)],20,axis)
        rod(black,c+axis*185,c+axis*192,63,20)
    for i in range(3):
        a=tau*i/3
        pts=[]
        for j in range(23):
            t=j/22
            b=a+.78*t
            r=54+85*sin(pi*t)**.74
            pts.append(V((cos(b)*r,sin(b)*r,273+374*t)))
        tube(gold,pts,4.5,7)
        bead(jade,pts[11],(8,8,22),10,5)
        bead(glint,pts[11],10.2,10,5)
    exhibition_view((1060,-2130,784),(0,0,400),57)

    mesh_objects()


if __name__ == "__main__":
    build()
