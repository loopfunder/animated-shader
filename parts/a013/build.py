"""Bell Sound • a mechanical seascape, in millimetres.
Rebuild with Blender 5.3: blender -b -t 2 -P build.py -- --out part.gltf
All polygon sweeps, pivot paths, lamp and surface maps originate here.
"""
UNIT=.001
TILE=63
MAPSIZE=128
FRAMES=240
LOOP='Spring tide | launch, wave cams and revolving optic'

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

case=material('Mahogany burl','97462a',.06,.36,'walnut',coat=.64)
ebony=material('Ebony foot','332123',.06,.41,'walnut',coat=.55)
oak=material('Holly veneer','e89955',.08,.37,'walnut',coat=.44)
brass=material('Gilt brass','eabe70',.72,.28,'brushed',coat=.13,glow=('b58244',.085))
bronze=material('Patinated copper','a46642',.65,.34,'hammered')
steel=material('Gunmetal','34414e',.52,.34,'brushed',glow=('284358',.12))
cream=material('Chalk enamel','faebc9',.06,.28,'enamel',coat=.5)
red=material('Vermilion','cd3723',.16,.29,'enamel',coat=.69,glow=('ae210d',.07))
navy=material('Midnight blue','142c51',.16,.3,'enamel',coat=.45,glow=('1d4760',.14))
deep=material('Open sea','124474',.19,.31,'enamel',coat=.6,glow=('1a547a',.23))
turquoise=material('Soundings','167980',.19,.26,'enamel',coat=.71,glow=('186c74',.18))
wave=material('Gulf stream','2aa39c',.23,.24,'enamel',coat=.74,glow=('2d918a',.12))
foam=material('Spindrift','b8ffed',.05,.24,'glass',coat=.63,iridescent=.24,glow=('99cce0',.21))
sail=material('Flax canvas','ffe9ba',.03,.59,'canvas',nap=.67,glow=('e9c893',.11))
sun=material('Beacon','ffb315',.02,.12,'glass',glass=.18,glow=('ff962e',5.5))
amber=material('Cabin lamps','ff9614',.1,.23,'glass',glow=('ff7515',1.4))

# Cabinet on four bun feet. The concentric steps leave an intentional
# reveal between the drum, the lock ring and the sea.
for x in [-123,123]:
    for y in [-57,57]:
        turn(ebony,(x,y,0),[(0,13),(3,14),(7,18),(12,19),(15,17),(17,14)],18)
        rod(brass,(x,y,2),(x,y,5),15,16)
oval=(1,.553)
def drum(mat,profile):
    turn(mat,ORIGIN,profile,64,scale=oval)
drum(ebony,[(14,212),(16,222),(21,224),(23,223),(25,217)])
drum(brass,[(23,221),(24,223),(26,223),(27,216)])
drum(case,[(26,210),(29,216),(55,216),(58,211)])
drum(brass,[(54,215),(56,221),(59,221),(60,218)])
drum(ebony,[(58,216),(60,224),(63,225),(65,224),(67,218)])
drum(brass,[(66,214),(67,220),(70,220),(71,212)])
drum(navy,[(69,211),(71,214),(73,208),(74,199)])
for z in [32,51]:
    loop(oak,(0,0,z),216,.95,n=64,seg=5,scale=oval)
for i in range(42):
    a=tau*(i+.5)/42
    if abs(cos(a))<.11 or abs(sin(a))<.13:
        continue
    u=V((.553*cos(a),sin(a),0)).normalized()
    p=V((216*cos(a),216*.553*sin(a),41.5))
    turn(brass,p,[(-1.4,4.8),(1.,4.8)],4,u,smooth=False,along=Z)
