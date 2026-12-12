"""Additional Blender detailing for a010, using the supplied glTF as the source model.

Keep part.gltf beside this script or pass the original glTF via --source.
The stock meshes, image maps and animation samples are retained in the file.
The original scene graph prefix is restored before fitting each new edition,
so rebuilding from a finished model never stacks duplicate geometry.

Run in an empty Blender instance, for example
blender -b --factory-startup -P build.py -- --out edition.gltf
"""
import copy
from argparse import ArgumentParser

UNIT,TILE=.001,107
STOCK_BYTES=633680
STOCK_COUNTS={'nodes': 55, 'meshes': 49, 'materials': 9, 'bufferViews': 209, 'accessors': 185}
STOCK_ROOTS=[0, 1, 2, 12, 13, 19, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54]
STOCK_ANIMATION=[{'channels': [{'sampler': 0, 'target': {'node': 12, 'path': 'rotation'}}], 'name': 'earth_pivotAction', 'samplers': [{'input': 179, 'interpolation': 'LINEAR', 'output': 180}]}, {'channels': [{'sampler': 0, 'target': {'node': 9, 'path': 'rotation'}}], 'name': 'earth_moon_pivotAction', 'samplers': [{'input': 179, 'interpolation': 'LINEAR', 'output': 181}]}, {'channels': [{'sampler': 0, 'target': {'node': 19, 'path': 'rotation'}}], 'name': 'mars_pivotAction', 'samplers': [{'input': 179, 'interpolation': 'LINEAR', 'output': 182}]}, {'channels': [{'sampler': 0, 'target': {'node': 25, 'path': 'rotation'}}], 'name': 'mercury_pivotAction', 'samplers': [{'input': 179, 'interpolation': 'LINEAR', 'output': 183}]}, {'channels': [{'sampler': 0, 'target': {'node': 41, 'path': 'rotation'}}], 'name': 'venus_pivotAction', 'samplers': [{'input': 179, 'interpolation': 'LINEAR', 'output': 184}]}]
STOCK_REFS={3: {'mesh': 3, 'name': 'earth_cup'}, 4: {'mesh': 4, 'name': 'earth_globe'}, 6: {'mesh': 6, 'name': 'earth_moon'}, 7: {'mesh': 7, 'name': 'earth_moon_post'}, 8: {'mesh': 8, 'name': 'earth_moon_rod'}, 9: {'children': [6, 7, 8], 'name': 'earth_moon_pivot'}, 10: {'mesh': 9, 'name': 'earth_post'}, 11: {'mesh': 10, 'name': 'earth_rod'}, 12: {'children': [3, 4, 5, 9, 10, 11], 'name': 'earth_pivot', 'rotation': [0, -0.909297525882721, 0, 0.4161469042301178]}, 19: {'children': [14, 15, 16, 17, 18], 'name': 'mars_pivot', 'rotation': [0, -0.47203055024147034, 0, 0.8815823197364807]}, 25: {'children': [20, 21, 22, 23, 24], 'name': 'mercury_pivot', 'rotation': [0, 0.14943814277648926, 0, 0.9887710809707642]}, 41: {'children': [36, 37, 38, 39, 40], 'name': 'venus_pivot', 'rotation': [0, 0.8674232363700867, 0, 0.49757108092308044]}}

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


# New fittings share the eight textured stocks already baked into the orrery.
variants={
    'midnight enamel': ('earth_enamel','516293'),
    'blued steel': ('mercury_pewter','485072'),
    'jade relief': ('venus_ivory','7ab58a'),
    'carmine': ('mars_terracotta','eb9986'),
}


