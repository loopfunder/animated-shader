"""Bellflower — enamel hummingbird automaton for the Animated Shader Lab.
Rebuild in Blender 5.3 with blender -b -t 2 -P build.py -- --out part.gltf
Lengths are given in millimetres, then exported at true scale in metres.
All surfaces, motions and textures are generated locally from this file.
"""
UNIT = .001
TILE = 58.
MAPSIZE = 128
FRAMES = 180
LOOP = 'Bellflower | twelve wing beats'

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

# A cam-driven automaton in champlevé enamel and turned wood.
# X points toward the flower. The bell slides in Z on a brass Scotch yoke.
gold=material('Champagne brass','eaba69',.77,.24,'brushed',coat=.27)
copper=material('Oxidised copper','a65d39',.67,.39,'hammered')
steel=material('Blued steel','344053',.68,.27,'brushed')
wood=material('French walnut','854222',.04,.39,'walnut',coat=.36)
black=material('Ebony','201d21',.17,.34,'walnut',coat=.31)
sea=material('Peacock enamel','03acac',.18,.27,'enamel',glow=('03868e',.075),coat=.87,iridescent=.25)
lapis=material('Cobalt enamel','236bbe',.19,.29,'enamel',glow=('1c5088',.14),coat=.89,iridescent=.29)
deep=material('Indigo cloisonne','224575',.26,.32,'enamel',glow=('254781',.11),coat=.85,iridescent=.19)
fern=material('Cypress enamel','289278',.23,.29,'enamel',glow=('228668',.068),coat=.80,iridescent=.16)
lime=material('Malachite enamel','7fbb71',.17,.24,'enamel',coat=.87)
ruby=material('Carmine enamel','c81743',.19,.26,'enamel',glow=('bc1336',.085),coat=.81,iridescent=.14)
coral=material('Tangerine enamel','ed5a2c',.16,.23,'enamel',coat=.75)
jet=material('Jet eye','141219',.09,.12,'glass',coat=.94,glass=.08)
amber=material('Honey pilot lamp','ffae38',.07,.16,'glass',glass=.24,glow=('ff7918',3.8))

def spindle(mat,c,z1,z2,r,n=28,e=.8):
    rod(mat,(*c,z1),(*c,z2),r,n,bevel=e)


def leaf(mat, start, end, normal, width, arch, bend=0., rib=True, length=7, seg=6,
         taper=.62, thickness=1.1):
    """A convex lens-section leaf. A drawn brass fillet climbs the central ridge."""
    d=V(end)-V(start)
    a,b,w=frame(d,normal)
    rows,centres,ribs=[],[],[]
    for i in range(length+1):
        t=i/length
        h=max(0.,sin(pi*t))
        c=V(start)+d*t+(a*arch+b*bend)*h
        half=width*(.055+.945*h**taper)*(.78+.37*t)
        depth=thickness*(.23+.77*h**.55)
        rows.append([c+a*(cos(tau*j/seg)*depth)+b*(sin(tau*j/seg)*half)
                     for j in range(seg)])
        centres.append(c)
        ribs.append(c+a*depth*.94)
    loft(mat,rows)
    if rib:
        tube(gold,ribs[:-1],[.61-.29*j/length for j in range(length)],4,ref=b)
        # The underside receives a narrow second fillet.
        if width > 9.1:
            tube(gold,[2*c-p for c,p in zip(centres,ribs)][:-1],
                 [.52-.26*j/length for j in range(length)],4,ref=b)
    return centres


# Ogee-moulded walnut drum. Radial brass flecks alternate with blue enamel.
turn(black,ORIGIN,[(0,84),(1,88),(4,91),(7,91),(10,87)],64)
turn(wood,ORIGIN,[(9,86),(11,93),(14,95),(17,93),(18,89),(20,87),
                  (34,87),(37,90),(39,90),(42,86),(43,82)],64)
