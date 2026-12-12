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
    rbsdf.inputs["Base Color"].default_value = (0.68, 0.017, 0.058, 1.0)
    rbsdf.inputs["Roughness"].default_value = 0.04
    rbsdf.inputs["IOR"].default_value = 1.76
    rbsdf.inputs["Transmission Weight"].default_value = 0.54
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
    # Pinch the velvet under each stud before compressing the padding.
    for vertex in cushion.data.vertices:
        theta=math.atan2(vertex.co.y,vertex.co.x)
        if vertex.co.z>0:
            vertex.co.z*=1.-.22*max(math.cos(theta*8.),0.)**2
    cushion.scale.z=.55
    cushion.location.z=.144
    cushion.parent = plinth

    # Brass Claw Cradle + Twin Halo Support Posts (Z = 0.08 .. 0.44)
    brass_objs = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.061, depth=0.047, location=(0, 0, 0.257))
    ped_col = bpy.context.active_object
    brass_objs.append(ped_col)

    for i in range(4):
        ang = i * (math.pi * 0.5) + math.pi * 0.25
        bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.014, depth=0.149, location=(0.103 * math.cos(ang), 0.103 * math.sin(ang), 0.338))
        prong = bpy.context.active_object
        prong.rotation_euler = (-0.28 * math.sin(ang), 0.28 * math.cos(ang), 0)
        bpy.context.view_layer.objects.active = prong
        bpy.ops.object.transform_apply(rotation=True)
        brass_objs.append(prong)

    # Horizontal crossbar tying the two outer columns together
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0.115))
    bar = bpy.context.active_object
    bar.scale = (0.576, 0.036, 0.03)
    bpy.context.view_layer.objects.active = bar
    bpy.ops.object.transform_apply(scale=True)
    brass_objs.append(bar)

    for sign in (-1.0, 1.0):
        bpy.ops.mesh.primitive_cylinder_add(vertices=14, radius=0.016, depth=0.34, location=(sign * 0.279, 0, 0.25))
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
    for p in gem.data.polygons:
        p.use_smooth=False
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
    ld.energy = 1.4
    ld.color = (1.0, 0.55, 0.58)
    lobj = bpy.data.objects.new("RelicGlow", ld)
    lobj.location = (0, -0.18, 0.38)
    scene.collection.objects.link(lobj)
    lobj.parent = plinth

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
    # Ruby reliquary. The jewel hangs on the stationary inner fork,
    # leaving an unbroken race for the outer halo.
    gold=material('Ormolu','e7b35f',.77,.3,coat=.21,glow=('b4773b',.105))
    wood=material('Figured rosewood','7e3023',.08,.39,'walnut',coat=.69)
    black=material('Ebony','271018',.24,.3,'walnut',coat=.65)
    red=material('Garnet','ae1034',.18,.17,'glass',coat=.86,glow=('ac071b',.38))
    ivory=material('Seed pearl','fff4d3',.14,.24,'enamel',coat=.87,iridescent=.16)
    mint=material('Aventurine enamel','128882',.22,.23,'enamel',coat=.83,glow=('1b7763',.083))
    silk=material('Gold thread','ffbb5d',.41,.36,'canvas',nap=.74)
    # Inlaid marquetry plinth with a gold cord and small seed pearls.
    turn(black,ORIGIN,[(0,295),(7,311),(17,311),(29,296)],32)
    turn(wood,ORIGIN,[(34,295),(39,305),(83,305),(89,296)],32)
    turn(black,ORIGIN,[(90,299),(97,307),(113,307),(121,301)],32)
    for z,r in [(26,302),(88,302),(115,304)]:
        loop(gold,Z*z,r,4.,n=32,seg=5)
    for j in range(24):
        a=tau*j/24
        d=X*cos(a)+Y*sin(a)
        p=d*302+Z*60
        turn(gold,p,[(-4,20),(6,20)],4,d,along=Z,smooth=False)
        turn(red if j%2==0 else mint,p,[(5,12),(9,12)],4,d,along=Z,smooth=False)
    loop(silk,Z*145,204,3.6,n=36,seg=6)
    for j in range(8):
        a=tau*j/8
        u=X*cos(a)+Y*sin(a)
        bead(gold,u*144+Z*172,(9,9,6),8,4)
        tube(silk,[u*r+Z*z for r,z in [(81,152),(96,165),(129,171),(151,172),(183,164),(204,151)]],2.6,5)
    center=Z*400
    turn(gold,ORIGIN,[(231,47),(239,62),(259,94),(272,106),(281,99)],24)
    turn(black,ORIGIN,[(236,58),(245,79),(255,89)],24)
    # A pair of slim rising stems carries the gem without entering the hoop's sweep.
    for s in (-1,1):
        p=X*279*s
        turn(black,p,[(113,37),(127,43),(145,43),(176,31),(225,21),(321,19),(358,26),(386,33)],14)
        turn(gold,p,[(145,43),(155,44),(166,39)],14)
        for z,r in [(217,26),(325,24),(363,28)]:
            rod(gold,p+Z*(z-5),p+Z*(z+5),r,12)
        c=center+p
        rod(black,center+X*178*s,center+X*326*s,12.,12)
        rod(gold,center+X*258*s,center+X*315*s,44.,18)
        turn(black,c,[(30,38),(41,44),(59,36),(72,19),(94,17)],14,X*s)
        turn(gold,c,[(83,21),(91,27),(116,25),(124,17)],14,X*s)
        bead(mint,c+X*120*s,(32,21,21),12,6)
        bead(ivory,c+X*148*s,10.,10,6)
        tube(gold,bezier(center+X*182*s,X*152*s+Z*411,X*194*s+Z*278,
                         X*62*s+Z*260,19),11.,7)
        # Rococo brace, returning from the hinge back to its wooden column.
        tube(gold,bezier(c+X*89*s,(418*s,0,313),(346*s,0,294),(279*s,0,191),16),7.,6)
    # Bright prong tips, aligned to the four original claws.
    for j in range(4):
        a=tau*j/4+pi/4
        p=X*cos(a)+Y*sin(a)
        bead(gold,p*125+Z*406,(17,17,23),10,6)
        bead(ivory,p*141+Z*407,9.,9,5)
    # Settings stay in the hoop's local XY plane. Every jewel and the
    # braided rim rotates with the existing animation, clear of the cushion.
    follow('RotatingHalo',center)
    for side in [-1,1]:
        loop(black,center+Z*15*side,230,6.,n=36,seg=5)
        loop(gold,center+Z*16*side,236,3.4,n=36,seg=5)
        for j in range(12):
            a=tau*(j+.5)/12
            p=center+(X*cos(a)+Y*sin(a))*230+Z*side*16
            rod(gold,p,p+Z*side*6,10.,8)
            rod(red if j%2==0 else mint,p+Z*side*5,p+Z*side*9,6.4,8)
    exhibition_view((945,-1910,1010),(0,0,316),58)

    mesh_objects()


if __name__ == "__main__":
    build()