def details(doc):
    brass=material('polished_brass','dcad63',.75,.26)
    antique=material('engraved_brass','aa7536',.68,.35)
    blue=material('midnight enamel','162447',.11,.27)
    steel=material('blued steel','33415a',.73,.32)
    white=material('moon_bone','fbe8c8',0,.48)
    red=material('carmine','b54439',.15,.3)
    def radial(a):
        return X*cos(a)+Y*sin(a)

    # An enamel glaze over the planets and an amber cast to the lamp glass.
    def finish(stock,kind,**kwargs):
        key='KHR_materials_'+kind
        if key not in doc['extensionsUsed']:
            doc['extensionsUsed'].append(key)
        doc['materials'][stock].setdefault('extensions',{})[key]=kwargs
    for i in (1,4,7):
        finish(i,'clearcoat',clearcoatFactor=.59,clearcoatRoughnessFactor=.16)
    finish(8,'clearcoat',clearcoatFactor=.39,clearcoatRoughnessFactor=.31)
    finish(6,'transmission',transmissionFactor=.22)
    finish(6,'volume',thicknessFactor=.07,attenuationDistance=.18,attenuationColor=[1,.55,.25])
    finish(6,'ior',ior=1.46)

    doc['materials'][1]['normalTexture']['scale']=.35
    doc['materials'][3]['emissiveFactor']=[.12,.094,.056]
    doc['materials'][0]['normalTexture']['scale']=.6
    doc['materials'][1]['extensions']['KHR_materials_clearcoat']['clearcoatRoughnessFactor']=.27

    # Frame all arms at a three-quarter viewing angle.
    eye=V((.97,.88,1.36))
    q=(V((0,.26,0))-eye).to_track_quat('-Z','Y')
    doc['cameras']=[dict(type='perspective',name='Inclinometer',
        perspective=dict(yfov=.54,znear=.02,zfar=20))]
    doc['scenes'][0]['nodes'].append(len(doc['nodes']))
    doc['nodes'].append(dict(name='Observatory view',camera=0,translation=list(eye),
        rotation=[q.x,q.y,q.z,q.w]))

    # The table is presented with the planets spread across the dial.
    # Offset entire bearings so the original rotation samples remain intact.
    doc['extensions']['KHR_lights_punctual']['lights'][0]['intensity']=9.7
    roots=doc['scenes'][0]['nodes']
    for idx,phase in ((19,1.223),(12,5.315),(25,3.032),(41,3.45)):
        roots[roots.index(idx)]=len(doc['nodes'])
        doc['nodes'].append(dict(name=doc['nodes'][idx]['name']+' phase',children=[idx],
            rotation=[0,sin(phase/2),0,cos(phase/2)]))

    # Recenter the Moon's original samples on the Earth bearing, above
    # the other planetary paths. Move Earth's post out 4 mm for clearance.
    earth=radial(4.)
    for idx in (3,4,10):
        doc['nodes'][idx]['translation']=[.004*earth.x,0.,-.004*earth.y]
    moon=doc['nodes'][9]
    moon['translation']=[.174*earth.x,.074,-.174*earth.y]
    for idx in moon['children']:
        doc['nodes'][idx]['translation']=[-.170*earth.x,0.,.170*earth.y]
    # A single shared take plays all five paths in single-animation viewers.
    clip=dict(name='Clockwork ephemeris',channels=[],samplers=[])
    for act in doc['animations']:
        for channel in act['channels']:
            channel['sampler']+=len(clip['samplers'])
            clip['channels'].append(channel)
        clip['samplers'].extend(act['samplers'])
    doc['animations']=[clip]

    # The plinth takes stepped brass ribbons, a midnight frieze and
    # eight small diamond escutcheons pinned to the walnut.
    for z,r,deep,mat in [(6,287,6,brass),(22,286,13,blue),(33,287,4,brass),
                         (47,276,4,antique),(59,257,5,brass)]:
        turn(mat,ORIGIN,[(z-deep/2,r-3),(z-deep/2+1,r+1),
                          (z+deep/2-1,r+1),(z+deep/2,r-3)],8,phase=pi/8,smooth=False)
    for j in range(8):
        p=radial(j*tau/8)
        turn(brass,p*266+Z*22,[(-3,10),(2,10),(4,8)],4,p,scale=(1,2),along=Z,smooth=False)
        turn(red if j%2 else blue,p*270+Z*22,[(-2,7),(2,6)],4,p,
             scale=(1,2),along=Z,smooth=False)
        for k in (-1,1):
            c=p*263+Z.cross(p)*84*k+Z*22
            rod(brass,c,c+p*5,4.,8)

    # A pair of traditional inset carrying bails, with turned rosewood
    # grips and pin-mounted escutcheons on the walnut apron.
    wood=material('oiled_walnut','64341d',0,.39)
    for i in (-1,1):
        c=X*366*i+Z*35
        turn(wood,c,[(-74,11),(-71,15),(-60,15),(-52,13),(-22,16),(22,16),
                      (52,13),(60,15),(71,15),(74,11)],20,Y)
        for j in (-1,1):
            end=c+Y*78*j
            rod(brass,end-Y*j*12,end+Y*j*9,16,16,bevel=2)
            rod(blue,end-Y*j*23,end-Y*j*17,15,16)
            t=X*264*i+Y*83*j+Z*20
            turn(antique,t,[(-6,21),(3,21),(7,16),(14,12)],16,X*i,scale=(1.3,.85),along=Y)
            tube(brass,bezier(t,t+X*58*i+Y*39*j,end+Y*44*j,end,9),9.6,9)
            for k in (-1,1):
                h=t+Y*19*k
                rod(white,h+X*2*i,h+X*8*i,3.4,7)
    # An engraved starburst under the lamp makes the sun readable against
    # the gallery sky at miniature scale.
    for i in range(16):
        a=tau*(i+.5)/16
        p=radial(a)
        c=Z*470
        rod(brass,c+p*36,c+p*(60 if i%2 else 52),3.35,7,end=.37)
        k=V((cos(a),sin(a),.69 if i%2 else -.69)).normalized()
        rod(brass,c+k*37,c+k*51,2.85,7,end=.37)

    # The twelve signs are drawn individually in warm ivory, each between a
    # pair of existing studs. Local coordinates run from -1 to 1 on the disc.
    def arc(x,y,r,n=12,start=0,span=tau):
        return [(x+r*cos(start+span*j/n),y+r*sin(start+span*j/n)) for j in range(n+1)]
    signs=[
        [[(0,-1),(0,.4),(-.2,.78),(-.6,.84),(-.93,.55),(-.65,.06)],
         [(0,.4),(.2,.78),(.6,.84),(.93,.55),(.65,.06)]],
        [arc(0,-.33,.63),[(-.95,.94),(-.54,.45),(0,.3),(.54,.45),(.95,.94)]],
        [[(-.9,.9),(-.45,.79),(.45,.79),(.9,.9)],
         [(-.9,-.9),(-.45,-.79),(.45,-.79),(.9,-.9)],
         [(-.42,.8),(-.42,-.8)],[(.42,.8),(.42,-.8)]],
        [arc(-.49,.23,.34,9),arc(.49,-.23,.34,9),
         [(-.82,.29),(-.61,.69),(0,.83),(.77,.66)],
         [(.82,-.29),(.61,-.69),(0,-.83),(-.77,-.66)]],
        [arc(-.51,-.35,.37,9),
         [(-.18,-.17),(-.4,.53),(-.2,.84),(.31,.88),(.6,.5),(.38,-.56),(.62,-.8),(.88,-.55)]],
        [[(-1,.69),(-.8,.46),(-.8,-.6)],[(-.8,.47),(-.51,.76),(-.3,.55),(-.3,-.6)],
         [(-.3,.43),(.05,.76),(.21,.54),(.21,-.41),(.76,-.88)],
         [(.21,.25),(.72,.6),(.84,.19),(.72,-.3),(.08,-.93)]],
        [[(-.95,-.78),(.95,-.78)],
         [(-.95,-.32),(-.24,-.32)]+arc(0,.24,.55,11,-2.,-5.42)+[(.24,-.32),(.95,-.32)]],
        [[(-1,.65),(-.85,.39),(-.85,-.67)],[(-.85,.43),(-.56,.71),(-.34,.54),(-.34,-.67)],
         [(-.34,.43),(-.05,.71),(.2,.54),(.2,-.5),(.5,-.74),(.95,-.22)],
         [(.58,-.19),(.96,-.2),(.96,-.57)]],
        [[(-.87,-.87),(.82,.82)],[(0,.82),(.82,.82),(.82,0)],[(-.77,.11),(-.11,-.77)]],
        [[(-1,.78),(-.84,.6),(-.76,-.3),(-.48,.54),(-.2,.78),(.02,.61),(.02,-.19),(-.4,-.94)],
         arc(.44,-.28,.44,10)],
        [[(-.99,y),(-.5,y+.34),(-.21,y),(.21,y+.34),(.53,y),(.99,y+.34)]
         for y in (-.55,.16)],
        [[(-.8,.92),(-.41,.53),(-.24,0),(-.41,-.53),(-.8,-.92)],
         [(.8,.92),(.41,.53),(.24,0),(.41,-.53),(.8,-.92)],[(-.9,0),(.9,0)]],
    ]
    turn(blue,ORIGIN,[(77,183),(79,183),(79,243),(77,243)],96,closed=True)
    for j in range(120):
        a=tau*j/120
        block(brass if j%5 else white, radial(a)*236+Z*79.6,
              (6 if j%5 else 12,1.9 if j%5 else 3,2),rot=(0,0,a))
    for j,paths in enumerate(signs):
        a=tau*(j+.5)/12
        p=radial(a)
        q=Z.cross(p)
        c=p*209+Z*79
        rod(antique,c-Z,c+Z*1.5,19.,20)
        rod(blue,c+Z,c+Z*2.25,16.5,20)
        for path in paths:
            ring=V(path[0]).to_3d()-V(path[-1]).to_3d()
            closed=ring.length<.01
            tube(white,[c+q*(11*x)-p*(11*y)+Z*3 for x,y in (path[:-1] if closed else path)],
                 1.42,5,ref=Z,close=closed)

    # The concentric sleeves carry toothed brass wheels, each on the same
    # pivot as its planetary arm. The arm includes a lower tension brace,
    # a split counterweight and a collar over the vertical post.
    for name,a,z,r,floor,teeth in [('mars',0,180,225,447,30),('earth',4.,220,174,442,27),
                                  ('venus',4.2,260,125,444,24),('mercury',.9,300,85,451,21)]:
        attach(joint(name+'_pivot',ORIGIN))
        p=radial(a)
        q=Z.cross(p)
        end=p*r
        c=Z*(z-9)
        rr=teeth*1.66
        pts=[]
        for j in range(teeth):
            for offset,h in ((0,0),(.16,4.1),(.44,4.1),(.6,0)):
                pts.append(radial(tau*(j+offset)/teeth)*(rr+h))
        loft(brass,[[c+Z*dz+t for t in pts] for dz in (-5,2)],smooth=False)
        rod(steel,c+Z,c+Z*4,rr-4,32)
        rod(antique,c+Z*2,c+Z*5,26.,24)
        for j in range(6):
            t=radial(a+tau*(j+.5)/6)*(rr-9)
            rod(brass,c+t+Z*3,c+t+Z*5,3.,6,smooth=False)
        rod(antique,p*22+Z*z,p*36+Z*z,5.3,10,bevel=1.6)
        rod(brass,-p*20+Z*z,-p*49+Z*z,4.,9)
        rod(steel,-p*41+Z*z,-p*58+Z*z,10.,12,bevel=2)
        rod(brass,-p*47+Z*z,-p*51+Z*z,11.,12)
        turn(antique,end,[(z-10,5.),(z-7,8.),(z+8,8.),(z+14,5.),
                           (floor-24,4.3),(floor-14,7.8),(floor-7,7.8),(floor+2,5.)],12)
        for h in (z,z+19,floor-12):
            rod(blue,end+Z*(h-3),end+Z*(h+3),9. if h!=z+19 else 5.8,12)
        for s in (-1,1):
            start=Z*z+p*(rr+6)
            tube(brass,[start,start+p*11+q*5*s+Z*9,end+q*5*s+Z*(z+27),end+Z*(z+33)],2,7)
        if name=='earth':
            turn(brass,end,[(490,9),(497,6),(501,3),(514,3),(516,6),(520,6),(525,3)],12)
            rod(blue,end+Z*511,end+Z*514,5.,12)
            # Small continents in warm jade on the enamel globe.
            land=material('jade relief','699368',.12,.37)
            for lon,lat,w,h,turning in [(0,.36,.5,.43,-.31),(-.38,.72,.62,.32,.15),
                                        (-.69,-.26,.31,.67,.2),(.9,.45,.72,.38,-.25),
                                        (.81,-.16,.34,.5,.13),(1.78,-.63,.38,.26,.3),
                                        (2.32,.6,.49,.37,.13),(3.31,.6,.44,.52,-.22),
                                        (3.44,-.32,.24,.6,.22),(4.4,.68,.36,.27,.25)]:
                def point(i,ring):
                    t=tau*i/10
                    k=ring*(.9+.16*sin(9*t+lon)+.07*cos(7*t-lat))
                    la=lat+h*k*sin(t)
                    lo=lon+k*(w*cos(t)+turning*sin(t))
                    return end+Z*470+(radial(lo)*cos(la)+Z*sin(la))*(24.37 if ring<1 else 23.8)
                loft(land,[[point(i,r) for i in range(10)] for r in (.04,.5,.87,1.02)])
    attach()
    for z,r in ((90,51),(115,29),(133,24),(158,22),(316,23),(391,23),(416,24)):
        turn(antique,ORIGIN,[(z-6,r*.66),(z-3,r),(z+3,r),(z+6,r*.66)],24)
    for a in range(12):
        p=radial(tau*a/12)
        rod(brass,p*18+Z*315,p*16+Z*418,2.4,7)
    # Twelve subsidiary meridians and miniature markers inside the ecliptic.
    turn(blue,ORIGIN,[(75,43),(80,43),(80,181),(75,181)],80,closed=True)
    for j,r in enumerate((69,98,133,165)):
        turn(brass,ORIGIN,[(79,r-1.25),(81,r-1.25),(81,r+1.25),(79,r+1.25)],64,closed=True)
        c=radial(1.9+j*2.37)*(r)+Z*81
        bead([white,antique,steel,red][j],c,(7,7,4),10,6)
    for j in range(12):
        a=tau*j/12
        block(brass,radial(a)*120+Z*80,(107,1.8,1.2),rot=(0,0,a))


