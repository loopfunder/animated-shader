"""House Beam Engine: a tabletop walking-beam engine whose linkage is solved, not faked.

Rebuild (Blender 4 or newer, used for its polygon tessellator and BVH ray casts):
    blender -b -P build.py -- part.gltf
Modelled in millimetres, Z up; written as metres, Y up. Every frame solves the
crank -> connecting rod -> beam -> link -> crosshead chain, so pins stay in their holes.
"""
import base64, json, struct, sys, zlib
from pathlib import Path
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import tessellate_polygon

TAU = 2 * np.pi
FRAMES, FPS = 240, 30
TILE = 70.0            # millimetres covered by one texture repeat
Y0 = -36.0             # the plane in which the beam swings
DECK = 38.0
PIVOT = np.array([0., Y0, 270.])
HALF = 120.0           # beam centre to either end pin
SHAFT = np.array([120., Y0, 112.])
CRANK = 32.0
ROD = 158.0            # connecting rod between pin centres
LINK = 64.0            # beam end to crosshead
PUMP_X, PUMP_ROD = -66.0, 84.0
PISTON = 101.0         # crosshead to piston centre
GOV = np.array([120., 56., 232.])
ARM, HINGE = 42.0, 24.0

X, Y, Z = np.eye(3)
vec = lambda *a: np.array(a, dtype=float)
unit = lambda v: np.asarray(v, float) / np.linalg.norm(v)

# ---------------------------------------------------------------- scene graph
nodes = {}
batches = {}


def node(name, at, parent=None):
    nodes[name] = dict(at=np.asarray(at, float), parent=parent)
    return name


def emit(owner, mat, tris, uvs, crease=38.):
    """Store one primitive given as (T,3,3) world corners in the assembly pose."""
    tris, uvs = np.asarray(tris, float), np.asarray(uvs, float)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    area = np.linalg.norm(n, axis=1)
    keep = area > 1e-7
    tris, uvs, n, area = tris[keep], uvs[keep], n[keep], area[keep]
    face = n / area[:, None]
    _, ids = np.unique(np.round(tris.reshape(-1, 3), 3), axis=0, return_inverse=True)
    ids = ids.reshape(-1)
    around = {}
    for corner, i in enumerate(ids):
        around.setdefault(int(i), []).append(corner // 3)
    limit = np.cos(np.radians(crease))
    normals = np.empty((len(ids), 3))
    for corner, i in enumerate(ids):
        f = np.array(around[int(i)])
        f = f[face[f] @ face[corner // 3] > limit]
        normals[corner] = n[f].sum(axis=0)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    batches.setdefault((owner, mat), []).append((tris.reshape(-1, 3), normals, uvs.reshape(-1, 2)))


# ---------------------------------------------------------------- primitives
def basis(w, hint=None):
    w = unit(w)
    h = np.asarray(hint, float) if hint is not None else (Y if abs(w @ X) > .9 else X)
    u = unit(h - w * (h @ w))
    return u, np.cross(w, u), w


def skin(owner, mat, rings, loop=False, caps=True, crease=38.):
    """Skin a list of equally sized closed rings; winding is settled by enclosed volume."""
    R = np.asarray(rings, float)
    rows, n = R.shape[:2]
    around = np.linalg.norm(np.roll(R, -1, axis=1) - R, axis=2)
    wide = around[around.sum(axis=1).argmax()]
    u = np.concatenate(([0.], np.cumsum(wide)))
    # Whole repeats hide the seam on wide parts; thin rods keep true scale instead.
    u *= max(1, round(u[-1] / TILE)) / u[-1] if u[-1] > TILE * .6 else 1 / TILE
    steps = rows if loop else rows - 1
    rise = [np.linalg.norm(R[(i + 1) % rows] - R[i], axis=1).mean() for i in range(steps)]
    v = np.concatenate(([0.], np.cumsum(rise))) / TILE
    if loop:
        v *= max(1, round(v[-1])) / v[-1]
    tris, uvs = [], []
    for i in range(steps):
        a, b = R[i], R[(i + 1) % rows]
        for j in range(n):
            k = (j + 1) % n
            q = [a[j], a[k], b[k], b[j]]
            t = [(u[j], v[i]), (u[j + 1], v[i]), (u[j + 1], v[i + 1]), (u[j], v[i + 1])]
            tris += [[q[0], q[1], q[2]], [q[0], q[2], q[3]]]
            uvs += [[t[0], t[1], t[2]], [t[0], t[2], t[3]]]
    if caps and not loop:
        for ring, flip in ((R[0], True), (R[-1], False)):
            if np.ptp(ring, axis=0).max() < 1e-6:
                continue
            c = ring.mean(axis=0)
            e = unit(ring[0] - c)
            nrm = sum(np.cross(ring[j] - c, ring[(j + 1) % n] - c) for j in range(n))
            f = np.cross(unit(nrm), e)
            flat = lambda p: ((p - c) @ e / TILE, (p - c) @ f / TILE)
            for j in range(1, n - 1):
                t = [ring[0], ring[j], ring[j + 1]]
                t = t[::-1] if flip else t
                tris.append(t)
                uvs.append([flat(p) for p in t])
    T, U = np.array(tris), np.array(uvs)
    if np.einsum('ij,ij->i', T[:, 0] - T[0, 0], np.cross(T[:, 1] - T[0, 0], T[:, 2] - T[0, 0])).sum() < 0:
        T, U = T[:, ::-1], U[:, ::-1]
    emit(owner, mat, T, U, crease)


def lathe(owner, mat, at, profile, n=28, axis=Z, loop=False, flute=None, hint=None, phase=0.):
    u, v, w = basis(axis, hint)
    widest = max(r for _, r in profile)
    if flute is None and widest < 27:       # spend facets where the silhouette needs them
        n = min(n, 2 * int(np.ceil((4.8 * widest ** .5 + 3) / 2)))
    ang = TAU * np.arange(n) / n + phase
    circle = np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * v
    rings = []
    for z, r in profile:
        rad = np.full(n, float(r)) if flute is None else r * flute(ang)
        rings.append(np.asarray(at) + w * z + circle * rad[:, None])
    skin(owner, mat, rings, loop)


def pin(owner, mat, a, b, r, n=14, bevel=.6):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = np.linalg.norm(b - a)
    e = min(bevel, r * .5, d * .3)
    lathe(owner, mat, a, [(0, r - e), (e, r), (d - e, r), (d, r - e)], n, b - a)


def ball(owner, mat, at, r, n=18, rows=10, squash=1., axis=Z):
    a = np.linspace(-np.pi / 2, np.pi / 2, rows + 1)
    lathe(owner, mat, at, [(r * squash * np.sin(t), max(0., r * np.cos(t))) for t in a], n, axis)


def sweep(owner, mat, pts, radius, n=8, loop=False, flat=1., hint=None):
    """Round or elliptical bar along a path, with a transported frame."""
    P = np.asarray(pts, float)
    m = len(P)
    rad = np.broadcast_to(np.asarray(radius, float), (m,))
    ref, rings = hint, []
    for i, p in enumerate(P):
        a = P[i - 1] if i or loop else p
        b = P[(i + 1) % m] if i < m - 1 or loop else p
        u, v, _ = basis(b - a, ref)
        ref = u
        ang = TAU * (np.arange(n) + .5) / n
        rings.append(p + rad[i] * (np.cos(ang)[:, None] * u + flat * np.sin(ang)[:, None] * v))
    skin(owner, mat, rings, loop)


def ring_bar(owner, mat, at, radius, thick, axis=Z, n=40, seg=7):
    u, v, w = basis(axis)
    a = TAU * np.arange(n) / n
    sweep(owner, mat, np.asarray(at) + radius * (np.cos(a)[:, None] * u + np.sin(a)[:, None] * v), thick, seg, True, hint=w)


def bezier(a, b, c, d, n=14):
    t = np.linspace(0, 1, n + 1)[:, None]
    a, b, c, d = map(lambda q: np.asarray(q, float), (a, b, c, d))
    return a * (1 - t) ** 3 + 3 * b * t * (1 - t) ** 2 + 3 * c * t * t * (1 - t) + d * t ** 3


def inset(loop, e):
    """Move a counter-clockwise loop inwards by e with mitred corners."""
    P = np.asarray(loop, float)
    a, b = P - np.roll(P, 1, axis=0), np.roll(P, -1, axis=0) - P
    na = np.stack((-a[:, 1], a[:, 0]), 1) / np.linalg.norm(a, axis=1)[:, None]
    nb = np.stack((-b[:, 1], b[:, 0]), 1) / np.linalg.norm(b, axis=1)[:, None]
    m = na + nb
    return P + e * 2 * m / np.maximum((m * m).sum(axis=1), .8)[:, None]


def plate(owner, mat, at, outline, thick, u=X, v=Z, holes=(), bevel=.8):
    """Flat stock cut to an outline, pierced and chamfered on both faces."""
    u, v = np.asarray(u, float), np.asarray(v, float)
    w = np.cross(u, v)
    ccw = lambda L: np.asarray(L, float) if sum(p[0] * q[1] - p[1] * q[0] for p, q in zip(L, list(L[1:]) + [L[0]])) > 0 else np.asarray(L, float)[::-1]
    loops = [ccw(outline)] + [ccw(h)[::-1] for h in holes]
    lift = lambda q, h: np.asarray(at) + q[:, :1] * u + q[:, 1:] * v + h * w
    t = thick / 2
    levels = [(-t, bevel), (-t + bevel, 0), (t - bevel, 0), (t, bevel)]
    tris, uvs = [], []
    for L in loops:
        arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.roll(L, -1, axis=0) - L, axis=1)))) / TILE
        R = [lift(inset(L, e), h) for h, e in levels]
        for i in range(3):
            g0, g1 = levels[i][0] / TILE, levels[i + 1][0] / TILE
            for j in range(len(L)):
                k = (j + 1) % len(L)
                tris += [[R[i][j], R[i][k], R[i + 1][k]], [R[i][j], R[i + 1][k], R[i + 1][j]]]
                uvs += [[(arc[j], g0), (arc[j + 1], g0), (arc[j + 1], g1)], [(arc[j], g0), (arc[j + 1], g1), (arc[j], g1)]]
    face = [inset(L, bevel) for L in loops]
    flat = np.concatenate(face)
    for tri in tessellate_polygon([[Vector((*p, 0)) for p in L] for L in face]):
        q = flat[list(tri)]
        d1, d2 = q[1] - q[0], q[2] - q[0]
        if d1[0] * d2[1] - d1[1] * d2[0] < 0:
            q = q[::-1]
        tris.append(lift(q, t)); uvs.append(q / TILE)
        tris.append(lift(q[::-1], -t)); uvs.append(q[::-1] / TILE)
    emit(owner, mat, tris, uvs, 32.)


