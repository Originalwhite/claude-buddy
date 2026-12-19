"""Render the same poses under several looks: blender -b claude.blend -P look_study.py -- OUTDIR
Tiles land in OUTDIR/<look>_<n>.png; compose_sheet.py lays them out with labels."""
import bpy, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import look

OUT = sys.argv[sys.argv.index("--") + 1]
TILE = int(os.environ.get("TILE", 360))
LOOKS = os.environ.get("LOOKS", "before,warm-khronos,warm-punchy,warm-standard").split(",")
SHOTS = [("idle", 1), ("wave", 22), ("walk", 5)]

prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "OPTIX"
sc = bpy.context.scene
sc.cycles.device = "GPU"
sc.cycles.denoising_use_gpu = True
sc.cycles.samples = int(os.environ.get("SAMPLES", 96))
sc.render.resolution_x = sc.render.resolution_y = TILE
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
rig = bpy.data.objects["ClaudeRig"]
rig.hide_render = True
os.makedirs(OUT, exist_ok=True)
for name in LOOKS:
    look.apply(name, sc)
    for i, (act, frame) in enumerate(SHOTS):
        a = bpy.data.actions[act]
        rig.animation_data.action = a
        try:
            rig.animation_data.action_slot = a.slots[0]
        except Exception:
            pass
        sc.frame_set(frame)
        sc.render.filepath = os.path.join(OUT, f"{name}_{i}.png")
        bpy.ops.render.render(write_still=True)
print("STUDY DONE")
