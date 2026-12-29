"""Blender headless helper: converts .blend -> clean web .glb and/or renders studio thumbnails."""
import argparse
import json
import math
import os
import re
import sys

import bpy
from mathutils import Vector

BACKDROP_RE = re.compile(
    r"(^|[_\s.-])(ground|floor|backdrop|studio|stage|sky|shadow[_-]?catcher|cyc|cyclone|bg|plane[_-]?bg)($|[_\s.-]|\d)",
    re.I,
)


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["blend2glb", "thumb"], required=True)
    parser.add_argument("--input", required=True)
    parser.add_argument("--out-glb", default="")
    parser.add_argument("--out-thumb", required=True)
    parser.add_argument("--out-meta", required=True)
    parser.add_argument("--max-tris", type=int, default=140000)
    parser.add_argument("--samples", type=int, default=28)
    parser.add_argument("--apply-cad-mat", action="store_true")
    return parser.parse_args(argv)


def clean_blend_scene():
    # Remove cameras, lights, hidden objects, and giant backdrop/ground planes
    mesh_dims = []
    for obj in bpy.data.objects:
        if obj.type == "MESH" and not (obj.hide_render or obj.hide_viewport):
            d = max(obj.dimensions)
            if d > 0:
                mesh_dims.append((obj, d, len(obj.data.vertices)))

    # Determine typical scale of main object cluster (75th percentile)
    sorted_dims = sorted(d for _, d, _ in mesh_dims)
    p75 = sorted_dims[int(len(sorted_dims) * 0.75)] if sorted_dims else 1.0

    for obj in list(bpy.data.objects):
        if obj.type in ("CAMERA", "LIGHT", "SPEAKER", "LIGHT_PROBE"):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        if obj.type == "MESH":
            is_hidden = obj.hide_render or obj.hide_viewport
            is_backdrop_name = bool(BACKDROP_RE.search(obj.name))
            d = max(obj.dimensions) if obj.dimensions else 0.0
            is_giant_slab = (
                len(obj.data.vertices) <= 24
                and p75 > 0
                and d > max(p75 * 10.0, 40.0)
            )
            if is_hidden or is_backdrop_name or is_giant_slab:
                bpy.data.objects.remove(obj, do_unlink=True)

    # Cap huge textures to 1024px so web GLBs stay fast
    for img in bpy.data.images:
        try:
            w, h = img.size[0], img.size[1]
            if w > 1024 or h > 1024:
                scale = 1024.0 / max(w, h)
                img.scale(max(1, int(w * scale)), max(1, int(h * scale)))
        except Exception:
            pass


