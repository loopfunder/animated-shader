"""Deterministic Blender 5.3 builder for a009: Gimballed Bronze Binnacle.

A ship's binnacle at real size (about 1.33 m tall): weathered limestone plinth with a recessed
reveal, octagonal oiled-walnut pedestal, aged-bronze binnacle bowl with corrector-sphere brackets,
cast-iron corrector spheres, felt dome gasket, smoked glass dome, side oil lamp and a gimballed
compass card that rocks and swings on a two-bone skeleton.

Every opaque surface is UV-unwrapped and Cycles-baked from a procedural material into albedo
(with ambient-occlusion crevice weathering and edge wear), packed roughness/metallic and
tangent-space normal maps.

Usage:
    blender -b --factory-startup --python build.py -- <out/part.gltf>
"""
import base64
import json
import math
import mimetypes
import pathlib
import sys
import tempfile
from urllib.parse import unquote

import bmesh
import bpy
import numpy as np
from mathutils import Vector

OUT_PATH = (
    pathlib.Path(sys.argv[sys.argv.index("--") + 1]).resolve()
    if "--" in sys.argv and len(sys.argv) > sys.argv.index("--") + 1
    else pathlib.Path(__file__).with_name("part.gltf")
)
FPS = 24
LOOP = 120  # frames per loop (5 s)


