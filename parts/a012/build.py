"""Boreal No. 4 • oscillating pedestal fan.
Run with Blender 5.3: blender -b -t 2 -P build.py -- --out part.gltf
Dimensions in millimetres. All formed metal, enamel, bezels and surface
maps are generated locally. Single synchronized take at 30 frames/second.
"""
UNIT=.001
TILE=72
MAPSIZE=128
FRAMES=240
LOOP='June afternoon | oscillation and paddle sweep'

import base64
import json
import struct
import sys
import tempfile
import zlib
from pathlib import Path
from math import acos, atan2, cos, pi, radians, sin, sqrt, tau

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector as V

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.world = bpy.data.worlds.new('Workshop')
scene.world.use_nodes = True
scene.render.engine = 'CYCLES'
scene.render.threads_mode = 'FIXED'
scene.render.threads = 2
scene.cycles.samples = 16
scene.cycles.use_denoising = False
scene.cycles.use_adaptive_sampling = False
scene.render.fps = 30
scene.frame_start = 0
scene.frame_end = FRAMES
scene.render.resolution_x = 1920
scene.render.resolution_y = 1440
ORIGIN, X, Y, Z = [V(t) for t in ((0,0,0), (1,0,0), (0,1,0), (0,0,1))]
metalshop = {}
rig = None
batches = {}
pivots = {None: ORIGIN}
objects = []
links = {}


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


def key(ob, f, rot=None, move=None):
    if rot is not None:
        ob.rotation_euler = rot
        ob.keyframe_insert('rotation_euler', frame=f)
    if move is not None:
        ob.location = (pivots[ob] + V(move) - pivots[ob.parent])*UNIT
        ob.keyframe_insert('location', frame=f)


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


def shadow_bake():
    """Cycles vertex AO, gently limited to simulate darkening at sockets and seams."""
    scene.frame_set(0)
    bpy.context.view_layer.update()
    # Bake the assembled pose once, so every material sees the same occluders.
    vs,fs,offsets = [],[],[]
    for ob in objects:
        off = len(vs)
        offsets.append(off)
        vs.extend([ob.matrix_world@v.co for v in ob.data.vertices])
        fs.extend([tuple(off+i for i in f.vertices) for f in ob.data.polygons])
        ob.hide_render=True
    mesh = bpy.data.meshes.new('Cavity cast')
    mesh.from_pydata(vs,[],fs)
    mesh.update()
    mesh.materials.append(objects[0].data.materials[0])
    temp = bpy.data.objects.new('Cast',mesh)
    scene.collection.objects.link(temp)
    attrs = mesh.color_attributes
    attrs.active_color = attrs.new(name='Recesses',type='FLOAT_COLOR',domain='POINT')
    temp.select_set(True)
    bpy.context.view_layer.objects.active=temp
    bpy.ops.object.bake(type='AO', target='VERTEX_COLORS')
    raw = np.empty(len(vs)*4, dtype='f')
    attrs.active_color.data.foreach_get('color',raw)
    a = raw[::4].copy()
    # Diffuse MC sampling noise without blurring across separately modelled pieces.
    edges = np.empty(len(mesh.edges)*2,dtype='i')
    mesh.edges.foreach_get('vertices',edges)
    src,dst = np.concatenate((edges[::2],edges[1::2])),np.concatenate((edges[1::2],edges[::2]))
    for _ in range(2):
        a = (a*2 + np.bincount(src,a[dst],minlength=len(vs)))/(2+np.bincount(src,minlength=len(vs)))
    bpy.data.objects.remove(temp,do_unlink=True)
    bpy.data.meshes.remove(mesh)
    for ob,off in zip(objects,offsets):
        ob.hide_render=False
        attrs=ob.data.color_attributes
        col=attrs.new(name='Cavity',type='BYTE_COLOR',domain='POINT')
        attrs.active_color=col
        rgba=np.ones((len(col.data),4),dtype='f')
        rgba[:,:3]=(.55+.45*np.clip(a[off:off+len(col.data)],0,1))[:,None]
        col.data.foreach_set('color',rgba.reshape(-1))
    print('Cycles AO coverage:',round(float(a.mean()),4))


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


def camera(pos,target,lens=53):
    data=bpy.data.cameras.new('Exhibition lens')
    data.lens=lens
    data.clip_start=.002
    ob=bpy.data.objects.new('Exhibition lens',data)
    ob.location=V(pos)*UNIT
    ob.rotation_euler=(V(target)-V(pos)).to_track_quat('-Z','Y').to_euler()
    scene.collection.objects.link(ob)
    scene.camera=ob