# A compass rose on the front and back. Inlaid points alternate silver and gold.
for sign in [-1,1]:
    c=V((0,sign*119,42))
    turn(brass,c,[(-4,18),(0,21),(3,20),(4,18)],32,Y*sign)
    rod(navy,c+Y*sign*3,c+Y*sign*5,16.5,28)
    loop(brass,c+Y*sign*5,14,1,Y,28,5)
    for k in range(8):
        a=tau*k/8
        r=X*cos(a)+Z*sin(a)
        t=Z*cos(a)-X*sin(a)
        m=brass if k%2==0 else cream
        loft(m,[[c+Y*sign*y+v for v in (t*2,r*(13 if k%2==0 else 9),-t*2)] for y in (4,6)],smooth=False)
    rod(red,c+Y*sign*5,c+Y*sign*7,3.,12)
# Wind-up key on a hexagonal spindle. A full turn takes the length of the score.
center=V((210,0,42))
turn(bronze,center,[(-4,17),(3,17),(8,15),(11,11)],24,X)
turn(brass,center,[(10,12),(13,12),(16,10),(18,7)],24,X)
keyshaft=joint('Winding arbor',center)
attach(keyshaft)
rod(steel,center+X*14,center+X*34,5.,8)
rod(brass,center+X*28,center+X*53,6.2,12,bevel=1.1)
for s in [-1,1]:
    loop(brass,center+X*45+Z*s*14,14,3.6,Y,n=28,seg=7,scale=(1.28,1.))
attach()

# Independent slats on hidden cams. A small second harmonic breaks up
# the sinusoid and the painted lips stop just short of the troughs.
cams=[]
for i,(y,x0,x1,z,ink) in enumerate([
    (-94,-108,108,79,deep),(-70,-161,161,84,turquoise),(-49,-184,184,89,wave),
    (19,-77,193,98,deep),(58,-177,178,91,turquoise),(84,-134,135,83,wave)]):
    pivot=joint('Crest %02d'%(i+1),(0,y,70))
    cams.append(pivot)
    attach(pivot)
    count=round((x1-x0)/4.8)
    sections=[]
    lip=[]
    for j in range(count+1):
        q=j/count
        x=x0+(x1-x0)*q
        a=x*.086+i*2.5
        rise=sin(pi*q)**.47
        h=74+rise*(z-72+5.8*sin(a)+1.83*sin(2*a+.6)+1.1*cos(a*.36))
        sections.append([V((x,yy,zz)) for yy,zz in (
            (y-4.,64.),(y+4.,64.),(y+4.,h-1.6),(y+2.,h),(y-2.,h),(y-4.,h-1.6))])
        lip.append(V((x,y-2.,h)))
    loft(ink,sections)
    for j in range(0,count-6,15):
        pts=lip[j+1:min(j+11,count)]
        tube(foam,pts,[.67+1.5*sin(pi*p/(len(pts)-1)) for p in range(len(pts))],6)
        pts=[v-Y*2.5-Z*4.4 for v in pts[3:8]]
        tube(cream,pts,.8,5)
attach()
# Short carved wake strokes between the hull and each moving bank.
for x,y,w in [(-51,-27,17),(-58,3,19),(-53,14,9),(-62,-10,14),
              (89,37,32),(107,46,18),(137,-19,23),(132,-33,11),(141,-5,22),
              (58,72,17),(-86,77,11),(-74,-83,9),(-42,-82,17)]:
    tube(turquoise,bezier((x-w,y,74),(x-4,y-4,74),(x+7,y+2,74),(x+w,y+2,74),9),
         [.35,1.1,1.25,1.37,1.49,1.39,1.26,1.0,.68,.26],6)

# Revolving lantern on a tapered striped tower. The roof and balustrade
# stay put while the two polished reflectors turn inside the gallery.
rock=V((-126,4,0))
turn(steel,rock,[(71,44),(80,46),(86,42),(89,39)],14,phase=.13,smooth=False)
turn(bronze,rock,[(86,39),(89,41),(93,41),(95,38)],28)
turn(cream,rock,[(93,35),(99,36),(105,35),(211,21),(219,23),(224,26)],36)
for i in range(3):
    z=107+39*i
    r=35-(z-105)*14/106
    turn(red,rock,[(z,r-.04),(z+.73,r+.64),(z+18.4,r-1.6),(z+19,r-2.65)],36)