def oblong(w, d, r=0., n=5, at=(0, 0)):
    if r <= 0:
        return np.array([(-w, -d), (w, -d), (w, d), (-w, d)]) / 2 + at
    out = []
    for cx, cy, a0 in ((w / 2 - r, d / 2 - r, 0), (r - w / 2, d / 2 - r, 1), (r - w / 2, r - d / 2, 2), (w / 2 - r, r - d / 2, 3)):
        for a in np.linspace(a0, a0 + 1, n) * TAU / 4:
            out.append((cx + r * np.cos(a), cy + r * np.sin(a)))
    return np.array(out) + at


def circle(r, n=20, at=(0, 0)):
    a = TAU * np.arange(n) / n
    return np.stack((r * np.cos(a), r * np.sin(a)), 1) + at


def hull(points):
    pts = sorted(map(tuple, np.round(np.concatenate(points), 5)))
    def half(seq):
        h = []
        for p in seq:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 1e-9:
                h.pop()
            h.append(p)
        return h[:-1]
    return np.array(half(pts) + half(pts[::-1]))


def block(owner, mat, at, size, bevel=1.):
    plate(owner, mat, at, oblong(size[0], size[1]), size[2], X, Y, bevel=bevel)


def moulding(owner, mat, w, d, r, profile):
    """Run a cornice profile (height, projection) round a rounded rectangle."""
    skin(owner, mat, [np.column_stack((oblong(w + 2 * e, d + 2 * e, r + e, 7), np.full(28, z))) for z, e in profile])


def nut(owner, mat, at, r, h, axis=Z):
    lathe(owner, mat, at, [(0, r), (h * .75, r), (h, r * .8)], 6, axis)
    lathe(owner, mat, np.asarray(at) + unit(axis) * h, [(-.2, r * .5), (h * .4, r * .45)], 6, axis)


def bevel_gear(owner, mat, apex, axis, teeth, r, along, width, turn, hint):
    """Straight bevel gear: the tooth ring is scaled towards the common apex."""
    u, v, w = basis(axis, hint)
    m = 2 * r / teeth
    slope = unit(vec(along, r))     # back-cone direction: (radial, axial)
    outline = []
    for i in range(teeth):
        for off, h in ((-.265, -1.2), (-.2, 0.), (-.075, .85), (.075, .85), (.2, 0.), (.265, -1.2)):
            outline.append((TAU * (i + off) / teeth + turn, h * m))
    def ring(k, shrink=0.):
        pts = []
        for a, h in outline:
            rad, ax = r + slope[0] * h, along - slope[1] * h
            rad -= shrink
            pts.append(np.asarray(apex) + k * (w * ax + rad * (np.cos(a) * u + np.sin(a) * v)))
        return pts
    k = 1 - width / np.hypot(r, along)
    hub = lambda k: np.tile(np.asarray(apex) + k * w * (along + slope[1] * 1.2 * m), (len(outline), 1))
    skin(owner, mat, [hub(1), ring(1), ring(k), hub(k)], crease=25.)   # centre fans keep the gaps open