def fit(document):
    """Restore the original scene graph and binary data, then add one set of fittings."""
    for key,n in STOCK_COUNTS.items():
        document[key]=document[key][:n]
    document['scenes'][0]['nodes']=STOCK_ROOTS.copy()
    for idx,node in STOCK_REFS.items():
        document['nodes'][idx]=copy.deepcopy(node)
    if STOCK_ANIMATION:
        document['animations']=copy.deepcopy(STOCK_ANIMATION)
    source=document['buffers'][0]
    prefix,data=source['uri'].split(',',1)
    body=base64.b64decode(data)[:STOCK_BYTES]
    assert len(body)==STOCK_BYTES, 'Unexpected source data'
    body+=b'\0'*(-len(body)%4)
    details(document)
    mesh_objects()

    with tempfile.TemporaryDirectory() as temp:
        model=Path(temp)/'trim.glb'
        bpy.ops.export_scene.gltf(filepath=str(model),export_format='GLB',export_yup=True,
            export_materials='EXPORT',export_texcoords=True,export_normals=True,
            export_animations=False,export_cameras=False,export_lights=False)
        raw=model.read_bytes()
    length=struct.unpack_from('<I',raw,12)[0]
    extra=json.loads(raw[20:20+length])
    # Retain the original textures and finish on every new material.
    stocks={m['name']:i for i,m in enumerate(document['materials'])}
    assigned=[]
    for m in extra['materials']:
        name=m['name']
        if name in stocks:
            assigned.append(stocks[name])
        else:
            original,tint=variants[name]
            stock=copy.deepcopy(document['materials'][stocks[original]])
            stock['name']=name
            stock['pbrMetallicRoughness']['baseColorFactor']=[*srgb(tint),1]
            assigned.append(len(document['materials']))
            document['materials'].append(stock)
    for v in extra['bufferViews']:
        v['byteOffset']=v.get('byteOffset',0)+len(body)
        document['bufferViews'].append(v)
    for a in extra['accessors']:
        a['bufferView']+=STOCK_COUNTS['bufferViews']
        document['accessors'].append(a)
    for mesh in extra['meshes']:
        for p in mesh['primitives']:
            p['indices']+=STOCK_COUNTS['accessors']
            p['attributes']={k:v+STOCK_COUNTS['accessors'] for k,v in p['attributes'].items()}
            p['material']=assigned[p['material']]
        document['meshes'].append(mesh)
    joints={node['name']:node for node in document['nodes']}
    for node in extra['nodes']:
        if 'mesh' not in node:
            continue
        node['mesh']+=STOCK_COUNTS['meshes']
        parent,_,label=node['name'].partition(' - ')
        index=len(document['nodes'])
        if label:
            joints[parent]['children'].append(index)
        else:
            document['scenes'][0]['nodes'].append(index)
        document['nodes'].append(node)
    body+=raw[28+length:]
    source['byteLength']=len(body)
    source['uri']=prefix+','+base64.b64encode(body).decode()


if __name__=='__main__':
    stock=Path(__file__).with_name('part.gltf')
    parser=ArgumentParser()
    parser.add_argument('--source',type=Path,default=stock)
    parser.add_argument('--out',type=Path,default=stock)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else [])
    doc=json.loads(args.source.read_text(encoding='utf-8'))
    fit(doc)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(doc,separators=(',',':')),encoding='utf-8')