# A tiny copper-trimmed door and steps on the sheltered side.
door=rock-Y*34+Z*109
block(brass,door,(17,6,29),1.4)
block(navy,door-Y*2.4,(13,4,26),.93)
rod(brass,door-Y*4+Z*5,door-Y*5.1+Z*5,4.,12)
rod(amber,door-Y*5+Z*5,door-Y*5.7+Z*5,3.,12)
bead(brass,door-Y*5-X*4-Z*2,1.14,9,5)
block(steel,door-Y*3-Z*14,(21,9,4),.77)
turn(brass,rock,[(214,21),(216,25),(220,25),(221,22)],32)
turn(navy,rock,[(221,24),(225,31),(227,36),(233,36),(235,32)],40)
turn(brass,rock,[(231,36),(232,37),(234,37),(235,35)],40)
for z,r in [(135,30.6),(173,25.9),(208,21.6)]:
    for s in (-1,1):
        p=rock+Z*z+Y*s*r
        rod(brass,p-Y*s*3,p+Y*s*2,6.8,16,bevel=.7)
        rod(steel,p+Y*s*1.8,p+Y*s*2.72,5.3,14)
        rod(amber,p+Y*s*2.4,p+Y*s*2.97,3.9,14)
        block(steel,p+Y*s*3,(1.1,.95,9))
for j in range(14):
    a=tau*j/14
    u=V((cos(a),sin(a),0))
    rod(brass,rock+u*34+Z*233,rock+u*34+Z*251,.9,6)
    if j%2==0:
        rod(steel,rock+u*20+Z*233,rock+u*20+Z*270,1.35,8)
        rod(brass,rock+u*20+Z*234,rock+u*20+Z*242,2.05,8)
for z,r in [(242,1.),(251,1.35)]:
    loop(brass,rock+Z*z,34,r,n=44,seg=6)
turn(steel,rock,[(233,21),(239,22),(241,18),(242,5)],32)
turn(steel,rock,[(267,21),(270,24),(271,27)],32)
turn(red,rock,[(270,26),(272,28),(275,23),(284,16),(288,8),(290,2)],36)
loop(brass,rock+Z*272,27,1.35,n=40,seg=6)
turn(brass,rock,[(285,7),(291,7),(294,5),(303,3)],16)
bead(brass,rock+Z*303,4.6,14,7)
lantern=joint('Rotary lantern',rock+Z*254)
attach(lantern)
rod(brass,rock+Z*238,rock+Z*269,4.,12)
turn(sun,rock,[(243,6),(246,9),(252,11),(260,10),(265,6)],28)
for s in (-1,1):
    p=rock+Z*254+Y*s*12
    turn(brass,p,[(-6,7),(-2,10),(1,10),(3,8)],20,s*Y)
    bead(sun,p+Y*s*3,(7,7,2.05),16,6,Y)
for s in (-1,1):
    block(bronze,rock+Z*254+X*s*10,(5,20,23),1.8)
for z in (244,264):
    rod(brass,rock+Z*z-Z,rock+Z*z+Z,13.,24)