# ---------------------------------------------------------------- linkage
def solve(phase):
    """Positions of every pin for one crank angle (radians, clockwise from the front)."""
    k = SHAFT + CRANK * vec(np.cos(phase), 0, -np.sin(phase))
    lo, hi = -.6, .6                                  # beam tilt, positive lifts the crank end
    gap = lambda q: np.linalg.norm(PIVOT + HALF * vec(np.cos(q), 0, np.sin(q)) - k) - ROD
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if gap(mid) < 0 else (lo, mid)
    q = (lo + hi) / 2
    arm = lambda d: PIVOT + d * vec(np.cos(q), 0, np.sin(q))
    head = arm(HALF)
    def slider(top, x, length):
        dx = x - top[0]
        return vec(x, top[1], top[2] - np.sqrt(length ** 2 - dx ** 2)), np.arcsin(dx / length)
    cross, swing = slider(arm(-HALF), -HALF, LINK)
    plunger, swing2 = slider(arm(PUMP_X), PUMP_X, PUMP_ROD)
    lean = np.arctan2(k[0] - head[0], head[2] - k[2])
    return dict(tilt=q, head=head, lean=lean, tail=arm(-HALF), cross=cross, swing=swing,
                stub=arm(PUMP_X), plunger=plunger, swing2=swing2)


REST = dict(tilt=0., head=PIVOT + HALF * X, tail=PIVOT - HALF * X, stub=PIVOT + PUMP_X * X)

# ---------------------------------------------------------------- materials
def linear(h):
    c = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    return [round(float(x), 5) for x in np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)]


# name: colour, metallic, roughness, texture, relief, extras
MATS = {
    'Walnut': ('8a4d2b', 0., .42, 'wood', .5, dict(coat=.45)),
    'Ebonised edge': ('2a2222', 0., .38, 'wood', .4, dict(coat=.5)),
    'Oxblood enamel': ('a3231f', 0., .34, 'paint', .35, dict(coat=.8)),
    'Bottle green enamel': ('1d5a43', 0., .36, 'paint', .35, dict(coat=.75)),
    'Cream lining': ('f3e3bd', 0., .42, 'paint', .3, dict(coat=.35)),
    'Polished brass': ('f0c063', .9, .27, 'metal', .3, {}),
    'Copper pipe': ('d98256', .9, .3, 'metal', .35, {}),
    'Bright steel': ('d5dae0', .88, .25, 'metal', .3, {}),
    'Blued steel': ('3a4d6b', .75, .33, 'metal', .35, {}),
    'Slate tile': ('3b444d', 0., .4, 'stone', .45, dict(coat=.25)),
    'Marble tile': ('e9e2d2', 0., .36, 'stone', .35, dict(coat=.3)),
    'Mortar': ('77706a', 0., .8, 'stone', .6, {}),
    'Cylinder glass': ('eef7f4', 0., .04, None, 0, dict(glass=.95)),
    'Fire': ('ff9a3c', 0., .5, None, 0, dict(glow=('ff7a1e', 3.6))),
}
WOOD, EDGE, RED, GREEN, CREAM, BRASS, COPPER, STEEL, BLUE, SLATE, MARBLE, MORTAR, GLASS, FIRE = MATS

# ---------------------------------------------------------------- the bed
F = node('Engine house bed', (0, 0, 0))
for sx in (-1, 1):
    for sy in (-1, 1):
        lathe(F, BRASS, (sx * 176, sy * 72, 0), [(0, 11), (1.5, 13), (5, 13.5), (8, 10), (10, 10)], 20)
moulding(F, EDGE, 392, 182, 12, [(6, 0), (7, 2.6), (10, 4), (12.5, 2.6), (13.5, 0)])
moulding(F, WOOD, 388, 178, 11, [(13, -1), (14, .5), (27, .5), (28, -1)])
moulding(F, EDGE, 392, 182, 12, [(27.5, 0), (28.5, 2.4), (31, 4.4), (34, 4.4), (35.6, 2.8), (36, 1)])
plate(F, BRASS, (0, 0, 36.8), oblong(383, 173, 9, 7), 3.2, X, Y, [oblong(372.6, 166.4, 2, 4)], bevel=.7)
moulding(F, MORTAR, 378, 168, 7, [(35, 0), (37, 0)])
for i in range(18):
    for j in range(8):
        q = oblong(19.9, 19.9) + (20.6 * (i - 8.5), 20.6 * (j - 3.5))
        lo, hi = np.column_stack((q, np.full(4, 36.9))), np.column_stack((inset(q, .7), np.full(4, DECK)))
        T = [[hi[0], hi[1], hi[2]], [hi[0], hi[2], hi[3]]]
        for a in range(4):
            b = (a + 1) % 4
            T += [[lo[a], lo[b], hi[b]], [lo[a], hi[b], hi[a]]]
        shift = np.array([.37 * i + .11 * j, .53 * j])      # vary the veining from tile to tile
        emit(F, MARBLE if (i + j) % 2 else SLATE, T, np.array(T)[:, :, :2] / TILE + shift, 20.)
# Inlaid diamonds and a blank maker's plate along the walnut frieze.
for sy in (-1, 1):
    for x in range(-168, 169, 24):
        if sy < 0 and abs(x) < 50:
            continue
        plate(F, BRASS, (x, sy * 89.6, 20.5), [(-7, 0), (0, -3.6), (7, 0), (0, 3.6)], 1.6, X, Z, bevel=.4)
plate(F, BRASS, (0, -90, 20.5), oblong(76, 11, 3), 2.4, X, Z, bevel=.6)
plate(F, GREEN, (0, -91.1, 20.5), oblong(70, 7, 1.6), 1.2, X, Z, bevel=.3)
for i in range(7):
    lathe(F, BRASS, (-24 + 8 * i, -91.4, 20.5), [(0, 1.7 if i != 3 else 2.8), (.9, 1.2 if i != 3 else 2.2)], 10, -Y)

# ---------------------------------------------------------------- columns and entablature
flute = lambda a: 1 - .14 * np.abs(np.sin(6 * a)) ** .7
for sx in (-1, 1):
    for s in (-1, 1):
        p = vec(sx * 30, Y0 + s * 28, 0)
        plate(F, EDGE, p + Z * (DECK + 2.5), oblong(23, 23), 5, X, Y, bevel=.8)
        lathe(F, BRASS, p, [(43, 9), (43.6, 10.4), (46, 10.4), (47, 8.6), (48.5, 8.8), (50, 9.6), (51.5, 8.2)], 24)
        lathe(F, GREEN, p, [(51, 7.7), (90, 7.6), (150, 7.1), (226, 6.2)], 36, flute=flute)
        lathe(F, BRASS, p, [(225, 6.3), (226, 7.4), (228, 7.4), (229, 6.5), (233, 7.2), (237, 10), (239, 10.4), (239.6, 9)], 24)
        plate(F, BRASS, p + Z * 241.2, oblong(23, 17), 4, X, Y, bevel=.8)