def export():
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    path=Path(args[args.index('--out')+1] if '--out' in args else
              args[0] if args else Path(__file__).with_name('part.gltf')).resolve()
    path.parent.mkdir(exist_ok=True,parents=True)
    mesh_objects()
    shadow_bake()
    # Repeat subassemblies by sharing mesh data rather than re-serializing it.
    for source, replicas in links.items():
        for destination in replicas:
            for ob in source.children:
                dup=ob.copy()
                dup.parent=destination
                scene.collection.objects.link(dup)
    scene.frame_set(0)
    with tempfile.TemporaryDirectory() as directory:
        glb=Path(directory)/'piece.glb'
        bpy.ops.export_scene.gltf(filepath=str(glb), export_format='GLB',
            export_materials='EXPORT', export_yup=True, export_texcoords=True,
            export_normals=True, export_vertex_color='ACTIVE', export_cameras=bool(FRAMES),
            export_lights=bool(FRAMES), export_skins=False, export_morph=False,
            export_animations=bool(FRAMES), export_animation_mode='SCENE',
            export_frame_range=True, export_optimize_animation_size=True,
            export_current_frame=True)
        raw=glb.read_bytes()
    n=struct.unpack_from('<I',raw,12)[0]
    doc=json.loads(raw[20:20+n])
    if FRAMES:
        # Hand the player a single synchronized take, including on clients
        # that load only the first animation in a model.
        take=dict(name=LOOP,channels=[],samplers=[])
        for clip in doc['animations']:
            offset=len(take['samplers'])
            for channel in clip['channels']:
                channel['sampler']+=offset
                take['channels'].append(channel)
            take['samplers'].extend(clip['samplers'])
        doc['animations']=[take]
    blob=raw[n+28:]
    doc['buffers'][0].update(uri='data:application/octet-stream;base64,'+base64.b64encode(blob).decode(),
                              byteLength=len(blob))
    add_maps(doc)
    # Stage the finished file atomically so an interrupted rebuild is harmless.
    tmp=path.with_suffix('.staging')
    try:
        tmp.write_text(json.dumps(doc,separators=(',',':'))+'\n',encoding='utf-8')
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    print('Wrote',path,path.stat().st_size,'bytes')

jade=material('Juniper enamel','126557',.14,.24,'enamel',coat=.92,glow=('216c60',.075))
dark=material('Bottle green','133933',.12,.30,'enamel',coat=.82,glow=('105346',.085))
jet=material('Black bakelite','201e1b',.14,.31,'enamel',coat=.55)
iron=material('Hardened iron','363d44',.55,.47,'brushed')
copper=material('Copper patina','a36037',.64,.32,'hammered',glow=('855638',.093))
brass=material('Golden spring wire','d6a360',.73,.28,'brushed',coat=.21,glow=('9c713e',.078))
paddle=material('Rolled brass','efb962',.58,.32,'brushed',coat=.26,glow=('bf7b37',.11))
chrome=material('Brushed nickel','b7c0bb',.84,.23,'brushed')
leather=material('Woven cord','674331',.04,.66,'hammered',nap=.73)
lampglass=material('Honey lamp','ff941e',.09,.11,'glass',glass=.27,glow=('ff6923',3.4))
ivory=material('Fired sand','e3ca91',.11,.35,'enamel',coat=.41)

# The cast foot. A nested pair of reveal lines wraps the oval outline.
base=V((0,17,0))
oval=(1.,1.19)
turn(jet,base,[(0,91),(1,94),(6,94),(9,92)],56,scale=oval)
turn(dark,base,[(7,92),(9,97),(13,99),(17,98),(20,96),(23,90)],56,scale=oval)
turn(jade,base,[(20,90),(23,91),(26,90),(31,84),(35,76),(37,66),(39,50),(40,18)],56,scale=oval)
turn(brass,base,[(15,98),(16,99),(19,98),(20,95)],56,scale=oval)
loop(brass,base+Z*30,85,1.15,Z,n=56,seg=6,scale=oval)
# Upper bearing grows continuously from the waist of the casting.
axis=V((0,22,0))
turn(jade,axis,[(34,56),(37,53),(41,47),(50,38),(64,32),(85,29),(121,25),
                (140,27),(149,32),(153,32)],40,scale=(1.,1.16))
turn(brass,axis,[(144,29),(146,33),(150,34),(154,32),(155,29)],36,scale=(1.,1.16))
turn(iron,axis,[(154,26),(157,25),(165,25),(168,22)],28)
for i in range(10):
    a=i*tau/10
    pts=[]
    for z,r in ((39,49),(50,38),(64,32),(85,29),(121,25),(144,28)):
        pts.append(axis+V((r*cos(a),1.16*r*sin(a),z)))
    tube(dark,pts,1.9,6)