lamp('Oil light',rock+Z*254-Y*19,'ffac43',.093)
# Two gulls hang on a filigree mobile, with grain-sized enamel beaks.
mobile=joint('Round flight',rock+Z*303)
attach(mobile)
rod(brass,rock+Z*302,rock+Z*320,1.28,8)
for s in (-1,1):
    p=rock+X*(68*s)+Z*(332+9*s)
    tube(brass,bezier(rock+Z*317,rock+X*25*s+Z*317,p-X*18*s,p,14),.84,6)
    bead(cream,p,(4.1,11,3.7),12,6)
    bead(cream,p+Y*(9*s)+Z*2.,(3.5,4.,3.),10,6)
    rod(brass,p+Y*(11*s)+Z*1.7,p+Y*(18*s)+Z*1.2,2.,8,.35)
    for side in (-1,1):
        bead(steel,p+Y*(10*s)+Z*2.9+X*side*3.18,.86,7,4)
        wing=[]
        for x,y,z,b,h in [(1,2,0,6,1.9),(8,3,6,5,1.7),(15,3,8,4.2,1.4),(22,-2,4,2.5,1.1),(28,-8,2,.55,.45)]:
            c=p+V((side*x,y*s,z))
            wing.append([c+Y*(cos(a)*b)+Z*(sin(a)*h) for a in [i*tau/7 for i in range(7)]])
        loft(cream,wing[:-1])
        loft(navy,[[v-X*.62*side for v in wing[-2]],wing[-1]])
attach()

# A rocking gaff cutter. The mounting rod disappears into a well in
# the sea. Stations run aft to forward, with a flared bow and a raked transom.
origin=V((60,-15,98))
boat=joint('Cutter',origin)
attach(boat)
rod(brass,origin-Z*39,origin,4.4,12)
def pt(x,y,z):
    return origin+V((x,y,z))
stations=[(-94,13,14,11),(-84,17,11,0),(-71,20,8,-6),(-50,22,6,-13),
          (-18,24,5,-16),(13,23,6,-16),(40,20,8,-13),(66,13,11,-6),
          (82,6,16,1),(93,2,22,11)]
hull=[]
for x,b,deck,keel in stations:
    mid=deck*.62+keel*.38
    hull.append([pt(x,y,z) for y,z in [(b,deck),(b*.97,mid),(b*.68,.5*(mid+keel)),
         (b*.31,keel+1),(0,keel),(-b*.31,keel+1),(-b*.68,.5*(mid+keel)),
         (-b*.97,mid),(-b,deck)]])
loft(red,hull)
loft(navy,[[pt(x,y,z) for y,z in [(b+.6,d+6),(b+.6,d-1),(b*.93,d-6),(-b*.93,d-6),(-b-.6,d-1),(-b-.6,d+6)]]
           for x,b,d,k in stations])
loft(oak,[[pt(x,y,z) for y,z in [(b,d+7.5),(b,d+4),(-b,d+4),(-b,d+7.5)]]
          for x,b,d,k in stations])
for side in (-1,1):
    tube(cream,[pt(x,(w+.3)*side,z-4) for x,w,z,k in stations],1.52,7)
    tube(brass,[pt(x,(w+1)*side,z+6.1) for x,w,z,k in stations],1.45,7)
    tube(brass,[pt(x,(w+.5)*side,z+13) for x,w,z,k in stations],.76,6)
    for i,(x,w,z,k) in enumerate(stations):
        rod(brass,pt(x,(w+.5)*side,z+5),pt(x,(w+.5)*side,z+13),.83,6)
        if 2<=i<=6:
            p=pt(x,(w+.3)*side,z+1.)
            rod(brass,p-Y*side*1.2,p+Y*side*1.7,3.23,12)
            rod(amber,p+Y*side*1.4,p+Y*side*2.,2.17,10)
block(case,pt(-30,0,21),(49,26,22),2.)
block(cream,pt(-30,0,33),(54,30,5),1.4)
block(brass,pt(-30,0,34),(56,32,1.5),.46)
for side in (-1,1):
    for x in [-46,-35,-24,-13]:
        block(amber,pt(x,side*13,25),(8,1.2,8),.4)
block(case,pt(43,0,17),(21,16,8),1.2)
for x in range(36,53,4):
    block(oak,pt(x,0,21),(3,16,1.2))
# Standing rigging and spars.
mast=pt(8,0,185)
rod(oak,pt(8,0,5),mast,3.9,16,2.3)
bead(brass,mast,4.,14,6)
for z in (18,47,139,161,176):
    rod(brass,pt(8,0,z-2),pt(8,0,z+2),4.3,14)
