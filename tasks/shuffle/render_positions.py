"""Render a saved FEM position snapshot with Blender; no physics is run here.

Example: blender -b --python-exit-code 1 -P tasks/shuffle/render_positions.py --
  --run ../string-card-runs/first/baseline --step 20 --output /tmp/card.png
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


def material(name, color, roughness):
    result = bpy.data.materials.new(name)
    result.diffuse_color = (*color, 1)
    result.use_nodes = True
    node = result.node_tree.nodes.get("Principled BSDF")
    node.inputs["Base Color"].default_value = (*color, 1)
    node.inputs["Roughness"].default_value = roughness
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True, type=Path)
    select = p.add_mutually_exclusive_group(required=True)
    select.add_argument("--step", type=int)
    select.add_argument("--steps", help="comma-separated saved step numbers")
    p.add_argument("--output", type=Path, help="PNG path for one step")
    p.add_argument("--output-dir", type=Path, help="directory for numbered PNGs")
    p.add_argument("--width", type=int, default=960)
    p.add_argument("--samples", type=int, default=16)
    p.add_argument("--device", choices=("CPU", "METAL"), default="CPU")
    p.add_argument("--skip-existing", action="store_true")
    p.add_argument("--force-field", action="store_true", help="color card nodes by saved normal-force estimate (0.02–3 N logarithmic scale)")
    args = p.parse_args(sys.argv[sys.argv.index("--") + 1:])
    steps = [args.step] if args.step is not None else [int(v) for v in args.steps.split(",")]
    if not steps or (args.output is None) == (args.output_dir is None) or (args.output and len(steps) != 1):
        p.error("use --output for one step or --output-dir for one or more steps")
    x = np.load(args.run / f"x_{steps[0]}.npy")
    faces = np.load(args.run / "surface_faces.npy")
    if x.ndim != 2 or x.shape[1] != 3 or x.shape[0] < 5670 or faces.ndim != 2 or faces.shape[1] != 3:
        raise ValueError("Unexpected solver snapshot or triangle layout")
    if not np.isfinite(x).all() or faces.min() < 0 or faces.max() >= len(x):
        raise ValueError("Non-finite position or invalid triangle index")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    if args.device == "METAL":
        preferences = bpy.context.preferences.addons["cycles"].preferences
        preferences.compute_device_type = "METAL"
        preferences.get_devices()
        for device in preferences.devices:
            device.use = device.type == "METAL"
        if not any(d.type == "METAL" for d in preferences.devices):
            raise RuntimeError("No Metal rendering device is available")
        scene.cycles.device = "GPU"
    scene.cycles.samples = args.samples
    scene.cycles.use_denoising = True
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.width * 9 // 16
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.09, 0.11, 0.13, 1)
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.35

    mesh = bpy.data.meshes.new("Simulated surfaces")
    mesh.from_pydata(x.tolist(), [], faces.tolist())
    mesh.update()
    obj = bpy.data.objects.new("Cards and hand colliders", mesh)
    scene.collection.objects.link(obj)
    left = material("Left cards", (0.6, 0.035, 0.025), 0.5)
    right = material("Right cards", (0.06, 0.16, 0.6), 0.5)
    color_attr = None
    if args.force_field:
        color_attr = mesh.color_attributes.new(name="NormalForceColor", type="FLOAT_COLOR", domain="POINT")
        for mat in (left, right):
            nodes = mat.node_tree.nodes
            color = nodes.new("ShaderNodeVertexColor")
            color.layer_name = "NormalForceColor"
            mat.node_tree.links.new(color.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
    for mat in (left, right,
                material("Hand collider surfaces", (0.48, 0.52, 0.56), 0.3)):
        mesh.materials.append(mat)
    for polygon, face in zip(mesh.polygons, faces):
        polygon.material_index = 0 if max(face) < 2835 else 1 if min(face) >= 2835 and max(face) < 5670 else 2
        polygon.use_smooth = polygon.material_index == 2

    bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0.3, 0.0048))
    table = bpy.context.object
    table.name = "Illustrative felt table"
    table.data.materials.append(material("Felt", (0.025, 0.19, 0.115), 0.9))
    cam_data = bpy.data.cameras.new("Camera")
    camera = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(camera)
    camera.location = (-0.58, 0.92, 0.38)
    camera.rotation_euler = (Vector((0, 0.28, 0.10)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = 50
    scene.camera = camera
    for name, location, energy, size in (("Key", (-0.4, 0.5, 1.1), 30, 1.2), ("Fill", (0.65, 0.15, 0.8), 15, 1.0)):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.shape, light.size = energy, "DISK", size
        lamp = bpy.data.objects.new(name, light)
        scene.collection.objects.link(lamp)
        lamp.location = location
        lamp.rotation_euler = (Vector((0, 0.3, 0.07)) - lamp.location).to_track_quat("-Z", "Y").to_euler()
    for step in steps:
        output = (args.output if args.output else args.output_dir / f"{step:04d}.png").resolve()
        if args.skip_existing and output.exists():
            continue
        positions = np.load(args.run / f"x_{step}.npy")
        if positions.shape != x.shape or not np.isfinite(positions).all():
            raise ValueError(f"Invalid position array at step {step}")
        mesh.vertices.foreach_set("co", positions.ravel())
        if args.force_field:
            force_path = args.run / f"normal_force_{step}.npy"
            if force_path.exists():
                force = np.load(force_path)
                if force.shape != x.shape or not np.isfinite(force).all():
                    raise ValueError(f"Invalid normal-force array at step {step}")
                magnitude = np.linalg.norm(force[:5670], axis=1)
                scale = np.clip(np.log(np.maximum(magnitude, 0.02) / 0.02) / np.log(3.0 / 0.02), 0, 1)
                stops = np.array([0.0, 0.33, 0.66, 1.0])
                palette = np.array([[0.005, 0.025, 0.28], [0.0, 0.50, 0.70], [0.30, 0.85, 0.35], [1.0, 0.65, 0.03]])
                rgba = np.ones((len(x), 4), dtype=np.float32)
                for c in range(3):
                    rgba[:5670, c] = np.interp(scale, stops, palette[:, c])
                color_attr.data.foreach_set("color", rgba.ravel())
            elif step == 0:
                color_attr.data.foreach_set("color", np.tile(np.array([0.12, 0.12, 0.12, 1], dtype=np.float32), (len(x), 1)).ravel())
            else:
                raise FileNotFoundError(f"No normal-force data for step {step}: {force_path}")
        mesh.update()
        output.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        print(json.dumps({"output": str(output), "step": step, "physics_steps": 0,
                          "source": str(args.run), "colors": "normal-force estimate" if args.force_field else "illustrative, not force"}))


if __name__ == "__main__":
    main()