# Selector in a stepped brass escutcheon and jewel pilot light.
dial=V((0,-49,38))
n=V((0,-.18,1)).normalized()
turn(jet,dial,[(-3,19),(1,18),(3.5,17),(4,13)],24,n)
turn(brass,dial,[(2,18),(3.2,19),(4.8,19),(5,16),(3.8,16)],28,n,closed=True)
turn(jet,dial,[(3.5,12),(6,12),(12,10),(13,8)],20,n)
block(ivory,dial+n*13,(4.2,21,4.5),1.2,(.18,0,-.69))
for i in range(5):
    a=(i-2)*.84
    block(brass,dial+V((sin(a)*23,-cos(a)*23,-cos(a)*3.4)),(2.8,5.5,7),rot=(.18,0,a))
pilot=V((39,-38,36.6))
rod(brass,pilot-n*4,pilot+n*3.2,7.2,16,bevel=1.1)
bead(lampglass,pilot+n*3.2,(5.5,5.5,4.1),16,7,n)
lamp('Pilot light',pilot+n*7.8,'ff8827',.012)

# Secondary desk switch with a braided return lead. The weave is wound
# around the centreline in the transverse frame of each spline sample.
wire=bezier((0,121,17),(0,192,4),(-166,182,4.2),(-166,111,4.2),40)
wire+=bezier(wire[-1],(-166,13,4.2),(-147,-110,4.2),(-274,-110,15),36)[1:]
tube(jet,wire,3.65,9,ref=Z)
for s in (-1,1):
    strip=[]
    for i,point in enumerate(wire):
        a=wire[min(i+1,len(wire)-1)]-wire[max(i-1,0)]
        u,v,_=frame(a,Z)
        strip.append(point+(u*cos(i*2.05)+v*sin(i*2.05))*(s*3.04))
    tube(leather,strip,1.13,6)
rod(jet,(0,119,17),(0,146,13),9.,16,5.4)
remote=V((-306,-110,0))
rod(jet,remote+X*49+Z*13,remote+X*23+Z*16,6.,12,8.)
for i in range(4):
    p=remote+X*(45-i*4)+Z*(13+i*.5)
    rod(leather,p,p-X*2,7.8+i*.25,12)
turn(jet,remote,[(0,29),(1,33),(4,34),(17,34),(22,32),(26,28),(28,21)],36)
turn(brass,remote,[(4,33),(5,35),(7,35),(8,33)],36)
turn(jade,remote,[(17,33),(19,35),(23,33),(26,30),(29,23),(30,14)],36)
loop(brass,remote+Z*28,26,1.36,n=36,seg=6)
turn(brass,remote,[(28,14),(30,18),(33,18),(34,16)],28)
turn(jet,remote,[(32,13),(39,13),(42,12),(44,8),(45,1)],24)
loop(brass,remote+Z*40,12.6,.6,n=28,seg=5)
for s in (-1,1):
    p=remote+X*s*22+Z*29
    rod(chrome,p-Z*5,p+Z,2.3,10)
    block(jet,p+Z,(3,.8,.55),rot=(0,0,s*.4))

# One moving head, a separate rotor spindle and no hidden scale tricks.
h=263.
swing=joint('Oscillator',(0,22,h))
attach(swing)
turn(dark,axis,[(162,24),(165,32),(171,33),(179,30),(191,25),(210,32),(225,48)],32)
turn(brass,axis,[(166,33),(169,34),(171,33)],32)
hub=V((0,0,h))

def barrel(mat,y0,y1,r,n=32,e=0):
    rod(mat,hub+Y*y0,hub+Y*y1,r,n,bevel=e)

# Motor shell, thrust bearing, longitudinal ribs and rear ventilation screen.
turn(jade,hub,[(-44,49),(-40,62),(-36,68),(-30,70),(-19,71),(35,71),
               (60,69),(79,64),(93,54),(101,41),(105,27),(106,13)],48,Y)
barrel(brass,-34,-29,71,48,1.1)
barrel(dark,-21,-10,72,48,1)
barrel(brass,31,36,72.4,48,1.25)
barrel(copper,88,94,57,40,1.25)
barrel(jet,97,106,43,36,1.2)
barrel(brass,103.8,109,20,28,1.)
barrel(jade,108,111,16,28,1.)
for i in range(18):
    a=i*tau/18
    r=X*cos(a)+Z*sin(a)
    tube(dark,[hub+Y*y+r*d for y,d in ((-11,71),(29,71),(37,71),(61,69),(76,65))],2.1,6)
    rod(brass,hub+Y*105+r*17,hub+Y*105+r*40,1.48,6)
loop(brass,hub+Y*105,42.4,2.5,Y,42)
loop(chrome,hub+Y*105,34.4,1.25,Y,36)
for s in (-1,1):
    # Side badges double as tilt pivots.
    p=hub+s*X*65+Y*13
    turn(brass,p,[(0,19),(6,20),(10,19),(14,16),(16,13)],24,s*X)
    rod(jet,p+s*X*15,p+s*X*20,11,20)
    block(chrome,p+s*X*20,(2.5,16,2.2),rot=(.55,0,0))