for s in (-1, 1):
    plate(F, GREEN, (-42, Y0 + s * 28, 249.4), oblong(196, 13), 9, X, Z, bevel=1.)
    for z in (244.6, 254.2):
        block(F, BRASS, (-42, Y0 + s * 28, z), (199, 11.5, 2.2), .6)
    for x in (-112, -84, -56, 0, 28 + 14):
        lathe(F, BRASS, (x, Y0 + s * 32.3, 249.4), [(0, 2.9), (.9, 2.6), (1.5, 1.4)], 12, Y * s)
    # Trunnion bearing, split and bolted.
    b = vec(0, Y0 + s * 28, 270)
    plate(F, GREEN, b, np.concatenate(([(-19, -15), (19, -15), (19, -9.5), (11, -8)], circle(10.5, 24)[1:12], [(-11, -8), (-19, -9.5)])), 9, X, Z, bevel=.8)
    lathe(F, BRASS, b - Y * 6, [(0, 6.3), (.8, 7.4), (11.2, 7.4), (12, 6.3)], 24, Y)
    for sx in (-1, 1):
        nut(F, STEEL, b + vec(sx * 15, 0, -10), 2.5, 3)
for x in (-30, 30):            # cross ties between the capitals, below the beam's sweep
    pin(F, BRASS, (x, Y0 - 24, 232), (x, Y0 + 24, 232), 2.2, 10)

# ---------------------------------------------------------------- firebox, cylinder and slide bars
c = vec(-HALF, Y0, 0)
octagon = lambda r: circle(r / np.cos(TAU / 16), 8) @ np.array([[np.cos(TAU / 16), np.sin(TAU / 16)], [-np.sin(TAU / 16), np.cos(TAU / 16)]])
def eight(mat, profile):
    skin(F, mat, [np.column_stack((octagon(r) + c[:2], np.full(8, z))) for z, r in profile], crease=30.)
eight(EDGE, [(38, 32), (41, 32), (42, 31)])
eight(GREEN, [(41, 28), (54.4, 28), (55, 27)])
eight(BRASS, [(54, 28), (55, 30), (57, 30), (58, 28.6)])
for i in range(8):
    a = TAU * i / 8
    d, t = vec(np.cos(a), np.sin(a), 0), vec(-np.sin(a), np.cos(a), 0)
    if i == 7:                 # the feed pipe enters this face
        lathe(F, BRASS, c + d * 27 + Z * 48.3, [(0, 7), (2, 7), (2.6, 5), (6, 5), (7, 4)], 18, d)
    else:
        plate(F, BRASS, c + d * 28 + Z * 48.3, oblong(15, 9, 2, 4), 1.8, t, Z, [oblong(11.4, 5.6, 1.2, 4)], bevel=.4)
        plate(F, FIRE, c + d * 27.9 + Z * 48.3, oblong(12, 6), .9, t, Z, bevel=.2)
        for k in (-2., 2.):
            pin(F, EDGE, c + d * 28.6 + t * k + Z * 45.3, c + d * 28.6 + t * k + Z * 51.3, .55, 4, .1)
def flange(z, h):
    ears = hull([circle(27, 40), circle(8, 16, (0, 28)), circle(8, 16, (0, -28))])
    plate(F, GREEN, c + Z * (z + h / 2), ears, h, X, Y, bevel=1.)
flange(57.6, 5.4)
flange(148, 7)
lathe(F, BRASS, c, [(62.6, 23), (63, 24.4), (65.4, 24.4), (66, 22)], 40)
lathe(F, BRASS, c, [(145, 22), (145.6, 24.4), (148, 24.4), (148.4, 23)], 40)
lathe(F, GLASS, c, [(63.4, 21.4), (147.6, 21.4), (147.6, 19), (63.4, 19)], 48, loop=True)
lathe(F, BRASS, c, [(154.6, 15), (155.6, 16.5), (158, 16.5), (159, 13), (160, 8.4), (165, 8.4), (166, 7), (166, 3.4), (160, 3.4)], 32)
for i in range(6):
    a = TAU * (i + .5) / 6
    p = c + 24.6 * vec(np.sin(a), np.cos(a), 0)
    p = c + vec(23.6 * np.cos(TAU * i / 6), 23.6 * np.sin(TAU * i / 6), 0)
    pin(F, STEEL, p + Z * 62, p + Z * 150, 1.25, 8, .1)
    nut(F, BRASS, p + Z * 155, 2.9, 2.8)
for s in (-1, 1):
    p = c + Y * s * 28
    pin(F, STEEL, p + Z * 154, p + Z * 257, 3., 16)
    lathe(F, BRASS, p, [(154.6, 5.6), (156, 5.6), (158, 4.6), (161, 4.2), (161.6, 3)], 18)
    lathe(F, BRASS, p, [(255, 5.4), (257, 5.4), (258, 3.8), (260, 3.4), (262, 4.6), (265, 4.8), (268, 3), (270, 0)], 18)
# Feed pump with copper delivery pipe to the firebox jacket.
q = vec(PUMP_X, Y0 - 11, 0)
lathe(F, EDGE, q, [(38, 14), (41, 14), (42, 13)], 28)
lathe(F, GREEN, q, [(41, 10), (44, 9), (118, 9), (120, 10)], 28)
for z in (52, 84):
    lathe(F, BRASS, q, [(z, 8.8), (z + .6, 9.9), (z + 2.6, 9.9), (z + 3.2, 8.8)], 28)
lathe(F, BRASS, q, [(118, 10), (119, 12), (122.6, 12), (124, 8), (128, 7), (132, 7), (133, 5.8), (133, 4.2), (125, 4.2)], 28)
for i in range(5):
    nut(F, STEEL, q + vec(9.9 * np.cos(TAU * i / 5), 9.9 * np.sin(TAU * i / 5), 122.2), 1.5, 1.8)
p = q + vec(0, -8, 66)
lathe(F, BRASS, p, [(0, 4.6), (4, 4.6), (4.6, 5.6), (6.6, 5.6), (7.2, 4)], 16, -Y)
sweep(F, COPPER, np.concatenate((bezier(p - Y * 5, p - Y * 17, p - Y * 19 - Z * 2, p + vec(0, -19, -14), 8),
      bezier(p + vec(0, -19, -15), p + vec(0, -19, -19.5), p + vec(-8, -19, -17.7), c + vec(27, -27, 48.3), 9), [c + vec(20, -20, 48.3)])), 2.6, 10)

# ---------------------------------------------------------------- crankshaft pedestals and governor footstep
for y in (Y0 + 21, Y0 + 64):
    b = vec(SHAFT[0], y, 0)
    plate(F, EDGE, b + Z * (DECK + 2.4), oblong(62, 15), 4.8, X, Y, bevel=.8)
    body = np.concatenate(([(-26, 42), (26, 42), (22, 50)], [(13.5 * np.cos(a), 112 + 13.5 * np.sin(a)) for a in np.linspace(-.2, np.pi + .2, 18)], [(-22, 50)]))
    arch = np.concatenate(([(12, 51), (7.2, 83)], [(7. * np.cos(a), 85 + 7 * np.sin(a)) for a in np.linspace(.3, np.pi - .3, 9)], [(-7.2, 83), (-12, 51)]))
    plate(F, GREEN, b, body, 8, X, Z, [arch], bevel=.8)
    lathe(F, BRASS, b + vec(0, -5, 112), [(0, 7), (.8, 8.6), (9.2, 8.6), (10, 7)], 24, Y)
    lathe(F, BRASS, b + Z * 125, [(0, 3), (1.5, 3), (2, 2), (4, 2), (5, 3.3), (8, 3.3), (9, 1.6), (9.4, 0)], 14)
    for s in (-1, 1):
        nut(F, STEEL, b + vec(s * 27.6, 0, 42.6), 2.4, 2.8)