# ----------------------------------------------------------------------------- geometry helpers
def lathe(name, profile, segs, closed=False, phase=0.0):
    """Revolve a (radius, z) profile around Z. Points with r == 0 become pole vertices."""
    bm = bmesh.new()
    rings = []
    for r, z in profile:
        if r <= 1e-9:
            rings.append([bm.verts.new((0.0, 0.0, z))])
            continue
        ring = []
        for i in range(segs):
            a = phase + 2.0 * math.pi * i / segs
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
        rings.append(ring)
    pairs = list(zip(rings[:-1], rings[1:]))
    if closed:
        pairs.append((rings[-1], rings[0]))
    for ra, rb in pairs:
        if len(ra) == 1 and len(rb) == 1:
            continue
        for i in range(segs):
            j = (i + 1) % segs
            if len(ra) == 1:
                bm.faces.new((ra[0], rb[i], rb[j]))
            elif len(rb) == 1:
                bm.faces.new((ra[i], ra[j], rb[0]))
            else:
                bm.faces.new((ra[i], ra[j], rb[j], rb[i]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def box(name, size, loc):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return o


def cyl(name, radius, depth, loc, verts=48, rot=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return o


def sphere(name, radius, loc, segs=48, rings=24):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segs, ring_count=rings, radius=radius, location=loc)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return o


def torus(name, major, minor, loc, maj_seg=64, min_seg=12, rot=(0.0, 0.0, 0.0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, major_segments=maj_seg,
                                     minor_segments=min_seg, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return o


def select_only(objs, active=None):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or objs[0]


def bevel(obj, width, segments=3, angle_deg=30.0):
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width = width
    mod.segments = segments
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(angle_deg)
    mod.harden_normals = False
    select_only([obj])
    bpy.ops.object.modifier_apply(modifier=mod.name)


def finish(obj, smooth_angle=35.0):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    select_only([obj])
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(smooth_angle))


def weight_all(obj, group):
    vg = obj.vertex_groups.new(name=group)
    vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")


def join(objs, name):
    select_only(objs)
    bpy.ops.object.join()
    o = bpy.context.active_object
    o.name = name
    o.data.name = name
    return o


def smart_uv(obj, margin=0.004):
    select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(55.0), island_margin=margin, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=margin, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")


# ----------------------------------------------------------------------------- procedural bake shaders
class NB:
    """Tiny node-builder for procedural bake materials."""

    def __init__(self, mat):
        self.nt = mat.node_tree
        self.nt.nodes.clear()
        self.out = self.nt.nodes.new("ShaderNodeOutputMaterial")
        self.coord = self.nt.nodes.new("ShaderNodeTexCoord")

    def n(self, kind, **inputs):
        node = self.nt.nodes.new(kind)
        for k, v in inputs.items():
            if k.startswith("_"):
                setattr(node, k[1:], v)
            elif isinstance(v, bpy.types.NodeSocket):
                self.nt.links.new(v, node.inputs[k])
            else:
                node.inputs[k].default_value = v
        return node

    def noise(self, scale, detail=6.0, rough=0.55, vec=None, dist=0.0):
        return self.n("ShaderNodeTexNoise", Vector=vec or self.coord.outputs["Object"], Scale=scale,
                      Detail=detail, Roughness=rough, Distortion=dist)

    def _math(self, op, a, b=0.0, clamp=False):
        node = self.nt.nodes.new("ShaderNodeMath")
        node.operation = op
        node.use_clamp = clamp
        for idx, v in enumerate((a, b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.nt.links.new(v, node.inputs[idx])
            else:
                node.inputs[idx].default_value = v
        return node.outputs[0]

    def ramp(self, fac, stops):
        node = self.nt.nodes.new("ShaderNodeValToRGB")
        self.nt.links.new(fac, node.inputs["Fac"])
        els = node.color_ramp.elements
        for i, (pos, col) in enumerate(stops):
            el = els[i] if i < len(els) else els.new(pos)
            el.position = pos
            el.color = (*col, 1.0) if len(col) == 3 else col
        return node.outputs["Color"]

    def mix(self, fac, a, b):
        node = self.nt.nodes.new("ShaderNodeMix")
        node.data_type = "RGBA"
        node.blend_type = "MIX"
        ins = {i.identifier: i for i in node.inputs}
        for sock, v in ((ins["Factor_Float"], fac), (ins["A_Color"], a), (ins["B_Color"], b)):
            if isinstance(v, bpy.types.NodeSocket):
                self.nt.links.new(v, sock)
            else:
                sock.default_value = v if not isinstance(v, tuple) or len(v) == 4 else (*v, 1.0)
        return {o.identifier: o for o in node.outputs}["Result_Color"]

    def ao(self, distance):
        return self.n("ShaderNodeAmbientOcclusion", _samples=16, Distance=distance).outputs["AO"]

    def edge(self, radius, gain):
        bev = self.n("ShaderNodeBevel", _samples=8, Radius=radius)
        geo = self.nt.nodes.new("ShaderNodeNewGeometry")
        dot = self.n("ShaderNodeVectorMath", _operation="DOT_PRODUCT", **{})
        self.nt.links.new(bev.outputs["Normal"], dot.inputs[0])
        self.nt.links.new(geo.outputs["Normal"], dot.inputs[1])
        inv = self._math("SUBTRACT", 1.0, dot.outputs["Value"], False)
        return self._math("MULTIPLY", inv, gain, True)

    def bump(self, height, strength, distance=0.002):
        return self.n("ShaderNodeBump", Height=height, Strength=strength, Distance=distance).outputs["Normal"]


def proc_limestone(nb):
    n1 = nb.noise(3.0, 8.0, 0.6)
    n2 = nb.noise(28.0, 4.0, 0.7)
    streak_map = nb.n("ShaderNodeMapping", Vector=nb.coord.outputs["Object"], Scale=(26.0, 26.0, 1.2))
    streak = nb.noise(1.0, 6.0, 0.6, vec=streak_map.outputs[0])
    vor = nb.n("ShaderNodeTexVoronoi", Vector=nb.coord.outputs["Object"], Scale=55.0)
    pits = nb._math("LESS_THAN", vor.outputs["Distance"], 0.09)
    ao = nb.ao(0.06)
    edge = nb.edge(0.005, 2.0)
    base = nb.ramp(n1.outputs["Fac"], [(0.30, (0.150, 0.132, 0.104)), (0.55, (0.205, 0.183, 0.145)),
                                       (0.75, (0.172, 0.156, 0.124))])
    speck = nb.mix(nb._math("MULTIPLY", nb._math("GREATER_THAN", n2.outputs["Fac"], 0.60), 0.7), base, (0.085, 0.078, 0.062))
    stained = nb.mix(nb._math("MULTIPLY", nb._math("MULTIPLY", nb._math("SUBTRACT", streak.outputs["Fac"], 0.45), 3.0, True), 0.55),
                     speck, (0.070, 0.064, 0.052))
    grime = nb.mix(nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.55), stained, (0.030, 0.027, 0.022))
    worn = nb.mix(nb._math("MULTIPLY", edge, 0.55), grime, (0.30, 0.28, 0.235))
    col = nb.mix(nb._math("MULTIPLY", pits, 0.8), worn, (0.045, 0.041, 0.034))
    rough = nb._math("ADD", 0.76, nb._math("MULTIPLY", n2.outputs["Fac"], 0.16), True)
    height = nb._math("SUBTRACT", nb._math("ADD", nb._math("MULTIPLY", n2.outputs["Fac"], 0.6), nb._math("MULTIPLY", n1.outputs["Fac"], 0.4)),
                      nb._math("MULTIPLY", pits, 0.6))
    return col, rough, 0.0, nb.bump(height, 0.7, 0.004)


def proc_walnut(nb):
    # straight vertical grain: noise stretched along Z, plus fine pores
    gmap = nb.n("ShaderNodeMapping", Vector=nb.coord.outputs["Object"], Scale=(55.0, 55.0, 2.2))
    grain = nb.noise(1.0, 9.0, 0.62, vec=gmap.outputs[0], dist=0.6)
    pmap = nb.n("ShaderNodeMapping", Vector=nb.coord.outputs["Object"], Scale=(420.0, 420.0, 28.0))
    pores = nb.noise(1.0, 3.0, 0.6, vec=pmap.outputs[0])
    figure = nb.noise(5.0, 4.0, 0.5)
    ao = nb.ao(0.04)
    edge = nb.edge(0.004, 2.0)
    g = nb._math("ADD", nb._math("MULTIPLY", grain.outputs["Fac"], 0.8), nb._math("MULTIPLY", figure.outputs["Fac"], 0.2))
    base = nb.ramp(g, [(0.30, (0.018, 0.009, 0.005)), (0.46, (0.040, 0.020, 0.010)), (0.56, (0.062, 0.033, 0.017)),
                       (0.72, (0.030, 0.016, 0.008))])
    pored = nb.mix(nb._math("MULTIPLY", nb._math("GREATER_THAN", pores.outputs["Fac"], 0.64), 0.6), base, (0.010, 0.006, 0.004))
    grime = nb.mix(nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.6), pored, (0.008, 0.005, 0.003))
    col = nb.mix(nb._math("MULTIPLY", edge, 0.5), grime, (0.10, 0.062, 0.034))
    rough = nb._math("ADD", 0.42, nb._math("MULTIPLY", pores.outputs["Fac"], 0.22), True)
    height = nb._math("ADD", nb._math("MULTIPLY", grain.outputs["Fac"], 0.35),
                      nb._math("MULTIPLY", nb._math("GREATER_THAN", pores.outputs["Fac"], 0.64), -0.4))
    return col, rough, 0.0, nb.bump(height, 0.35, 0.0015)


def proc_bronze(nb):
    n1 = nb.noise(7.0, 8.0, 0.62)
    n2 = nb.noise(45.0, 5.0, 0.6)
    n3 = nb.noise(160.0, 3.0, 0.6)
    ao = nb.ao(0.035)
    edge = nb.edge(0.004, 3.0)
    crev = nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.6)
    patina_mask = nb._math("MINIMUM", nb._math("ADD", nb._math("MULTIPLY", crev, 1.3),
                                                 nb._math("MULTIPLY", nb._math("GREATER_THAN", n1.outputs["Fac"], 0.66), 0.45)), 1.0)
    tarnish = nb._math("MULTIPLY", nb._math("SUBTRACT", n2.outputs["Fac"], 0.35), 2.2, True)
    base = nb.ramp(n1.outputs["Fac"], [(0.3, (0.200, 0.118, 0.050)), (0.6, (0.290, 0.180, 0.078)), (0.8, (0.240, 0.145, 0.060))])
    dark = nb.mix(nb._math("MULTIPLY", tarnish, 0.75), base, (0.075, 0.048, 0.024))
    pat = nb.ramp(n3.outputs["Fac"], [(0.35, (0.070, 0.150, 0.115)), (0.7, (0.135, 0.245, 0.190))])
    col = nb.mix(patina_mask, dark, pat)
    col = nb.mix(nb._math("MULTIPLY", edge, 0.75), col, (0.52, 0.36, 0.17))
    metal = nb._math("SUBTRACT", 1.0, nb._math("MULTIPLY", patina_mask, 0.9), True)
    rough = nb._math("ADD", nb._math("ADD", nb._math("ADD", 0.24, nb._math("MULTIPLY", n2.outputs["Fac"], 0.12)),
                                     nb._math("MULTIPLY", tarnish, 0.12)),
                     nb._math("MULTIPLY", patina_mask, 0.5), True)
    height = nb._math("ADD", nb._math("MULTIPLY", patina_mask, 0.6), nb._math("MULTIPLY", n3.outputs["Fac"], 0.3))
    return col, rough, metal, nb.bump(height, 0.45, 0.0015)


def proc_iron(nb):
    n1 = nb.noise(9.0, 8.0, 0.65)
    n2 = nb.noise(70.0, 6.0, 0.65)
    ao = nb.ao(0.05)
    edge = nb.edge(0.004, 2.0)
    crev = nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.55)
    rust_mask = nb._math("MINIMUM", nb._math("ADD", nb._math("MULTIPLY", crev, 1.4),
                                               nb._math("MULTIPLY", nb._math("GREATER_THAN", n1.outputs["Fac"], 0.60), 0.6)), 1.0)
    steel = nb.ramp(n2.outputs["Fac"], [(0.3, (0.040, 0.041, 0.044)), (0.7, (0.075, 0.076, 0.080))])
    rust = nb.ramp(n2.outputs["Fac"], [(0.3, (0.095, 0.040, 0.018)), (0.7, (0.19, 0.082, 0.034))])
    col = nb.mix(rust_mask, steel, rust)
    col = nb.mix(nb._math("MULTIPLY", edge, 0.6), col, (0.16, 0.16, 0.165))
    metal = nb._math("SUBTRACT", 0.85, nb._math("MULTIPLY", rust_mask, 0.8), True)
    rough = nb._math("ADD", nb._math("ADD", 0.40, nb._math("MULTIPLY", n2.outputs["Fac"], 0.16)),
                     nb._math("MULTIPLY", rust_mask, 0.4), True)
    height = nb._math("ADD", nb._math("MULTIPLY", n2.outputs["Fac"], 0.5), nb._math("MULTIPLY", rust_mask, 0.6))
    return col, rough, metal, nb.bump(height, 0.5, 0.0015)


def proc_felt(nb):
    fib = nb.noise(220.0, 6.0, 0.75)
    n1 = nb.noise(12.0, 3.0, 0.5)
    ao = nb.ao(0.02)
    base = nb.ramp(n1.outputs["Fac"], [(0.3, (0.030, 0.075, 0.045)), (0.7, (0.045, 0.105, 0.062))])
    col = nb.mix(nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.7), base, (0.012, 0.025, 0.016))
    return col, nb._math("ADD", 0.88, nb._math("MULTIPLY", fib.outputs["Fac"], 0.1), True), 0.0, \
        nb.bump(fib.outputs["Fac"], 0.35, 0.001)