def compute_stats():
    mesh_boxes = []
    mesh_count = 0
    tri_count = 0
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in bpy.data.objects:
        if obj.type == "MESH" and not (obj.hide_render or obj.hide_viewport):
            eval_obj = obj.evaluated_get(depsgraph)
            mesh = eval_obj.to_mesh()
            if mesh and len(mesh.vertices) > 0:
                mesh_count += 1
                mesh.calc_loop_triangles()
                tri_count += len(mesh.loop_triangles)
                corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
                bmin = Vector((min(v.x for v in corners), min(v.y for v in corners), min(v.z for v in corners)))
                bmax = Vector((max(v.x for v in corners), max(v.y for v in corners), max(v.z for v in corners)))
                mesh_boxes.append((bmin, bmax, (bmin + bmax) * 0.5))
            eval_obj.to_mesh_clear()

    if mesh_count == 0:
        return {
            "meshes": 0,
            "triangles": 0,
            "bounds": [0, 0, 0],
            "center": Vector((0, 0, 0)),
            "radius": 1.0,
        }

    # Outlier-resistant cluster framing (ignores distant stray props/targets)
    xs = sorted(c.x for _, _, c in mesh_boxes)
    ys = sorted(c.y for _, _, c in mesh_boxes)
    zs = sorted(c.z for _, _, c in mesh_boxes)
    n = len(mesh_boxes)
    med = Vector((xs[n // 2], ys[n // 2], zs[n // 2]))
    dists = sorted((c - med).length for _, _, c in mesh_boxes)
    q75 = max(dists[int(n * 0.75)], 0.1)
    core_boxes = [
        (bmin, bmax)
        for bmin, bmax, c in mesh_boxes
        if (c - med).length <= q75 * 4.5
    ] or [(bmin, bmax) for bmin, bmax, _ in mesh_boxes]

    mins = Vector((min(b[0].x for b in core_boxes), min(b[0].y for b in core_boxes), min(b[0].z for b in core_boxes)))
    maxs = Vector((max(b[1].x for b in core_boxes), max(b[1].y for b in core_boxes), max(b[1].z for b in core_boxes)))

    size = maxs - mins
    center = (mins + maxs) * 0.5
    radius = max(size.length * 0.5, 0.001)
    return {
        "meshes": mesh_count,
        "triangles": tri_count,
        "bounds": [round(size.x, 3), round(size.y, 3), round(size.z, 3)],
        "center": center,
        "radius": radius,
    }


def optimize_if_heavy(max_tris):
    stats = compute_stats()
    if stats["triangles"] <= max_tris or stats["triangles"] == 0:
        return
    ratio = max(0.08, min(0.85, max_tris / float(stats["triangles"])))
    for obj in bpy.data.objects:
        if obj.type == "MESH" and len(obj.data.polygons) > 2000:
            mod = obj.modifiers.new(name="WebDecimate", type="DECIMATE")
            mod.ratio = ratio


def ensure_cad_material():
    mat = bpy.data.materials.new(name="StudioMachinedAluminum")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (0.72, 0.76, 0.81, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.68
        bsdf.inputs["Roughness"].default_value = 0.34
    for obj in bpy.data.objects:
        if obj.type == "MESH" and len(obj.data.materials) == 0:
            obj.data.materials.append(mat)


def render_thumbnail(out_thumb, stats, samples):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 2
    scene.cycles.use_denoising = False
    scene.render.film_transparent = False
    scene.use_nodes = False
    scene.render.resolution_x = 640
    scene.render.resolution_y = 400
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 88

    # Prefer AgX / Filmic tone mapping
    vt_items = [
        i.identifier
        for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items
    ]
    if "AgX" in vt_items:
        scene.view_settings.view_transform = "AgX"
    elif "Filmic" in vt_items:
        scene.view_settings.view_transform = "Filmic"
    scene.view_settings.exposure = 0.15

    # Clean dark charcoal studio background
    world = bpy.data.worlds.new("ShowcaseStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.042, 0.048, 0.058, 1.0)
        bg.inputs[1].default_value = 0.95

    center = stats["center"]
    radius = stats["radius"]

    def add_area_light(name, offset, energy, color, sz):
        ld = bpy.data.lights.new(name, type="AREA")
        ld.energy = energy * (radius ** 2)
        ld.color = color
        ld.size = sz * radius
        lo = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(lo)
        lo.location = center + Vector(offset) * radius
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()

    add_area_light("StudioKey", (2.3, -2.1, 2.2), 210.0, (1.0, 0.97, 0.93), 1.7)
    add_area_light("StudioFill", (-2.5, -1.6, 1.1), 95.0, (0.80, 0.90, 1.0), 2.3)
    add_area_light("StudioRim", (-0.8, 2.5, 1.9), 130.0, (1.0, 0.90, 0.76), 1.3)

    cam_data = bpy.data.cameras.new("StudioCam")
    bounds = stats["bounds"]
    is_tall = bounds[2] > max(bounds[0], bounds[1], 0.001) * 1.45
    cam_data.lens = 42 if is_tall else 46
    cam_data.clip_start = max(0.001, radius * 0.005)
    cam_data.clip_end = max(1000.0, radius * 50.0)
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # 3/4 hero angle with generous studio padding (extra headroom for tall silhouettes)
    if is_tall:
        cam_dir = Vector((1.85, -2.45, 0.65)).normalized()
        dist = radius * 3.85
    else:
        cam_dir = Vector((1.95, -2.35, 1.28)).normalized()
        dist = radius * 3.15
    cam_obj.location = center + cam_dir * dist
    cam_obj.rotation_euler = (center - cam_obj.location).to_track_quat("-Z", "Y").to_euler()

    os.makedirs(os.path.dirname(out_thumb), exist_ok=True)
    scene.render.filepath = out_thumb
    bpy.ops.render.render(write_still=True)


def main():
    args = parse_args()
    animations = []

    if args.mode == "blend2glb":
        bpy.ops.wm.open_mainfile(filepath=args.input)
        clean_blend_scene()
        optimize_if_heavy(args.max_tris)
        animations = [a.name for a in bpy.data.actions if len(a.fcurves) > 0]

        os.makedirs(os.path.dirname(args.out_glb), exist_ok=True)
        export_kwargs = dict(
            filepath=args.out_glb,
            export_format="GLB",
            export_cameras=False,
            export_lights=False,
            export_apply=True,
            export_animations=True,
            export_image_format="JPEG",
            export_jpeg_quality=82,
        )
        bpy.ops.export_scene.gltf(**export_kwargs)
        glb_size = os.path.getsize(args.out_glb)
        if glb_size > 10 * 1024 * 1024 and animations:
            export_kwargs["export_animations"] = False
            bpy.ops.export_scene.gltf(**export_kwargs)
            animations = []
            glb_size = os.path.getsize(args.out_glb)

        # Re-import exported GLB into a clean studio scene so original .blend render settings never affect thumbnails
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=args.out_glb)
        stats = compute_stats()
        render_thumbnail(args.out_thumb, stats, args.samples)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ext = os.path.splitext(args.input)[1].lower()
        if ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=args.input)
        elif ext == ".stl":
            bpy.ops.import_mesh.stl(filepath=args.input)
        else:
            raise ValueError(f"Unsupported thumb input extension: {ext}")

        if args.apply_cad_mat:
            ensure_cad_material()
        animations = [a.name for a in bpy.data.actions if len(a.fcurves) > 0]
        glb_size = os.path.getsize(args.input)
        stats = compute_stats()
        render_thumbnail(args.out_thumb, stats, args.samples)

    meta = {
        "meshes": stats["meshes"],
        "triangles": stats["triangles"],
        "bounds": stats["bounds"],
        "animations": animations[:12],
        "fileSizeBytes": glb_size,
    }
    os.makedirs(os.path.dirname(args.out_meta), exist_ok=True)
    with open(args.out_meta, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