turn(gold,ORIGIN,[(6,90),(7,92),(9,92),(11,89)],64)
spindle(gold,(0,0),17.6,20,89,64,.6)
spindle(gold,(0,0),33.5,35.7,89,64,.5)
turn(deep,ORIGIN,[(42.1,81),(43.8,80),(44.1,75)],64)
loop(gold,(0,0,43),80,1.3,n=64)
loop(gold,(0,0,44),71,.7,n=64,seg=5)
for i in range(32):
    a=tau*i/32
    radial=V((cos(a),sin(a),0))
    tang=Z.cross(radial)
    c=radial*87+Z*26.9
    # Flush cloisons on the sidewall. Rhombi are intentionally crisp.
    for dp, size, mat in [(0.,1,gold),(.63,.73,sea if i%4==0 else deep)]:
        vs=[c+v*size for v in (-Z*5.6,tang*7.6,Z*5.6,-tang*7.6)]
        loft(mat,[[v+radial*x for v in vs] for x in (dp-.15,dp+.76)],smooth=False)
    rod(gold,radial*75+Z*43.2,radial*75+Z*44.6,1.04,6)
    if i%2==0:
        # Compass-rose inlay follows the top plane of the lacquered lid.
        marquetry=[radial*69,radial*59+tang*3.8,radial*(38 if i%4==0 else 49),radial*59-tang*3.8]
        for k,col in ((1,gold),(-1,sea)):
            tr=[marquetry[j] for j in (0,k,2)]
            loft(col, [[q+Z*z for q in tr] for z in (43.5,44.35)],smooth=False)

# Yoke runs on a copper fork. The cam pin slides in a real open-ended track.
cx,cz=-22.,79.
for y in (-6,6):
    spindle(gold,(cx,y),43,51,10,20)
    turn(copper,(cx,y,0),[(49,9),(54,7.5),(60,5),(74,6),(80,7)],16)
rod(steel,(cx,-12,cz),(cx,14,cz),4,20)
rotor=joint('Drive wheel',(cx,0,cz))
attach(rotor)
for y in (-12,11):
    turn(gold,(cx,y,cz),[(-2,23),(-2,26),(-1,27),(1,27),(2,26),(2,23)],
         n=40,axis=Y,closed=True)
    rod(copper,(cx,y-2.3,cz),(cx,y+2.3,cz),6.4,18,bevel=.5)
    for i in range(6):
        a=tau*i/6
        spoke=V((sin(a),0,cos(a)))
        mid=V((cx,y,cz))
        rod(gold,mid+spoke*4,mid+spoke*24,2.3,7,1.3)
    for i in range(20):
        a=tau*i/20
        block(copper,(cx+26.9*sin(a),y,cz+26.9*cos(a)),(3,3,1.9),rot=(0,a,0))
rod(gold,(cx,-24,cz+8),(cx,-11,cz+8),2.4,16)
rod(ruby,(cx,-25,cz+8),(cx,-23,cz+8),3.7,16,bevel=.4)
rod(gold,(cx,12,cz),(cx,17,cz),3.8,14,bevel=.5)
attach()
# Bent drive bearing supports the long sliding shaft from behind the wheel.
tube(copper,bezier((cx,37,45),(cx,38,115),(cx,34,141),(cx,0,141)),4,9)
spindle(gold,(cx,37),43,51,8,16)
turn(gold,(cx,0,0),[(132,7),(134,8),(137,7),(145,7),(147,8),(149,7)],20)
spindle(steel,(cx,0),148,153,5,16)
slide=joint('Scotch yoke',(cx,0,cz))
attach(slide)
for dz in (-3.9,3.9):
    block(gold,(cx,-19,cz+dz),(26,5,2.4),.4)
for dx in (-12,12):
    block(gold,(cx+dx,-19,cz),(2.2,5,9),.5)
tube(steel,[(cx,-19,cz+4),(cx,-19,118),(cx,-17,121),(cx,-12,122),
            (cx,-3,122),(cx,0,125),(cx,0,197)],2.4,10,ref=X)
spindle(gold,(cx,0),166,189,4.1,16)
turn(gold,(cx,0,0),[(183,5),(187,6),(189,8),(192,10)],18)