# Pull-to-oscillate knob, strain relief and a woven jumper.
knob=V((0,61,h))
turn(brass,knob,[(63,10),(68,11),(71,10),(73,5),(83,5)],20)
turn(jet,knob,[(78,6),(81,11),(85,12),(89,11),(92,7)],20)
loop(brass,knob+Z*85,11.7,.9,Z,22,5)
p=V((0,77,211))
rod(jet,p+Z*8,p-Z*16,8,12,bevel=1.)
# A braided power lead runs down the back of the oscillating head into the bearing.
cord=bezier(p-Z*14,(0,91,153),(0,61,173),(0,46,173),28)
tube(jet,cord,3.4,8,ref=X)
for s in (-1,1):
    strand=[]
    for i,point in enumerate(cord):
        w=cord[min(i+1,len(cord)-1)]-cord[max(i-1,0)]
        u,v,_=frame(w,X)
        strand.append(point+(u*cos(i*1.9)+v*sin(i*1.9))*(s*2.87))
    tube(leather,strand,1.05,5)

# Back and front cages. Spokes are bent as a continuous S rather than
# straight radial bars. Each soldered ring follows the bowed cage.
def guard(t,angle,front):
    r=(29 if front else 62)+(193-(29 if front else 62))*t
    y=-142+33*t*t if front else -35-15*t*t
    phase=angle+(.30 if front else -.13)*sin(pi*t)+.18*t
    return hub+V((cos(phase)*r,y,sin(phase)*r))

for i in range(24):
    a=i*tau/24
    tube(brass,[guard(k/10,a,True) for k in range(11)],1.78,6)
    if i%2==0:
        tube(chrome,[guard(k/7,a,False) for k in range(8)],2.44,7)
    if i%3==0:
        j=guard(1,a,True)
        k=guard(1,a,False)
        rod(brass,j,k,3.25,8)
        rod(copper,j-Y*5,j+Y*6,4.5,8)
        rod(copper,k-Y*5,k+Y*5,4.5,8)
for front,ts in [(True,[.25,.55,.81,1.]),(False,[.45,1.])]:
    for t in ts:
        v=guard(t,0,front)
        r=(v-hub-Y*v.y).length
        loop(brass if front else chrome,hub+Y*v.y,r,3.24 if t==1 else 1.55,Y,n=72,seg=6)

# Swept pressed paddles with a slight helical twist and rounded outside corners.
rotor=joint('Four paddles',(0,-81,h),swing)
attach(rotor)
barrel(iron,-112,-38,13,28,2)
for i in range(4):
    a=tau*i/4
    sections=[]
    for j in range(25):
        t=j/24
        r=18+160*t
        middle=a-.40*t+.11*sin(t*pi)
        breadth=.092+.42*sin(pi*(.025+.966*t))**.42
        outline=[]
        for k in range(20):
            phi=tau*k/20
            chord=cos(phi)
            theta=middle+chord*breadth
            rise=chord*(5.2+10*sin(t*pi*.8))+3.8*t*(1-chord*chord)+1.65*sin(phi)
            outline.append(hub+V((cos(theta)*r,-80+rise,sin(theta)*r)))
        sections.append(outline)
    loft(paddle,sections)
    for off in [-.13,.13]:
        u=X*cos(a+off)+Z*sin(a+off)
        rod(copper,hub+u*34-Y*90,hub+u*34-Y*72,2.85,8)
turn(copper,hub,[(-110,9),(-109,20),(-103,26),(-93,30),(-86,30),(-80,26),(-77,18)],36,Y)
barrel(brass,-111,-108,13,20,1)
# The stationary enamel boss carries an original winged medallion.
attach(swing)
barrel(brass,-148,-138,35,40,1.8)
barrel(jade,-150,-147,31,40,.8)
loop(brass,hub-Y*150,28,.95,Y,40,5)
badge=hub-Y*150.45
for s in (-1,1):
    for j in range(3):
        a=badge+V((s*3,0,6-6*j))
        b=badge+V((s*(23-4*j),0,9-6*j))
        block(brass,(a+b)/2,((b-a).length,1.6,3.7),rot=(0,-s*.18,0))
for size,mat,y in [(9,brass,0),(6,dark,1.35),(3.8,brass,2.65)]:
    rod(mat,badge-Y*y,badge-Y*(y+1.6),size,4,smooth=False)

for f in range(FRAMES+1):
    t=tau*f/FRAMES
    # The return stroke lingers slightly at the stops.
    key(swing,f,(0,0,.49*sin(t-.26)+.023*sin(3*(t-.26))))
    key(rotor,f,(0,9*t+.04*sin(2*t),0))
camera((460,-1220,495),(0,0,235),56)
export()