g = vec(GOV[0], GOV[1], 0)
lathe(F, EDGE, g, [(38, 15), (41, 15), (42, 14)], 28)
lathe(F, GREEN, g, [(41, 11), (44, 8), (60, 5.6), (74, 5.6), (76, 7)], 24)
lathe(F, BRASS, g, [(75, 7), (76, 8), (79, 8), (80, 6), (82, 5), (82, 3)], 24)

# ---------------------------------------------------------------- pressure gauge on a bracket post
G = vec(20, -74, 98)
lathe(F, EDGE, G - Z * 60, [(0, 11), (3, 11), (4, 10)], 24)
lathe(F, BRASS, G - Z * 60, [(3, 7), (5, 4), (8, 3), (42, 2.6), (44, 4.4), (47, 4.4), (48, 2.6)], 18)
lathe(F, BRASS, G, [(-6, 11), (-5, 15), (3, 16), (5, 16), (5.4, 14), (3.6, 13.4)], 40, -Y)
lathe(F, CREAM, G, [(2.4, 13.8), (3.7, 13.8)], 40, -Y)
for i in range(11):
    a = np.radians(225 - 27 * i)
    d = vec(np.cos(a), 0, np.sin(a))
    L = 3.4 if i % 5 == 0 else 2.
    plate(F, RED if i > 8 else BLUE, G - Y * 3.8 + d * (12.4 - L / 2), oblong(L, .9), .5, d, np.cross(d, Y) * -1, bevel=.1)
needle = node('Gauge needle', G)
plate(needle, RED, G - Y * 4.6, [(-4, -1.1), (0, -1.5), (11, -.25), (11, .25), (0, 1.5), (-4, 1.1)], .6, X, Z, bevel=.12)
lathe(needle, BRASS, G - Y * 3.8, [(0, 1.8), (1.6, 1.8), (2.1, 1.1)], 14, -Y)

# ---------------------------------------------------------------- walking beam
beam = node('Walking beam', PIVOT)
xs = np.linspace(-HALF, HALF, 25)
depth = 6.5 + 14.5 * (1 - (np.abs(xs) / HALF) ** 1.7)
edge = np.concatenate((np.stack((xs, -depth), 1), [(HALF + 5, -4.4), (HALF + 6.5, 0), (HALF + 5, 4.4)],
                       np.stack((xs, depth), 1)[::-1], [(-HALF - 5, 4.4), (-HALF - 6.5, 0), (-HALF - 5, -4.4)]))
def window(x0, x1, gap=5.6):
    t = np.linspace(x0, x1, 9)
    h = np.interp(np.abs(t), np.abs(xs[12:]), depth[12:]) - gap
    e = np.array([.55, .85, 1, 1, 1, 1, 1, .85, .55])
    return np.concatenate((np.stack((t, -h * e), 1), np.stack((t, h * e), 1)[::-1]))
plate(beam, RED, PIVOT, edge, 6, X, Z, [window(13, 50), window(58, 98), window(-50, -13), window(-101, -78)], bevel=.7)
sweep(beam, RED, PIVOT + np.column_stack((edge[:, 0], np.zeros(len(edge)), edge[:, 1])), 4.6, 8, True, .62, hint=Y)
for s in (-1, 1):            # painted lining just inside the flange
    line = inset(edge, 5.)
    sweep(beam, CREAM, PIVOT + np.column_stack((line[:, 0], np.full(len(line), s * 2.95), line[:, 1])), .66, 4, True, hint=Y)
lathe(beam, BRASS, PIVOT - Y * 9, [(0, 9), (1, 11), (17, 11), (18, 9)], 28, Y)
pin(beam, STEEL, PIVOT - Y * 37, PIVOT + Y * 37, 4.6, 20)
for x, half in ((HALF, 14.5), (-HALF, 14.5), (PUMP_X, 15.5)):
    r = 6 if x != PUMP_X else 5
    lathe(beam, BRASS, PIVOT + X * x - Y * 6.4, [(0, r), (.8, r + 1), (12, r + 1), (12.8, r)], 22, Y)
    pin(beam, STEEL, PIVOT + X * x - Y * half, PIVOT + X * x + Y * (half if x != PUMP_X else 8), 2.8, 14)

# ---------------------------------------------------------------- crosshead, piston and pump plunger
def eye(owner, mat, at, r, w, n=20):
    lathe(owner, mat, np.asarray(at) - Y * w / 2, [(0, r - .7), (.7, r), (w - .7, r), (w, r - .7)], n, Y)
links = node('Beam links', REST['tail'])
for s in (-1, 1):
    a = REST['tail'] + Y * s * 10
    for z in (0, -LINK):
        eye(links, BRASS, a + Z * z, 6, 5)
    sweep(links, STEEL, [a - Z * 5, a - Z * 14, a - Z * 32, a - Z * 50, a - Z * (LINK - 5)], [2.6, 2.7, 3.5, 2.7, 2.6], 10)
cross = node('Crosshead and piston', REST['tail'] - Z * LINK)
o = nodes[cross]['at']
pin(cross, STEEL, o - Y * 27, o + Y * 27, 3.2, 16)
lathe(cross, BRASS, o, [(-9, 4), (-8, 6), (5, 6), (7, 4.6), (7.6, 3)], 20)
for s in (-1, 1):
    lathe(cross, BRASS, o + Y * s * 28, [(-6, 5), (-5, 5.8), (5, 5.8), (6, 5), (6, 3.15), (-6, 3.15)], 20, loop=True)
pin(cross, STEEL, o - Z * (PISTON - 2), o - Z * 6, 3., 16)
lathe(cross, RED, o - Z * PISTON, [(-6, 16.4), (-5.2, 18), (5.2, 18), (6, 16.4)], 40)
for z in (-3, 2):
    lathe(cross, STEEL, o - Z * PISTON, [(z - .8, 18), (z - .6, 18.6), (z + .6, 18.6), (z + .8, 18)], 40)
nut(cross, BRASS, o - Z * (PISTON - 6), 5, 3.4)
pump = node('Pump link', REST['stub'])
a = REST['stub'] - Y * 11
for z in (0, -PUMP_ROD):
    eye(pump, BRASS, a + Z * z, 5, 5)
sweep(pump, STEEL, [a - Z * 4, a - Z * 42, a - Z * (PUMP_ROD - 4)], [2., 2.6, 2.], 10)
plunge = node('Pump plunger', REST['stub'] - Z * PUMP_ROD)
o = nodes[plunge]['at'] - Y * 11
for s in (-1, 1):
    plate(plunge, BRASS, o + Y * s * 4.4 - Z * 3, hull([circle(4.6, 16, (0, 3)), [(-4, -9), (4, -9)]]), 2.8, X, Z, bevel=.4)
