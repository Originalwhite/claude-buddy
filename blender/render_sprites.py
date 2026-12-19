"""Render every action (and the props) as RGBA PNG frames.
    blender -b claude.blend -P render_sprites.py -- OUTDIR
Env: SAMPLES (default 96), ACTIONS (comma list), MAX_FRAMES (testing), NOPROPS.
"""
import bpy, sys, os, json

OUT = sys.argv[sys.argv.index("--") + 1]
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "OPTIX"
sc = bpy.context.scene
sc.cycles.device = "GPU"
sc.cycles.denoising_use_gpu = True   # CPU denoise was 80% of frame time
sc.cycles.samples = int(os.environ.get("SAMPLES", 96))
sc.render.use_persistent_data = True  # keep BVH/kernels between frames
img = sc.render.image_settings
img.file_format = "PNG"
img.color_mode = "RGBA"
img.color_depth = "8"
img.compression = 15
rig = bpy.data.objects["ClaudeRig"]
rig.hide_render = True

only = os.environ["ACTIONS"].split(",") if os.environ.get("ACTIONS") else None
max_frames = int(os.environ.get("MAX_FRAMES", 0))
manifest = {"walk_speed_mps": sc["walk_speed_mps"], "px_per_m": sc["px_per_m"], "actions": {}, "props": {}}
for act in sorted(bpy.data.actions, key=lambda a: a.name):
    if only and act.name not in only:
        continue
    rig.animation_data.action = act
    try:
        rig.animation_data.action_slot = act.slots[0]
    except Exception:
        pass
    start, end = int(act.frame_range[0]), int(act.frame_range[1])
    n = end - start  # last key duplicates the first (loops) or is the end pose (one-shots)
    if max_frames:
        n = min(n, max_frames)
    d = os.path.join(OUT, act.name)
    os.makedirs(d, exist_ok=True)
    sc.frame_start, sc.frame_end = start, start + n - 1
    sc.render.filepath = os.path.join(d, "f_")
    bpy.ops.render.render(animation=True)
    for i in range(n):
        os.replace(os.path.join(d, f"f_{start + i:04d}.png"), os.path.join(d, f"{i:04d}.png"))
    manifest["actions"][act.name] = {"frames": n, "loop": bool(act.use_cyclic), "fps": int(act.get("fps", 30))}
    print("ACTION DONE", act.name, n, flush=True)

# props: each rendered alone (character hidden), same camera, so they line up
if not os.environ.get("NOPROPS"):
    chars = [o for o in bpy.data.objects if o.type in ("MESH",) and "prop" not in o
             and not o.is_shadow_catcher]
    for o in chars:
        o.hide_render = True
    sc.frame_start = sc.frame_end = 1
    for name in ("moon", "grass"):
        for o in bpy.data.objects:
            if "prop" in o:
                o.hide_render = o["prop"] != name
        os.makedirs(os.path.join(OUT, "props"), exist_ok=True)
        sc.render.filepath = os.path.join(OUT, "props", f"{name}.png")
        bpy.ops.render.render(write_still=True)
        manifest["props"][name] = {}
        print("PROP DONE", name, flush=True)

with open(os.path.join(OUT, "manifest_raw.json"), "w") as f:
    json.dump(manifest, f, indent=2)
print("RENDER DONE", flush=True)