# Forged arch and nodding leaves. Each blade grows from a stem or an offshoot.
attach()
vine=bezier((27,6,44),(89,6,68),(147,6,122),(129,6,195),22)
tube(fern,vine,[6.4-3*i/22 for i in range(23)],12)
spindle(gold,(29,6),43,49,10,20)
for idx,tip,wide,normal in [(2,(4,-52,72),14,(0,-1,2)),(4,(27,52,84),13,(0,1,1)),
        (6,(105,-38,100),18,(1,-1,1)),(8,(91,54,121),16,(0,1,1)),
        (11,(58,-12,148),16,(-1,-1,1)),(14,(146,0,171),13,(0,-1,1)),
        (17,(85,-1,177),9,(-1,-1,0))]:
    leaf(fern if idx%2==0 else lime,vine[idx],tip,normal,wide,7,4,thickness=1.7)
# A resting bud, branching from the lower sweep of the vine.
lateral=bezier(vine[8], (110,-4,102), (163,-22,76), (175,-28,119))
tube(fern,lateral,[3.2-1.3*i/14 for i in range(15)],9)
leaf(fern,lateral[7],(151,-31,72),(0,-1,-.2),10.8,6.4,2)
leaf(lime,lateral[12],(210,-18,97),(0,-1,.4),8.1,4.5,2)
bud=lateral[-1]
bud_axis=V((.26,.1,.97)).normalized()
turn(gold,bud,[(-4,3),(0,5.2),(2,5.5),(3,4.5)],14,bud_axis)
for i in range(6):
    a=i*tau/6
    radial=V((cos(a),sin(a),0))
    leaf(coral if i%2 else ruby,bud+radial*3,bud+bud_axis*24+radial*2,
         radial,6,6.8,1.,length=5,thickness=1.,rib=False)
c=vine[-1]
direction=V((-.91,-.1,.40)).normalized()
u,v,w=frame(direction,Y)
turn(gold,c,[(-6,6),(0,9),(5,7),(8,10),(12,11)],20,axis=w)
for j in range(10):
    a=tau*j/10
    p=cos(a)*u+sin(a)*v
    end=c+w*(23+(j%2)*5)+p*(31-(j%2)*8)
    leaf(ruby if j%2==0 else coral,c+w*3+p*5,end,w-p*.55,11,-7,3,
         length=7,thickness=1.6)
bead(amber,c+w*21,10.6,n=16)
for j in range(7):
    p=cos(tau*j/7)*u+sin(tau*j/7)*v
    a,b=c+w*9+p*7,c+w*25+p*13
    rod(gold,a,b,.83,6)
    bead(gold,b,1.7,8,5)
lamp('Nectar',c+w*32,'ff9649',.026)

# A pear-shaped breast shell with overlapping gorget plates and forked tail.
bird=joint('Bird cradle',(cx,0,193),slide)
attach(bird)
centre=V((-22,0,218))
spine=V((.76,0,.65)).normalized()
turn(deep,centre,[(-57,7),(-46,15),(-21,24),(0,28),(12,27),(22,22),(38,17)],
     30,spine,scale=(1,1.08),along=Y)
head=V((9,0,247))
bead(sea,head,(25,23,23),28,14)
# The metal gorget wraps underneath the head and follows the chest taper.
ventral=Y.cross(spine)
for j in range(5):
    for i in range(5):
        a=(i-2)*.41+(-.09 if j%2 else .09)
        d=ventral*cos(a)+Y*sin(a)
        h=26-8*j
        start=centre+spine*h+d*(20,23,25,26,25)[j]
        end=centre+spine*(h-16)+d*(25,27,27,26,23)[j]
        leaf([ruby,coral,ruby,coral,ruby][j],start,end,d,7.6,5.6,rib=False,length=6,thickness=2)