pin(plunge, STEEL, o - Y * 7.4, o + Y * 7.4, 2.2, 12)
lathe(plunge, BRASS, o - Z * 15.5, [(0, 5), (1, 6), (4.6, 6), (5.4, 5)], 20)
pin(plunge, STEEL, o - Z * 101, o - Z * 14, 4., 18)

# ---------------------------------------------------------------- connecting rod, forked over the beam
rod = node('Connecting rod', REST['head'])
h = REST['head']
for s in (-1, 1):
    eye(rod, BRASS, h + Y * s * 10, 6.4, 5)
    sweep(rod, STEEL, np.concatenate(([h + vec(0, s * 10, -5)], bezier(h + vec(0, s * 10, -14), h + vec(0, s * 10, -30), h + vec(0, s * 2, -28), h + vec(0, 0, -44), 9))), np.r_[2.8, np.linspace(2.9, 3.4, 10)], 10)
lathe(rod, BRASS, h - Z * 50, [(0, 4), (1, 5.4), (7, 5.4), (8, 4)], 20)
lathe(rod, STEEL, h, [(-48, 3.6), (-90, 5.), (-126, 4.), (-148, 3.6)], 18)
lathe(rod, BRASS, h - Z * (ROD - 8), [(0, 6), (.8, 7), (4, 7), (5, 4.4)], 20)
eye(rod, BRASS, h - Z * ROD, 9.6, 9, 28)
for s in (-1, 1):
    pin(rod, STEEL, h + vec(s * 7.4, 0, -ROD - 8), h + vec(s * 7.4, 0, -ROD + 9), 1.7, 10)

# ---------------------------------------------------------------- crankshaft, flywheel and bevel wheel
shaft = node('Crankshaft and flywheel', SHAFT)
o = SHAFT
pin(shaft, STEEL, o + Y * 8, o + Y * 87.6, 5., 20)
plate(shaft, STEEL, o + Y * 10.4, hull([circle(12, 24), circle(8, 18, (CRANK, 0))]), 6, X, Z, bevel=.8)
fan = [(-29 * np.cos(a), 29 * np.sin(a)) for a in np.linspace(-.95, .95, 15)]
plate(shaft, STEEL, o + Y * 10.4, np.array(fan + [(-3, 9), (-3, -9)]), 5, X, Z, bevel=.8)
pin(shaft, STEEL, o + vec(CRANK, -8.6, 0), o + vec(CRANK, 12, 0), 4.6, 18)
lathe(shaft, BRASS, o + vec(CRANK, -5.2, 0), [(0, 6), (-1.4, 6), (-2.2, 5)], 20, Y)
hubc = o + Y * 43
lathe(shaft, RED, hubc, [(-14, 9), (-13, 11), (-7, 12), (-5, 15), (5, 15), (7, 12), (13, 11), (14, 9)], 30, Y)
for s in (-1, 1):
    lathe(shaft, BRASS, hubc + Y * s * 13.4, [(0, 8.6), (1.2, 8.6), (1.8, 7.6)], 24, Y * s)
lathe(shaft, RED, hubc, [(-9, 58), (-9, 66.5), (-7.6, 68), (7.6, 68), (9, 66.5), (9, 58), (7, 56.5), (-7, 56.5)], 64, Y, loop=True)
lathe(shaft, STEEL, hubc, [(-7.8, 67), (-6.6, 69.6), (0, 70), (6.6, 69.6), (7.8, 67)], 64, Y, loop=True)
for s in (-1, 1):
    ring_bar(shaft, CREAM, hubc + Y * s * 9, 62.4, .8, Y, 64, 4)
for i in range(6):
    a = TAU * i / 6
    d, t = vec(np.cos(a), 0, -np.sin(a)), vec(np.sin(a), 0, np.cos(a))
    path = [hubc + d * r + t * (5.2 * np.sin(TAU * (r - 13) / 45)) for r in np.linspace(12, 58, 13)]
    sweep(shaft, RED, path, np.linspace(5.6, 3.7, 13), 10, flat=.62, hint=Y)
apex = vec(GOV[0], GOV[1], SHAFT[2])
bevel_gear(shaft, BRASS, apex, -Y, 24, 19.2, 9.6, 7, 0., Z)
lathe(shaft, BRASS, apex, [(6.6, 6), (7.4, 12), (12, 13), (16, 8), (17, 7)], 24, -Y)

# ---------------------------------------------------------------- flyball governor
spin = node('Governor spindle', GOV)
pin(spin, STEEL, g + Z * 80, g + Z * (GOV[2] + 6), 3., 16)
# Half a tooth of phase so a gap of the pinion faces the wheel's leading tooth.
bevel_gear(spin, STEEL, apex, Z, 12, 9.6, 19.2, 7, TAU / 24, -Y)
lathe(spin, BRASS, apex, [(17.5, 5), (20, 7.4), (25, 5.4), (30, 5.4), (31, 4)], 22)
plate(spin, BRASS, GOV, oblong(17, 8, 2.4), 7, X, Z, bevel=.7)
lathe(spin, BRASS, GOV, [(3, 5), (5, 5), (7, 3), (9, 2.4), (11, 4.4), (14.5, 5.2), (18, 3.6), (20, 1), (20.5, 0)], 20)
sleeve = node('Governor sleeve', GOV, spin)
lathe(sleeve, BRASS, GOV, [(-7, 6.4), (-6, 7.4), (-4, 7.4), (-3.2, 5.6), (-.4, 5.6), (.4, 7.4), (2, 7.4), (3, 6.4), (3, 3.15), (-7, 3.15)], 24, loop=True)
plate(sleeve, BRASS, GOV, oblong(16, 5, 1.6), 5, X, Z, bevel=.5)
arms, stays = [], []
for s in (-1, 1):
    a = GOV + X * s * 5
    n1 = node('Fly ball arm ' + ('A' if s > 0 else 'B'), a, spin); arms.append((n1, s))
    for y in (-5.6, 5.6):
        eye(n1, STEEL, a + Y * y, 2.6, 2.2, 12)
        sweep(n1, STEEL, [a + vec(0, y, -2), a + vec(0, y, -HINGE + 2), a + vec(0, y * .25, -ARM + 6)], 1.3, 8)
    pin(n1, BRASS, a - Y * 7.6, a + Y * 7.6, 1.3, 10)
    pin(n1, BRASS, a + vec(0, -7, -HINGE), a + vec(0, 7, -HINGE), 1.3, 10)
    ball(n1, RED, a - Z * ARM, 8.6, 20, 12)
    ring_bar(n1, BRASS, a - Z * ARM, 8.5, .8, Z, 22, 5)
    lathe(n1, BRASS, a - Z * ARM, [(-10.6, 0), (-10, 1.8), (-7.6, 2.6)], 12)
    n2 = node('Governor stay ' + ('A' if s > 0 else 'B'), a - Z * HINGE, spin); stays.append((n2, s))
    b = nodes[n2]['at']
    for y in (-3.6, 3.6):
        eye(n2, STEEL, b + Y * y, 2.2, 1.7, 12)
        eye(n2, STEEL, b + vec(0, y, -HINGE), 2.2, 1.7, 12)
        sweep(n2, STEEL, [b + vec(0, y, -1.6), b + vec(0, y, -HINGE + 1.6)], 1.1, 8)
    pin(n2, BRASS, b + vec(0, -5.4, -HINGE), b + vec(0, 5.4, -HINGE), 1.2, 10)