def proc_card(nb, rose_img):
    tex = nb.n("ShaderNodeTexImage", Vector=nb.coord.outputs["UV"])
    tex.image = rose_img
    n1 = nb.noise(30.0, 6.0, 0.6)
    ao = nb.ao(0.01)
    col = nb.mix(nb._math("POWER", nb._math("SUBTRACT", 1.0, ao), 0.8), tex.outputs["Color"], (0.10, 0.08, 0.05))
    rough = nb._math("ADD", 0.52, nb._math("MULTIPLY", n1.outputs["Fac"], 0.14), True)
    return col, rough, 0.0, nb.bump(n1.outputs["Fac"], 0.08, 0.001)


def compass_rose(size=512):
    """Aged ivory compass card with degree ring, 32-point star and red north point."""
    ys, xs = np.mgrid[0:size, 0:size].astype(np.float32)
    u = (xs + 0.5) / size * 2.0 - 1.0
    v = (ys + 0.5) / size * 2.0 - 1.0
    r = np.sqrt(u * u + v * v)
    th = np.arctan2(u, v)  # 0 at +v (north), clockwise towards +u (east)
    rng = np.random.default_rng(9)
    grain = rng.normal(0.0, 1.0, (size // 8, size // 8)).astype(np.float32)
    grain = np.kron(grain, np.ones((8, 8), np.float32))[:size, :size]
    paper = np.array([0.66, 0.58, 0.42], np.float32)[None, None, :] * (1.0 + 0.035 * grain[..., None])
    paper *= (1.0 - 0.22 * np.clip(r - 0.55, 0.0, 1.0) / 0.45)[..., None]
    img = paper.copy()
    ink = np.array([0.035, 0.03, 0.025], np.float32)
    red = np.array([0.42, 0.06, 0.04], np.float32)

    def paint(mask, colr, alpha=1.0):
        m = np.clip(mask.astype(np.float32) * alpha, 0.0, 1.0)[..., None]
        img[:] = img * (1.0 - m) + colr[None, None, :] * m

    aa = 1.5 / size
    for rad, w in ((0.97, 0.010), (0.86, 0.006), (0.74, 0.004), (0.30, 0.004)):
        paint(np.clip(1.0 - np.abs(r - rad) / (w + aa), 0.0, 1.0), ink)
    deg = np.degrees(th) % 360.0
    for step, inner, w in ((2.0, 0.90, 0.20), (10.0, 0.86, 0.35), (30.0, 0.80, 0.55)):
        d = np.abs(((deg + step / 2.0) % step) - step / 2.0)
        paint((d < w) & (r > inner) & (r < 0.97), ink)
    # 32-point star: kite-shaped points, alternating ink/red for the cardinal north point.
    for k, (length, half_w) in enumerate([(0.72, 0.085)] * 4 + [(0.55, 0.065)] * 4 + [(0.42, 0.04)] * 8):
        if k < 4:
            ang = k * 90.0
        elif k < 8:
            ang = 45.0 + (k - 4) * 90.0
        else:
            ang = 22.5 + (k - 8) * 45.0
        a = math.radians(ang)
        ax, ay = math.sin(a), math.cos(a)
        along = u * ax + v * ay
        across = -u * ay + v * ax
        t = np.clip(along / length, 0.0, 1.0)
        inside = (along > 0) & (along < length) & (np.abs(across) < half_w * (1.0 - t))
        half = across > 0
        colr = red if (k == 0) else ink
        paint(inside & half, colr)
        paint(inside & ~half, colr * 0.35 + paper[0, 0] * 0.65 if k else red * 0.6)
    # Fleur-de-lis stand-in: a red north triangle on the outer ring.
    along = v
    paint((along > 0.76) & (along < 0.86) & (np.abs(u) < (0.86 - along) * 0.45), red)
    paint(np.clip(1.0 - r / 0.05, 0.0, 1.0) > 0.2, ink * 2.0)
    rgba = np.concatenate([np.clip(img, 0.0, 1.0), np.ones((size, size, 1), np.float32)], axis=2)
    im = bpy.data.images.new("CompassRoseSrc", size, size, alpha=False, float_buffer=True)
    im.pixels.foreach_set(rgba.ravel())
    im.pack()
    return im


# ----------------------------------------------------------------------------- baking
def new_image(name, res, noncolor):
    img = bpy.data.images.new(name, res, res, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "Non-Color" if noncolor else "sRGB"
    img.generated_color = (0.5, 0.5, 1.0, 1.0) if noncolor else (0.0, 0.0, 0.0, 1.0)
    return img


def bake_material(obj, mat_name, proc, res, extra=None):
    """Bake procedural shader of obj (single material) into albedo / MR / normal images."""
    scene = bpy.context.scene
    mat = bpy.data.materials.new(mat_name + "_bake")
    nb = NB(mat)
    col, rough, metal, nrm = proc(nb, *(extra or ()))
    img_c = new_image(mat_name + "_albedo", res, False)
    img_mr = new_image(mat_name + "_mr", max(256, res // 2), True)
    img_n = new_image(mat_name + "_normal", res, True)
    target = nb.nt.nodes.new("ShaderNodeTexImage")
    emit = nb.nt.nodes.new("ShaderNodeEmission")
    nb.nt.links.new(emit.outputs[0], nb.out.inputs["Surface"])
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    select_only([obj])
    nb.nt.nodes.active = target

    def link_value(v, sock):
        if isinstance(v, bpy.types.NodeSocket):
            nb.nt.links.new(v, sock)
        else:
            sock.default_value = v

    # albedo
    target.image = img_c
    nb.nt.links.new(col, emit.inputs["Color"])
    scene.cycles.samples = 24
    bpy.ops.object.bake(type="EMIT", margin=6, use_clear=True)
    # roughness (G) + metallic (B)
    comb = nb.nt.nodes.new("ShaderNodeCombineColor")
    comb.inputs[0].default_value = 1.0
    link_value(rough, comb.inputs[1])
    link_value(metal, comb.inputs[2])
    nb.nt.links.new(comb.outputs[0], emit.inputs["Color"])
    target.image = img_mr
    scene.cycles.samples = 8
    bpy.ops.object.bake(type="EMIT", margin=6, use_clear=True)
    # tangent-space normal
    bsdf = nb.nt.nodes.new("ShaderNodeBsdfPrincipled")
    nb.nt.links.new(nrm, bsdf.inputs["Normal"])
    nb.nt.links.new(bsdf.outputs[0], nb.out.inputs["Surface"])
    target.image = img_n
    scene.cycles.samples = 8
    bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", margin=6, use_clear=True)
    for im in (img_c, img_mr, img_n):
        im.pack()
    return img_c, img_mr, img_n


def pbr_material(name, imgs, normal_strength=1.0, coat=0.0, coat_rough=0.1, sheen=None):
    img_c, img_mr, img_n = imgs
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.use_backface_culling = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = img_c
    nt.links.new(tc.outputs["Color"], bsdf.inputs["Base Color"])
    tmr = nt.nodes.new("ShaderNodeTexImage")
    tmr.image = img_mr
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tmr.outputs["Color"], sep.inputs[0])
    nt.links.new(sep.outputs[1], bsdf.inputs["Roughness"])
    nt.links.new(sep.outputs[2], bsdf.inputs["Metallic"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img_n
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = normal_strength
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if coat > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = coat_rough
    if sheen:
        bsdf.inputs["Sheen Weight"].default_value = 1.0
        bsdf.inputs["Sheen Roughness"].default_value = sheen[1]
        bsdf.inputs["Sheen Tint"].default_value = (*sheen[0], 1.0)
    return mat


def gltf_output_group(nt, thickness):
    ng = bpy.data.node_groups.get("glTF Material Output")
    if ng is None:
        ng = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        ng.interface.new_socket(name="Thickness", in_out="INPUT", socket_type="NodeSocketFloat")
    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.inputs["Thickness"].default_value = thickness
    return grp


def fix_pointer_intensity(doc, raw):
    """Rescale KHR_animation_pointer light-intensity tracks to the static light's unit convention.

    The exporter writes the static punctual intensity and the animated pointer track with different
    watt-to-candela factors; normalise the track so its first key equals the exported static value.
    """
    lights = doc.get("extensions", {}).get("KHR_lights_punctual", {}).get("lights", [])
    for anim in doc.get("animations", []):
        for ch in anim["channels"]:
            ptr = ch["target"].get("extensions", {}).get("KHR_animation_pointer", {}).get("pointer", "")
            parts = ptr.split("/")
            if len(parts) != 6 or parts[1:4] != ["extensions", "KHR_lights_punctual", "lights"] or parts[5] != "intensity":
                continue
            acc = doc["accessors"][anim["samplers"][ch["sampler"]]["output"]]
            bv = doc["bufferViews"][acc["bufferView"]]
            off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
            vals = np.frombuffer(bytes(raw[off:off + 4 * acc["count"]]), dtype="<f4").copy()
            ratio = lights[int(parts[4])]["intensity"] / float(vals[0])
            vals *= ratio
            raw[off:off + 4 * acc["count"]] = vals.astype("<f4").tobytes()
            acc["min"], acc["max"] = [float(vals.min())], [float(vals.max())]


# ----------------------------------------------------------------------------- build
def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.render.fps = FPS
    scene.frame_start = 1
    scene.frame_end = LOOP + 1

    # ---- limestone plinth (octagonal, two tiers with a recessed reveal), z 0 .. 0.130
    plinth = lathe("Plinth", [(0.0, 0.0), (0.330, 0.0), (0.330, 0.062), (0.300, 0.070), (0.300, 0.078),
                              (0.282, 0.078), (0.282, 0.090), (0.296, 0.090), (0.296, 0.122), (0.270, 0.130),
                              (0.0, 0.130)], 8, phase=math.pi / 8)
    bevel(plinth, 0.004, 3)

    # ---- octagonal walnut pedestal with turned mouldings, z 0.130 .. 0.930
    ped_prof = [(0.0, 0.130), (0.205, 0.130), (0.205, 0.165), (0.190, 0.175), (0.190, 0.190), (0.172, 0.205),
                (0.150, 0.215), (0.138, 0.240), (0.132, 0.300), (0.114, 0.740),
                (0.110, 0.790), (0.122, 0.800), (0.122, 0.812), (0.112, 0.822), (0.130, 0.850),
                (0.160, 0.880), (0.185, 0.900), (0.185, 0.930), (0.0, 0.930)]
    pedestal = lathe("Pedestal", ped_prof, 8, phase=math.pi / 8)
    bevel(pedestal, 0.005, 3)
    # raised fielded panels on four faces of the shaft
    panels = []
    for k in range(4):
        a = k * math.pi / 2
        c8 = math.cos(math.pi / 8)
        ap_mid = 0.5 * (0.130 + 0.1155) * c8  # shaft apothem at panel centre height
        tilt = math.atan2((0.130 - 0.1155) * c8, 0.36)
        p = box(f"Panel{k}", (0.016, 0.105, 0.36), (0.0, 0.0, 0.0))
        p.location = (math.cos(a) * (ap_mid - 0.003), math.sin(a) * (ap_mid - 0.003), 0.525)
        p.rotation_euler = (0.0, -tilt, a)
        select_only([p])
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        bevel(p, 0.004, 2)
        panels.append(p)

    # ---- bronze: collar, bowl, rim, brackets, cups, hood ring, finial, lamp housing
    collar = lathe("Collar", [(0.0, 0.925), (0.200, 0.925), (0.206, 0.932), (0.206, 0.948), (0.196, 0.955),
                              (0.0, 0.955)], 64)
    bevel(collar, 0.002, 2)
    bowl = lathe("Bowl", [(0.0, 0.952), (0.160, 0.952), (0.182, 0.965), (0.204, 0.990), (0.214, 1.020),
                          (0.212, 1.055), (0.204, 1.080), (0.200, 1.094), (0.214, 1.098), (0.214, 1.112),
                          (0.186, 1.112), (0.180, 1.090), (0.168, 1.060), (0.150, 1.040), (0.0, 1.040)], 64)
    bevel(bowl, 0.0015, 2)
    bronze_parts = [collar, bowl]
    for side in (-1.0, 1.0):
        bar = box(f"Bracket{side:+.0f}", (0.044, 0.24, 0.020), (0.0, side * 0.265, 0.944))
        bevel(bar, 0.004, 2)
        web = box(f"BracketWeb{side:+.0f}", (0.014, 0.10, 0.050), (0.0, side * 0.205, 0.915))
        bevel(web, 0.003, 2)
        cup = lathe(f"SphereCup{side:+.0f}", [(0.0, 0.954), (0.046, 0.954), (0.046, 0.966), (0.040, 0.978),
                                              (0.030, 0.984), (0.0, 0.984)], 40)
        cup.location = (0.0, side * 0.318, 0.0)
        knob = lathe(f"Clamp{side:+.0f}", [(0.0, 0.900), (0.012, 0.900), (0.016, 0.912), (0.016, 0.934),
                                           (0.0, 0.934)], 6)
        knob.location = (0.0, side * 0.318, 0.0)
        for o in (cup, knob):
            select_only([o])
            bpy.ops.object.transform_apply(location=True)
        bevel(knob, 0.002, 2)
        bronze_parts += [bar, web, cup, knob]
    hood = lathe("HoodRing", [(0.171, 1.118), (0.191, 1.118), (0.191, 1.112), (0.208, 1.112), (0.208, 1.128),
                              (0.198, 1.138), (0.171, 1.138)], 64, closed=True)
    bevel(hood, 0.0015, 2)
    finial = lathe("Finial", [(0.0, 1.270), (0.028, 1.270), (0.036, 1.280), (0.036, 1.290), (0.022, 1.300),
                              (0.018, 1.310), (0.026, 1.318), (0.024, 1.326), (0.008, 1.332), (0.0, 1.332)], 32)
    bevel(finial, 0.001, 2)
    bronze_parts += [hood, finial]
    # side oil lamp on +X: bracket arm, base, window frame posts, cap and chimney
    lamp_x = 0.300
    arm = box("LampArm", (0.120, 0.030, 0.018), (0.235, 0.0, 0.985))
    bevel(arm, 0.003, 2)
    lamp_base = lathe("LampBase", [(0.0, 0.976), (0.040, 0.976), (0.046, 0.986), (0.046, 0.998),
                                   (0.040, 1.002), (0.0, 1.002)], 32)
    lamp_cap = lathe("LampCap", [(0.0, 1.074), (0.042, 1.074), (0.048, 1.082), (0.036, 1.098),
                                 (0.016, 1.108), (0.016, 1.140), (0.022, 1.146), (0.022, 1.152),
                                 (0.0, 1.152)], 32)
    for o in (lamp_base, lamp_cap):
        o.location.x = lamp_x
        select_only([o])
        bpy.ops.object.transform_apply(location=True)
        bevel(o, 0.0015, 2)
    posts = []
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        p = cyl(f"LampPost{k}", 0.005, 0.074, (lamp_x + 0.041 * math.cos(a), 0.041 * math.sin(a), 1.038), verts=12)
        posts.append(p)
    bronze_parts += [arm, lamp_base, lamp_cap] + posts

    # ---- cast-iron corrector spheres, resting in their cups
    spheres = [sphere(f"Corrector{side:+.0f}", 0.074, (0.0, side * 0.318, 0.984 + 0.074 - 0.006), 40, 20)
               for side in (-1.0, 1.0)]

    # ---- felt gasket under the dome
    gasket = lathe("Gasket", [(0.150, 1.112), (0.191, 1.112), (0.191, 1.118), (0.152, 1.118)], 64, closed=True)

    # ---- glass dome shell (outer r .172, wall 7 mm), resting on gasket and inside hood ring
    steps = 16
    outer = [(0.170 * math.cos(math.pi / 2 * i / steps), 1.118 + 0.155 * math.sin(math.pi / 2 * i / steps))
             for i in range(steps)] + [(0.0, 1.273)]
    inner = [(0.0, 1.266)] + [(0.163 * math.cos(math.pi / 2 * i / steps), 1.118 + 0.148 * math.sin(math.pi / 2 * i / steps))
                              for i in range(steps - 1, -1, -1)]
    dome = lathe("GlassDome", outer + inner, 64, closed=True)

    # ---- lamp chimney glass (amber, emissive)
    lamp_glass = lathe("LampGlass", [(0.0, 1.002), (0.034, 1.002), (0.038, 1.020), (0.038, 1.056),
                                     (0.034, 1.074), (0.0, 1.074)], 32)
    lamp_glass.location.x = lamp_x
    select_only([lamp_glass])
    bpy.ops.object.transform_apply(location=True)

    # ---- gimballed compass assembly (moves): gimbal ring, pivot pins, compass bowl, pivot jewel cap
    gimbal_z = 1.072
    gring = torus("GimbalRing", 0.150, 0.006, (0.0, 0.0, gimbal_z), 64, 12)
    pins = [cyl(f"GimbalPin{s:+.0f}", 0.005, 0.024, (0.0, s * 0.162, gimbal_z), verts=12,
                rot=(math.pi / 2, 0.0, 0.0)) for s in (-1.0, 1.0)]
    pivots = [cyl(f"BowlPin{s:+.0f}", 0.0045, 0.026, (s * 0.137, 0.0, gimbal_z), verts=12,
                  rot=(0.0, math.pi / 2, 0.0)) for s in (-1.0, 1.0)]
    cbowl = lathe("CompassBowl", [(0.0, 1.032), (0.090, 1.032), (0.118, 1.048), (0.128, 1.070),
                                  (0.130, 1.084), (0.122, 1.084), (0.120, 1.072), (0.110, 1.056),
                                  (0.0, 1.056)], 64)
    bevel(cbowl, 0.0012, 2)
    lubber = box("LubberPost", (0.004, 0.006, 0.018), (0.0, 0.118, 1.074))
    spindle = cyl("Spindle", 0.004, 0.030, (0.0, 0.0, 1.068), verts=12)
    moving_gimbal = [gring] + pins + pivots + [cbowl, lubber, spindle]
    jewel = lathe("JewelCap", [(0.0, 1.0795), (0.012, 1.0795), (0.012, 1.0830), (0.008, 1.0880), (0.0, 1.0895)], 24)
    card = lathe("CompassCard", [(0.0, 1.0760), (0.112, 1.0760), (0.112, 1.0795), (0.0, 1.0795)], 96)
    # planar UVs for the card so the rose maps exactly
    card.data.uv_layers.new(name="UVMap")
    uvl = card.data.uv_layers[0].data
    for poly in card.data.polygons:
        for li in poly.loop_indices:
            co = card.data.vertices[card.data.loops[li].vertex_index].co
            uvl[li].uv = (0.5 + co.x / 0.226, 0.5 + co.y / 0.226)

    # ---- finish all meshes
    for o in [plinth, pedestal, *panels, *bronze_parts, *spheres, gasket, lamp_glass, *moving_gimbal, jewel]:
        finish(o)
    finish(card, 30.0)
    finish(dome, 40.0)

    # ---- join into bake groups
    walnut = join([pedestal, *panels], "WalnutPedestal")
    bronze = join(bronze_parts, "BronzeBinnacle")
    iron = join(spheres, "IronCorrectors")
    for o in moving_gimbal:
        weight_all(o, "Gimbal")
    weight_all(jewel, "Card")
    moving = join(moving_gimbal + [jewel], "GimbalAssembly")
    weight_all(card, "Card")
    for o in (plinth, walnut, bronze, iron, gasket, moving):
        smart_uv(o)

    rose = compass_rose(512)
    m_lime = pbr_material("WeatheredLimestone", bake_material(plinth, "limestone", proc_limestone, 512),
                          normal_strength=1.0)
    m_walnut = pbr_material("OiledWalnut", bake_material(walnut, "walnut", proc_walnut, 512),
                            coat=0.25, coat_rough=0.22)
    m_bronze = pbr_material("AgedBronze", bake_material(bronze, "bronze", proc_bronze, 1024))
    m_iron = pbr_material("CastIron", bake_material(iron, "iron", proc_iron, 512))
    m_felt = pbr_material("GreenFelt", bake_material(gasket, "felt", proc_felt, 256),
                          sheen=((0.32, 0.55, 0.40), 0.45))
    m_moving = pbr_material("GimbalBronze", bake_material(moving, "gimbal", proc_bronze, 512))
    m_card = pbr_material("CompassCard", bake_material(card, "card", proc_card, 512, extra=(rose,)))
    for o, m in ((plinth, m_lime), (walnut, m_walnut), (bronze, m_bronze), (iron, m_iron), (gasket, m_felt),
                 (moving, m_moving), (card, m_card)):
        o.data.materials.clear()
        o.data.materials.append(m)
    bpy.data.images.remove(rose)

    # ---- smoked glass dome: transmission + IOR + volume attenuation (thickness 7 mm)
    m_glass = bpy.data.materials.new("SmokedDomeGlass")
    m_glass.use_nodes = True
    gnt = m_glass.node_tree
    g = gnt.nodes["Principled BSDF"]
    g.inputs["Base Color"].default_value = (0.86, 0.90, 0.88, 1.0)
    g.inputs["Roughness"].default_value = 0.03
    g.inputs["IOR"].default_value = 1.52
    g.inputs["Transmission Weight"].default_value = 1.0
    gltf_output_group(gnt, 0.007)
    absorb = gnt.nodes.new("ShaderNodeVolumeAbsorption")
    absorb.inputs["Color"].default_value = (0.62, 0.70, 0.66, 1.0)
    absorb.inputs["Density"].default_value = 4.0
    gnt.links.new(absorb.outputs["Volume"], gnt.nodes["Material Output"].inputs["Volume"])
    dome.data.materials.append(m_glass)
    smart_uv(dome)

    # ---- amber lamp glass: emissive (strength > 1) + partial transmission
    m_amber = bpy.data.materials.new("AmberLampGlass")
    m_amber.use_nodes = True
    a = m_amber.node_tree.nodes["Principled BSDF"]
    a.inputs["Base Color"].default_value = (0.80, 0.42, 0.12, 1.0)
    a.inputs["Roughness"].default_value = 0.18
    a.inputs["Transmission Weight"].default_value = 0.35
    a.inputs["Emission Color"].default_value = (1.0, 0.52, 0.18, 1.0)
    a.inputs["Emission Strength"].default_value = 4.0
    lamp_glass.data.materials.append(m_amber)
    smart_uv(lamp_glass)

    # ---- skeleton: Root (static) -> Gimbal (rocks about Y) -> Card (swings about Z)
    arm_data = bpy.data.armatures.new("BinnacleRig")
    rig = bpy.data.objects.new("BinnacleRig", arm_data)
    scene.collection.objects.link(rig)
    select_only([rig])
    bpy.ops.object.mode_set(mode="EDIT")
    root = arm_data.edit_bones.new("Root")
    root.head, root.tail = (0.0, 0.0, 0.0), (0.0, 0.0, 0.20)
    gb = arm_data.edit_bones.new("Gimbal")
    gb.head, gb.tail = (0.0, 0.0, gimbal_z), (0.0, 0.0, gimbal_z + 0.08)
    gb.parent = root
    cb = arm_data.edit_bones.new("Card")
    cb.head, cb.tail = (0.0, 0.0, 1.076), (0.0, 0.0, 1.136)
    cb.parent = gb
    bpy.ops.object.mode_set(mode="OBJECT")
    for o in (moving, card):
        o.parent = rig
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = rig

    select_only([rig])
    bpy.ops.object.mode_set(mode="POSE")
    pg = rig.pose.bones["Gimbal"]
    pc = rig.pose.bones["Card"]
    for pb in (pg, pc):
        pb.rotation_mode = "XYZ"
    for f in range(1, LOOP + 2, 4):
        t = (f - 1) / LOOP * 2.0 * math.pi
        roll = math.radians(6.0) * math.sin(t) + math.radians(1.5) * math.sin(3.0 * t + 0.6)
        pitch = math.radians(2.5) * math.sin(2.0 * t + 1.1)
        yaw = math.radians(16.0) * math.sin(t + 0.4) + math.radians(5.0) * math.sin(4.0 * t)
        pg.rotation_euler = (pitch, 0.0, roll)
        pc.rotation_euler = (0.0, yaw, 0.0)
        pg.keyframe_insert("rotation_euler", frame=f)
        pc.keyframe_insert("rotation_euler", frame=f)
    bpy.ops.object.mode_set(mode="OBJECT")
    if rig.animation_data and rig.animation_data.action:
        rig.animation_data.action.name = "BinnacleSwell"

    # ---- lights: warm spot under the dome finial onto the card, amber point light in the lamp
    spot = bpy.data.lights.new("CardSpot", type="SPOT")
    spot.energy = 3.0
    spot.color = (1.0, 0.86, 0.66)
    spot.spot_size = math.radians(80.0)
    spot.spot_blend = 0.6
    spot.shadow_soft_size = 0.01
    so = bpy.data.objects.new("CardSpot", spot)
    so.location = (0.0, 0.0, 1.255)
    scene.collection.objects.link(so)
    lamp = bpy.data.lights.new("OilLamp", type="POINT")
    lamp.energy = 2.5
    lamp.color = (1.0, 0.58, 0.24)
    lamp.shadow_soft_size = 0.012
    lo = bpy.data.objects.new("OilLamp", lamp)
    lo.location = (lamp_x, 0.0, 1.038)
    scene.collection.objects.link(lo)
    # flame flicker on the lamp intensity (exported via KHR_animation_pointer)
    for f in range(1, LOOP + 2, 6):
        t = (f - 1) / LOOP * 2.0 * math.pi
        lamp.energy = 2.5 + 0.45 * math.sin(5.0 * t) + 0.25 * math.sin(11.0 * t + 0.7)
        lamp.keyframe_insert("energy", frame=f)
    if lamp.animation_data and lamp.animation_data.action:
        lamp.animation_data.action.name = "LampFlicker"

    # ---- embedded camera framing the dome three-quarter
    cam_d = bpy.data.cameras.new("BinnacleCam")
    cam_d.lens = 50.0
    cam_d.clip_start = 0.01
    cam = bpy.data.objects.new("BinnacleCam", cam_d)
    cam.location = (1.55, -1.75, 1.62)
    cam.rotation_euler = (Vector((0.0, 0.0, 0.78)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.frame_set(1)

    # ---- export (glTF separate, then inline everything as base64 data URIs)
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir) / "part.gltf"
        bpy.ops.export_scene.gltf(
            filepath=str(tmp), export_format="GLTF_SEPARATE", export_apply=False,
            export_animations=True, export_skins=True, export_cameras=True, export_lights=True,
            export_pointer_animation=True, export_animation_mode="ACTIONS",
            export_normals=True, export_texcoords=True, export_materials="EXPORT",
            export_image_format="JPEG", export_jpeg_quality=82, export_yup=True,
        )
        doc = json.loads(tmp.read_text(encoding="utf-8"))
        for buf in doc.get("buffers", []):
            uri = buf.get("uri", "")
            if uri and not uri.startswith("data:"):
                raw = bytearray((pathlib.Path(tmpdir) / unquote(uri)).read_bytes())
                fix_pointer_intensity(doc, raw)
                buf["uri"] = "data:application/octet-stream;base64," + base64.b64encode(bytes(raw)).decode("ascii")
        for img in doc.get("images", []):
            uri = img.get("uri", "")
            if uri and not uri.startswith("data:"):
                f = pathlib.Path(tmpdir) / unquote(uri)
                mime = img.get("mimeType") or mimetypes.guess_type(f.name)[0] or "image/png"
                img["mimeType"] = mime
                img["uri"] = f"data:{mime};base64," + base64.b64encode(f.read_bytes()).decode("ascii")
        OUT_PATH.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    print("BUILT", OUT_PATH, OUT_PATH.stat().st_size)


if __name__ == "__main__":
    build()
