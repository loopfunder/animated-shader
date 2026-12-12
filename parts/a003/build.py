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
    absdf.inputs["Emission Color"].default_value = (1.0,.28,.026,1.)
    absdf.inputs["Emission Strength"].default_value = 1.48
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
    ld.energy = 1.8
    ld.color = (1.0, 0.72, 0.32)
    lobj = bpy.data.objects.new("LanternWarmLight", ld)
    lobj.location = (0, 0, 0.38)
    scene.collection.objects.link(lobj)
    lobj.parent = lantern_frame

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
    # An oval spun-copper rain hood folds down over a cream reflector.
    copper=material('Aged copper','b66638',.71,.34,'hammered',coat=.24,glow=('a5511c',.085))
    brass=material('Honed brass','eca749',.76,.31,glow=('d97721',.10))
    wine=material('Oxblood enamel','76251b',.21,.24,'enamel',coat=.79)
    iron=material('Graphite','27272a',.52,.43)
    cream=material('Reflector','ffe5bb',.42,.38,'enamel',glow=('ff9624',.22))
    honey=material('Honey glass','ff9218',.07,.18,'glass',glow=('ff9927',2.36))
    # Turned cast foot with a broad kerosene well and wick adjuster.
    turn(iron,ORIGIN,[(0,209),(4,224),(13,225),(17,221)],36)
    turn(wine,ORIGIN,[(17,218),(21,229),(41,231),(58,223),(60,218)],36)
    turn(brass,ORIGIN,[(45,229),(52,233),(58,229),(63,218)],32)
    loop(brass,Z*71,220,4.,n=36,seg=5)
    for i in range(20):
        a=i*tau/20
        d=X*cos(a)+Y*sin(a)
        rod(brass,d*227+Z*33,d*237+Z*33,6,7)
    c=-Y*198+Z*45
    turn(iron,c,[(7,31),(38,35),(51,31),(61,18),(84,11)],18,-Y)
    turn(brass,c,[(65,12),(77,16),(81,32),(98,32),(105,26)],20,-Y)
    for j in range(14):
        a=j*tau/14
        block(copper,c-Y*90+(X*cos(a)+Z*sin(a))*32,(6,17,7),rot=(0,-a,0))
    rod(wine,c-Y*104,c-Y*107,19,16)
    block(brass,c-Y*107,(30,4,5),rot=(0,.8,0))
    # The roof is hollow. The underside catches a little amber bounce.
    oval=(1.092,.716)
    turn(copper,ORIGIN,[(637,139),(644,167),(621,227),(610,344),(584,438),
                          (579,464),(569,465),(579,430),(602,339),(613,228)],48,closed=True,scale=oval)
    turn(cream,ORIGIN,[(573,435),(598,344),(609,222),(611,207),(615,236),
                        (605,344),(582,433)],44,closed=True,scale=oval)
    loop(brass,Z*575,463,7.4,n=48,seg=7,scale=oval)
    for i in range(16):
        a=tau*i/16
        u=X*1.092*cos(a)+Y*.716*sin(a)
        pts=[u*r+Z*z for r,z in [(147,641),(227,621),(344,610),(438,584),(462,575)]]
        tube(brass,pts,4.2,6)
    turn(copper,ORIGIN,[(706,76),(715,101),(734,93),(740,84)],28)
    loop(brass,Z*718,101,4.,n=24,seg=5)
    for i in range(14):
        a=tau*i/14
        block(iron,(X*cos(a)+Y*sin(a))*93+Z*727,(16,19,11),rot=(0,0,a))
    # Guard stay collars and a warm inner diffuser. Clearance to the moving
    # shutter assembly is maintained by placing its blades inside the guards.
    for i in range(4):
        d=X*cos(pi*.25+i*pi*.5)+Y*sin(pi*.25+i*pi*.5)
        for z in (206,556):
            rod(brass,d*160+Z*(z-19),d*160+Z*(z+19),19,12)
        pts=[]
        for j in range(17):
            a=pi*.25+i*pi*.5+pi*.5*j/16
            pts.append(V((cos(a)*165,sin(a)*165,206+350*j/16)))
        tube(iron,pts,5.8,6)
    for z in (207,556):
        loop(brass,Z*z,164,5.6,n=36,seg=6)
    loop(copper,Z*652,155,6.5,n=32,seg=6)
    loop(brass,Z*691,112,5.5,n=28,seg=5)
    turn(honey,ORIGIN,[(171,49),(191,62),(255,72),(389,66),(510,52),(597,43)],18)
    follow('ShutterCollar',(0,0,125))
    for z in (92,169):
        rod(copper,Z*(z-7),Z*(z+7),183,28)
    turn(wine,ORIGIN,[(98,174),(103,178),(161,178),(165,174)],32)
    for i in range(18):
        a=tau*i/18
        d=X*cos(a)+Y*sin(a)
        p=d*177+Z*132
        block(iron,p,(7,35,34),rot=(0,0,a))
        block(honey,p+d*4,(6,21,23),rot=(0,0,a+.11))
        if i%3==0:
            rod(brass,p-d*3,p+d*12,11,8)
    # An inner set of narrow brass shutters sweeps over the lantern glass.
    for i in range(6):
        a=tau*i/6
        d=X*cos(a)+Y*sin(a)
        block(brass,d*144+Z*357,(4,19,382),rot=(0,0,a))
        block(copper,d*144+Z*363,(5,41,46),rot=(0,0,a))
        # A sunburst brass escutcheon and cut glass stud on every moving blade.
        rod(brass,d*145+Z*363,d*150+Z*363,26.,8)
        rod(wine,d*149+Z*363,d*152+Z*363,19.,8)
        rod(honey,d*151+Z*363,d*153+Z*363,11.,10)
        for s in (-1,1):
            block(copper,d*144+Z*(363+38*s),(6,28,18),rot=(0,0,a))
    loop(brass,Z*547,144,3.,n=32,seg=6)
    exhibition_view((981,-2340,1028),(0,0,411),57)

    mesh_objects()


if __name__ == "__main__":
    build()