# ---------------------------------------------------------------- motion
qy = lambda a: vec(0, np.sin(a / 2), 0, np.cos(a / 2))   # rotation about model Y
qz = lambda a: vec(0, 0, np.sin(a / 2), np.cos(a / 2))


def pose(t):
    """Local transforms at loop position t in [0,1): two turns with a gentle surge."""
    phase = 2 * TAU * t + .45 * np.sin(TAU * t) + .5
    speed = np.cos(TAU * t - .35)                         # governor lags the surge slightly
    k = solve(phase)
    out = {
        beam: (PIVOT, qy(-k['tilt'])),
        rod: (k['head'], qy(-k['lean'])),
        links: (k['tail'], qy(-k['swing'])),
        cross: (k['cross'], None),
        pump: (k['stub'], qy(-k['swing2'])),
        plunge: (k['plunger'], None),
        shaft: (SHAFT, qy(phase)),
        spin: (GOV, qz(2 * phase)),
        needle: (G, qy(-np.radians(72 - 26 * speed))),
    }
    al = np.radians(41 + 9 * speed)
    out[sleeve] = (-Z * 2 * HINGE * np.cos(al), None)
    for n, s in arms:
        out[n] = (X * s * 5, qy(-s * al))
    for n, s in stays:
        out[n] = (vec(s * (5 + HINGE * np.sin(al)), 0, -HINGE * np.cos(al)), qy(s * al))
    return out


def rotate(q, v):
    if q is None:
        return v
    return v + 2 * np.cross(q[:3], np.cross(q[:3], v) + q[3] * v)


def world(name, pts, p):
    while name:
        at, q = p.get(name, (nodes[name]['at'], None))
        pts = rotate(q, pts) + at
        name = nodes[name]['parent']
    return pts


# ---------------------------------------------------------------- surface maps
def png(a):
    a = np.clip(np.round(a), 0, 255).astype('u1')
    chunk = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    raw = b''.join(b'\1' + np.diff(np.vstack((np.zeros((1, 3), 'u1'), r)).astype('i2'), axis=0).astype('u1').tobytes() for r in a)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', a.shape[1], a.shape[0], 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')