for s in (-1,1):
    for j in range(5):
        # Paired rows of small enamel coverts terminate in a chased line.
        a=(.20-.23*j)
        d=ventral*sin(a)+s*Y*cos(a)
        start=centre+spine*16+d*20
        end=centre-spine*(25+3*j)+d*(22-j*.8)
        leaf([lapis,sea,fern,lapis,deep][j],start,end,d,5,9,rib=True,length=6,thickness=1.8)
    # Eye bezels and an inset highlight stay readable on the far side.
    eye=head+V((8,s*19,3))
    rod(gold,eye-Y*s*3,eye+Y*s*3,7.7,20,bevel=.8)
    bead(jet,eye+s*Y*3,(5.9,5.9,3.5),16,8,Y)
    bead(gold,eye+s*Y*6+V((1.4,0,1.8)),1.2,8,4)
    leaf(gold,head+V((-16,15*s,0)),head+V((9,18*s,11)),(0,s,.7),2.3,5.2,
         rib=False,length=6,thickness=.8)
    # Split streamer tips fan out behind the body.
    for j in range(3):
        a=centre-spine*(41-5*j)+Y*s*(3+5*j)
        b=V((-189+j*24,s*(15+j*17),120+j*14))
        leaf([lapis,sea,fern][j],a,b,(-.5,s*.9,1),12,5,s*5,length=8,thickness=2.0)
beak=V((.899,-.016,-.437)).normalized()
turn(gold,head,[(18,7.3),(25,6.1),(30,4.7)],20,axis=beak)
rod(steel,head+beak*29,head+beak*87,4.8,16,.77)
rod(gold,head+beak*85,head+beak*91,.97,10,.24)

# Fans of hand-shaped primary feathers, each with a flush gold midrib.
# The socket axis is local X, permitting the springs to fold across the back.
wings=[]
for s in (-1,1):
    hinge=V((-27,s*20,231))
    attach(bird)
    rod(gold,hinge-Y*s*11,hinge+Y*s*4,10,18,bevel=1.)
    wings.append(joint('Far wing' if s==1 else 'Near wing',hinge,bird))
    attach(wings[-1])
    rod(copper,hinge-X*10,hinge+X*10,8,16,bevel=1.)
    loop(gold,hinge-X*7,8,.95,X,n=18)
    loop(gold,hinge+X*7,8,.95,X,n=18)
    rod(gold,hinge+X*9,hinge+X*12,5.7,12,bevel=.6)
    block(steel,hinge+X*12,(.9,7,1.4))
    edge=bezier(hinge,hinge+V((11,39*s,7)),hinge+V((-9,87*s,19)),hinge+V((-53,126*s,23)),13)
    tube(gold,edge,[4.6-3.9*i/13 for i in range(14)],8)
    for j in range(10):
        a=j/9
        root=edge[round((1-a)*6)]
        tip=hinge+V((-55-68*a-15*sin(pi*a),s*(130-103*a),23-14*a))
        face=V((.32,s*.04,1))
        leaf([deep,lapis,sea,lapis,deep,lapis,sea,lapis,sea,fern][j],root,tip,
             face,12.7-2.6*a,6-a*3,-s*(5+5*a),length=8,thickness=1.5)
    for j in range(6):
        root=hinge+V((0,s*j*7,1+j*1.8))
        tip=hinge+V((-48+j*4,s*(11+j*12),9+j*2.2))
        leaf(fern if j%2 else sea,root,tip,(0,.3*s,1),10,5,s*2,rib=False,length=6,thickness=1.9)

for f in range(FRAMES+1):
    t=tau*f/FRAMES
    key(rotor,f,(0,2*t,0))
    key(slide,f,move=(0,0,8*cos(2*t)))
    key(bird,f,(0,radians(3.1-3.1*cos(2*t)),radians(1.6*sin(2*t))))
    for s,wing in zip((-1,1),wings):
        flap=23+26*cos(12*t+.55)+2*cos(24*t+1.1)
        key(wing,f,(s*radians(flap),radians(5*sin(12*t)),s*radians(2*sin(12*t))))
camera((415,-825,425),(6,0,171),54)
export()
