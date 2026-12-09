"""Render Cycles 5.3.0 JPEG thumbnails into shots/parts/<id>.jpg for animated-shader."""
import pathlib
import sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not argv:
    raise SystemExit("Usage: blender -b --factory-startup -noaudio --python tools/render_thumbs.py -- [--all | <part.gltf> <out.jpg>]")


def render_one(gltf_path: pathlib.Path, out_path: pathlib.Path, samples: int = 48) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))

    bone_shapes = {
        pb.custom_shape
        for o in scene.objects
        if o.type == "ARMATURE" and o.pose
        for pb in o.pose.bones
        if pb.custom_shape is not None
    }
    meshes = [
        o for o in scene.objects
        if o.type == "MESH"
        and o not in bone_shapes
        and not o.hide_render
        and not any(c.name == "glTF_not_exported" or c.hide_render for c in o.users_collection)
    ]
    if not meshes:
        raise RuntimeError(f"No meshes found in {gltf_path}")

    if bpy.data.actions:
        f_starts = [float(a.frame_range[0]) for a in bpy.data.actions if a.frame_range[1] > a.frame_range[0]]
        f_ends = [float(a.frame_range[1]) for a in bpy.data.actions if a.frame_range[1] > a.frame_range[0]]
        if f_starts and f_ends:
            apex_frame = int(round((min(f_starts) + max(f_ends)) * 0.5))
            scene.frame_set(apex_frame)
            bpy.context.view_layer.update()

    depsgraph = bpy.context.evaluated_depsgraph_get()
    xs, ys, zs = [], [], []
    for o in meshes:
        eval_o = o.evaluated_get(depsgraph)
        for c in eval_o.bound_box:
            w = eval_o.matrix_world @ Vector(c)
            xs.append(w.x)
            ys.append(w.y)
            zs.append(w.z)
    cx, cy = 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))
    minz, maxz = min(zs), max(zs)
    cz = minz + (maxz - minz) * 0.50
    span = max(max(xs) - min(xs), max(ys) - min(ys), maxz - minz, 0.1)

    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.025
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 8
    scene.cycles.diffuse_bounces = 3
    scene.cycles.glossy_bounces = 4
    scene.cycles.transmission_bounces = 6
    scene.cycles.transparent_max_bounces = 8
    scene.cycles.volume_bounces = 2
    scene.render.resolution_x = 960
    scene.render.resolution_y = 720
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 90

    vt_items = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in vt_items else "Filmic"
    try:
        scene.view_settings.look = "AgX - High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.15

    world = bpy.data.worlds.new("ThumbWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.024, 0.029, 0.038, 1.0)
    bg.inputs[1].default_value = 0.45

    bpy.ops.mesh.primitive_plane_add(size=span * 12.0, location=(cx, cy, minz - 0.0005))
    floor = bpy.context.active_object
    fmat = bpy.data.materials.new("StudioFloorMat")
    fmat.use_nodes = True
    fbsdf = fmat.node_tree.nodes["Principled BSDF"]
    fbsdf.inputs["Base Color"].default_value = (0.032, 0.036, 0.044, 1.0)
    fbsdf.inputs["Roughness"].default_value = 0.72
    floor.data.materials.append(fmat)

    def add_area(name, loc, energy, color, size):
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.color = color
        ld.size = size
        lo = bpy.data.objects.new(name=name, object_data=ld)
        lo.location = Vector(loc)
        lo.rotation_euler = (Vector((cx, cy, cz)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(lo)

    scale = max(span, 0.4) ** 2
    add_area("Key", (cx + span * 1.6, cy - span * 1.5, cz + span * 1.7), 95.0 * scale, (1.0, 0.96, 0.90), span * 1.2)
    add_area("Fill", (cx - span * 1.8, cy - span * 1.1, cz + span * 0.9), 28.0 * scale, (0.72, 0.85, 1.0), span * 1.8)
    add_area("Rim", (cx - span * 0.5, cy + span * 1.9, cz + span * 1.4), 65.0 * scale, (0.95, 0.98, 1.0), span * 1.0)

    cd = bpy.data.cameras.new("ThumbCam")
    cd.lens = 58.0
    cd.clip_start = max(0.002, span * 0.01)
    cam = bpy.data.objects.new("ThumbCam", cd)
    dist = span * 2.15
    cam.location = Vector((cx + dist * 0.68, cy - dist * 0.78, cz + dist * 0.44))
    cam.rotation_euler = (Vector((cx, cy, cz)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam

    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    print(f"THUMB_OK: {out_path}")


samples = 48
args = list(argv)
if "--samples" in args:
    idx = args.index("--samples")
    samples = int(args[idx + 1])
    del args[idx:idx + 2]

if args and args[0] == "--all":
    root = pathlib.Path(__file__).resolve().parent.parent
    for part_dir in sorted((root / "parts").glob("a*")):
        gltf = part_dir / "part.gltf"
        if gltf.is_file():
            render_one(gltf, root / "shots" / "parts" / f"{part_dir.name}.jpg", samples=samples)
elif len(args) >= 2:
    render_one(pathlib.Path(args[0]).resolve(), pathlib.Path(args[1]).resolve(), samples=samples)
else:
    raise SystemExit("Invalid arguments")