rod(oak,pt(68,0,23),pt(123,0,35),3.,12,1.9)
rod(oak,pt(8,0,47),pt(-97,0,55),2.63,12,1.9)
rod(oak,pt(8,0,138),pt(-63,0,169),2.29,12,1.68)
for a,b in [(pt(8,0,160),pt(121,0,34)),(pt(8,0,175),pt(-62,0,168)),
            (pt(-96,0,55),pt(-83,0,17)),(pt(122,0,35),pt(79,0,11))]:
    rod(bronze,a,b,.75,6)
for side in (-1,1):
    for delta in [-20,11]:
        rod(bronze,pt(8,0,141),pt(8+delta,22*side,10),.72,6)
# A curved canvas cross-section gives real fullness to the sail.
# Separate luff, leech and seam cords follow the same billow.
def panel(p0,p1,p2,p3,belly,height,edge):
    def surface(u,v):
        a=V(p0).lerp(V(p1),u)
        b=V(p3).lerp(V(p2),u)
        p=a.lerp(b,v)
        p.y+=belly*sin(pi*u)*(.24+.76*sin(pi*v))
        p.z+=2.4*sin(pi*u)*sin(pi*v)
        return p
    def row(v):
        left=[surface(j/14,v) for j in range(15)]
        return [p-Y*.55 for p in left]+[p+Y*.55 for p in left[::-1]]
    loft(sail,[row(i/height) for i in range(height+1)])
    if belly<0:
        # A stitched wind rose follows the curvature on both faces.
        def star(a,r):
            return surface(.51+cos(a)*r/73,.618+sin(a)*r/102)
        for j in range(8):
            a=tau*j/8+.25
            h=15.2 if j%2==0 else 10.4
            pts=[star(a,0),star(a+.92,4),star(a,h),star(a-.92,4)]
            loft(red,[[pt+Y*y for pt in pts] for y in (-1.23,1.23)],smooth=False)
        c=star(0,0)
        rod(navy,c-Y*1.53,c+Y*1.53,4.82,20)
        rod(brass,c-Y*1.76,c+Y*1.76,2.74,16)
    for u in (0.,1.):
        tube(edge,[surface(u,j/height) for j in range(height+1)],.9,6)
    for v in (0.,1.):
        tube(edge,[surface(j/14,v) for j in range(15)],1.24,6)
    for i in range(1,4):
        v=i/4
        tube(cream,[surface(j/14,v) for j in range(15)],.78,5)
panel(pt(-88,0,55),pt(5,0,49),pt(5,0,139),pt(-59,0,165),-16,14,red)
panel(pt(15,0,43),pt(113,0,41),pt(15,0,151),pt(11,0,151),15,14,brass)
# Tapered pennant with a rolled leading edge.
sections=[]
for j in range(13):
    t=j/12
    x=8-41*t
    c=pt(x,-4*sin(t*9),180+2*sin(t*4))
    r=6.6-3.3*t
    sections.append([c+Y*y+Z*z for y,z in [(-.7,-r),(.7,-r),(.7,r),(-.7,r)]])
loft(red,sections)
for f in range(FRAMES+1):
    a=tau*f/FRAMES
    key(boat,f,(.046*sin(2*a-.42),.135*sin(2*a+.91)+.022*sin(4*a),.021*cos(2*a)),
        (2.3*sin(2*a-.3),0,5.7*cos(2*a)+1.4*sin(4*a)))
    for i,ob in enumerate(cams):
        p=2*a-i*1.36
        key(ob,f,move=(6.1*sin(p),0,2.6*cos(p)))
    key(lantern,f,(0,0,3*a+.17))
    key(mobile,f,(0,0,-a+.4))
    key(keyshaft,f,(a+.4,0,0))
camera((520,-1030,543),(12,0,142),57)
export()