def surface(kind, n=256):
    """Seamless maps built from band-limited noise in the frequency domain."""
    rng = np.random.default_rng(1712 + sum(map(ord, kind)))
    fy, fx = np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n, indexing='ij')
    def noise(cu, cv):
        s = np.fft.fft2(rng.normal(size=(n, n))) * np.exp(-(fx / cu) ** 2 - (fy / cv) ** 2)
        s[0, 0] = 0
        z = np.fft.ifft2(s).real
        return z / z.std()
    v, u = np.mgrid[:n, :n] / n
    cloud, fine = noise(4, 4), noise(60, 60)
    if kind == 'wood':       # grain runs along u, the long way round every moulding
        rings = np.sin(TAU * (7 * v + .28 * noise(1.6, 3)))
        pores = np.clip(noise(5, 90) - 1.1, 0, 2)
        tone, rough, height = 205 + 20 * rings + 7 * cloud - 26 * pores, .1 * rings + .22 * pores, .25 * rings - .8 * pores
    elif kind == 'paint':    # brushed coach enamel: slow orange-peel and soft wear
        peel = noise(26, 26)
        tone, rough, height = 236 + 6 * cloud + 2 * peel, .09 * cloud + .05 * peel, .35 * peel
    elif kind == 'metal':    # polishing lines with a breath of tarnish
        lines = noise(3, 110)
        stain = np.clip(cloud - .6, 0, 2)
        tone, rough, height = 238 + 2 * lines - 14 * stain, .05 * lines + .18 * stain + .05 * cloud, .08 * lines
    else:                    # stone: folded veins over a mottled ground
        vein = np.exp(-(np.abs(noise(5, 5) + .25 * noise(16, 16)) / .09) ** 1.2)
        tone, rough, height = 226 + 9 * cloud + 4 * fine - 40 * vein, .08 * cloud + .14 * vein + .03 * fine, .16 * fine - .5 * vein
    dx, dy = np.roll(height, 1, 1) - np.roll(height, -1, 1), np.roll(height, 1, 0) - np.roll(height, -1, 0)
    nrm = np.stack((dx, -dy, np.full_like(dx, 2.2)), -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    one = np.ones_like(tone)
    return dict(tint=np.stack((tone, tone, tone), -1) // 2 * 2,
                orm=np.stack((255 * one, 205 * (1 + rough), 255 * one), -1) // 3 * 3,
                normal=np.round((nrm * .5 + .5) * 127) * 2 + 1)


# ---------------------------------------------------------------- occlusion and export
def main():
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    path = Path(args[0] if args else Path(__file__).with_name('part.gltf')).resolve()
    rest = pose(0)
    merged = {k: [np.concatenate(z) for z in zip(*v)] for k, v in batches.items()}
    # Batches are in world space at assembly; move them into their own node first.
    for (owner, mat), m in merged.items():
        m[0] = m[0] - nodes[owner]['at']
    soup = [world(o, m[0], rest) for (o, mat), m in merged.items() if mat != GLASS]
    soup = np.concatenate(soup)
    tree = BVHTree.FromPolygons(soup.tolist(), np.arange(len(soup)).reshape(-1, 3).tolist())
    k = np.arange(40) + .5
    dome = np.stack((np.sqrt(k / 40) * np.cos(k * 2.39996), np.sqrt(k / 40) * np.sin(k * 2.39996), np.sqrt(1 - k / 40)), 1)

    doc = dict(asset=dict(version='2.0', generator='House Beam Engine build.py'), scene=0, scenes=[dict(name='House Beam Engine')],
               nodes=[], meshes=[], materials=[], accessors=[], bufferViews=[], images=[], textures=[], samplers=[dict(magFilter=9729, minFilter=9987)])
    blob = bytearray()
    def accessor(arr, ctype, kind, target=None, bounds=False, norm=False):
        while len(blob) % 4:
            blob.append(0)
        raw = arr.tobytes()
        view = dict(buffer=0, byteOffset=len(blob), byteLength=len(raw))
        if target:
            view['target'] = target
        blob.extend(raw)
        doc['bufferViews'].append(view)
        acc = dict(bufferView=len(doc['bufferViews']) - 1, componentType=ctype, count=len(arr), type=kind)
        if norm:
            acc['normalized'] = True
        if bounds:
            acc.update(min=np.atleast_1d(arr.min(axis=0)).tolist(), max=np.atleast_1d(arr.max(axis=0)).tolist())
        doc['accessors'].append(acc)
        return len(doc['accessors']) - 1

    sets = {}
    for kind in ('wood', 'paint', 'metal', 'stone'):
        sets[kind] = {}
        for label, a in surface(kind).items():
            doc['images'].append(dict(name=f'{kind} {label}', mimeType='image/png', uri='data:image/png;base64,' + base64.b64encode(png(a)).decode()))
            doc['textures'].append(dict(source=len(doc['images']) - 1, sampler=0))
            sets[kind][label] = dict(index=len(doc['textures']) - 1)
    used = {'KHR_lights_punctual'}
    for name, (colour, metal, rough, kind, relief, extra) in MATS.items():
        pbr = dict(baseColorFactor=[*linear(colour), 1.], metallicFactor=metal, roughnessFactor=min(1., rough * 1.24) if kind else rough)
        m = dict(name=name, pbrMetallicRoughness=pbr)
        if kind:
            pbr.update(baseColorTexture=sets[kind]['tint'], metallicRoughnessTexture=sets[kind]['orm'])
            m['normalTexture'] = dict(**sets[kind]['normal'], scale=relief)
        ext = {}
        if 'coat' in extra:
            ext['KHR_materials_clearcoat'] = dict(clearcoatFactor=extra['coat'], clearcoatRoughnessFactor=.12)
        if 'glass' in extra:
            ext['KHR_materials_transmission'] = dict(transmissionFactor=extra['glass'])
            ext['KHR_materials_ior'] = dict(ior=1.47)
        if 'glow' in extra:
            m['emissiveFactor'] = linear(extra['glow'][0])
            ext['KHR_materials_emissive_strength'] = dict(emissiveStrength=extra['glow'][1])
        if ext:
            m['extensions'] = ext
            used.update(ext)
        doc['materials'].append(m)
    doc['extensionsUsed'] = sorted(used)

    yup = lambda a: np.stack((a[..., 0], a[..., 2], -a[..., 1]), -1)
    quat = lambda q: np.array([q[0], q[2], -q[1], q[3]])
    names, index, total = list(nodes), {n: i for i, n in enumerate(nodes)}, 0
    for name in names:
        at, q = rest.get(name, (nodes[name]['at'], None))
        nd = dict(name=name, translation=[round(float(x), 7) for x in yup(at) / 1000])
        if q is not None:
            nd['rotation'] = [float(x) for x in quat(q)]
        prims = []
        for (owner, mat), (P, N, UV) in merged.items():
            if owner != name:
                continue
            key = np.concatenate((np.round(P, 3), np.round(N, 2) * 10, np.round(UV, 4) * 10), 1)
            _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
            p, n, uv = P[first], N[first], UV[first]
            wp = world(name, p, rest)
            wn = world(name, p + n, rest) - wp
            shade = np.ones(len(p))
            if mat not in (GLASS, FIRE):
                for i in range(len(p)):
                    a, b, c_ = basis(wn[i])
                    rays = dome @ np.stack((a, b, c_))
                    start = Vector(wp[i] + wn[i] * .12)
                    open_ = 0.
                    for r in rays:
                        d = tree.ray_cast(start, Vector(r), 45.)[3]
                        open_ += 1. if d is None else (d / 45.) ** .7
                    shade[i] = .42 + .58 * (open_ / len(rays)) ** .8
            rgba = np.repeat((np.clip(shade, 0, 1) * 255).round().astype('u1')[:, None], 4, 1)
            rgba[:, 3] = 255
            attrs = dict(POSITION=accessor(yup(p / 1000).astype('<f4'), 5126, 'VEC3', 34962, True),
                         NORMAL=accessor(yup(n).astype('<f4'), 5126, 'VEC3', 34962),
                         TEXCOORD_0=accessor(uv.astype('<f4'), 5126, 'VEC2', 34962),
                         COLOR_0=accessor(rgba, 5121, 'VEC4', 34962, norm=True))
            total += len(inv) // 3
            prims.append(dict(attributes=attrs, indices=accessor(inv.reshape(-1).astype('<u2' if len(p) < 65535 else '<u4'), 5123 if len(p) < 65535 else 5125, 'SCALAR', 34963), material=list(MATS).index(mat)))
        doc['meshes'].append(dict(name=name, primitives=prims))
        nd['mesh'] = len(doc['meshes']) - 1
        doc['nodes'].append(nd)
    roots = []
    for name in names:
        p = nodes[name]['parent']
        doc['nodes'][index[p]].setdefault('children', []).append(index[name]) if p else roots.append(index[name])

    # One synchronized eight-second take, sampled per frame from the solver.
    poses = [pose((f % FRAMES) / FRAMES) for f in range(FRAMES + 1)]
    clock = accessor((np.arange(FRAMES + 1) / FPS).astype('<f4'), 5126, 'SCALAR', bounds=True)
    take = dict(name='Steady running, eight-second loop', samplers=[], channels=[])
    fixed = {beam, shaft, spin, needle, *(n for n, _ in arms)}
    for name in rest:
        tracks = []
        if name not in fixed:
            tracks.append(('translation', 'VEC3', np.array([yup(p[name][0]) / 1000 for p in poses])))
        if rest[name][1] is not None:
            q = np.array([quat(p[name][1]) for p in poses])
            for i in range(1, len(q)):
                if q[i] @ q[i - 1] < 0:
                    q[i] = -q[i]
            tracks.append(('rotation', 'VEC4', q))
        for what, kind, data in tracks:
            take['samplers'].append(dict(input=clock, output=accessor(data.astype('<f4'), 5126, kind), interpolation='LINEAR'))
            take['channels'].append(dict(sampler=len(take['samplers']) - 1, target=dict(node=index[name], path=what)))
    doc['animations'] = [take]

    doc['extensions'] = dict(KHR_lights_punctual=dict(lights=[dict(name='Firebox', type='point', color=linear('ff8a3a'), intensity=.2, range=.6)]))
    roots.append(len(doc['nodes']))
    doc['nodes'].append(dict(name='Firebox light', translation=(yup(c + vec(0, -46, 50)) / 1000).tolist(), extensions=dict(KHR_lights_punctual=dict(light=0))))
    eye_, aim = vec(330, -900, 400), vec(0, 0, 146)
    back = unit(yup(eye_ - aim))
    right = unit(np.cross(Y, back))
    M = np.stack((right, np.cross(back, right), back), 1)
    w = np.sqrt(1 + np.trace(M)) / 2
    cq = [(M[2, 1] - M[1, 2]) / (4 * w), (M[0, 2] - M[2, 0]) / (4 * w), (M[1, 0] - M[0, 1]) / (4 * w), w]
    doc['cameras'] = [dict(name='Exhibition view', type='perspective', perspective=dict(aspectRatio=4 / 3, yfov=.42, znear=.01, zfar=10.))]
    roots.append(len(doc['nodes']))
    doc['nodes'].append(dict(name='Exhibition view', camera=0, translation=(yup(eye_) / 1000).tolist(), rotation=[float(x) for x in cq]))
    doc['scenes'][0]['nodes'] = roots
    doc['buffers'] = [dict(byteLength=len(blob), uri='data:application/octet-stream;base64,' + base64.b64encode(bytes(blob)).decode())]
    path.write_text(json.dumps(doc, separators=(',', ':')) + '\n', encoding='utf-8')
    print('triangles', total, 'bytes', path.stat().st_size)


if __name__ == '__main__':
    main()
