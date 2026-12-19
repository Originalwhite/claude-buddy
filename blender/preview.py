"""Render a contact sheet of poses: blender -b claude.blend -P preview.py -- out.png"""
import bpy, math, sys, os
import numpy as np

OUT = sys.argv[sys.argv.index("--") + 1]
TILE = int(os.environ.get("TILE", 384))
# SHOTS="walk:0.25,dance:0.6": action and position in the action (0..1)
DEFAULT = "idle:0,walk:0,walk:0.125,stop:0.2,jump:0.12,jump:0.3,jump:0.52,jump:0.62,dance:0.1,moon:0,grass:0.1,nap:0"
SHOTS = []
for item in os.environ.get("SHOTS", DEFAULT).split(","):
    a, u = item.split(":")
    SHOTS.append((a, float(u), 0))
COLS = int(os.environ.get("COLS", 4))

prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "OPTIX"
sc = bpy.context.scene
sc.cycles.device = "GPU"
sc.cycles.denoising_use_gpu = True  # CPU denoise was 80% of frame time
sc.cycles.samples = int(os.environ.get("SAMPLES", 64))
sc.render.resolution_x = sc.render.resolution_y = TILE
rig = bpy.data.objects["ClaudeRig"]
rig.hide_render = True

tmp = os.path.join(os.path.dirname(OUT), "_tiles")
os.makedirs(tmp, exist_ok=True)
tiles = []
for i, (act_name, u, yaw) in enumerate(SHOTS):
    act = bpy.data.actions[act_name]
    frame = act.frame_range[0] + u * (act.frame_range[1] - act.frame_range[0])
    rig.animation_data.action = act
    try:
        rig.animation_data.action_slot = act.slots[0]
    except Exception:
        pass
    rig.rotation_euler = (0, 0, math.radians(yaw))
    for o in bpy.data.objects:
        if "prop" in o:
            o.hide_render = not act_name.startswith(o["prop"])
    sc.frame_set(int(frame), subframe=frame % 1)
    p = os.path.join(tmp, f"{i}.png")
    sc.render.filepath = p
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(p)
    a = np.array(img.pixels[:], dtype=np.float32).reshape(TILE, TILE, 4)
    tiles.append(a)

cols = COLS
rows = math.ceil(len(tiles) / cols)
sheet = np.zeros((rows * TILE, cols * TILE, 4), dtype=np.float32)
bg = np.array([0.80, 0.80, 0.82])  # light grey, roughly a taskbar-adjacent desktop
for i, t in enumerate(tiles):
    r, c = divmod(i, cols)
    r = rows - 1 - r  # image pixels are bottom-up
    comp = t[..., :3] * t[..., 3:4] + bg * (1 - t[..., 3:4])
    sheet[r * TILE:(r + 1) * TILE, c * TILE:(c + 1) * TILE, :3] = comp
    sheet[r * TILE:(r + 1) * TILE, c * TILE:(c + 1) * TILE, 3] = 1
out = bpy.data.images.new("sheet", cols * TILE, rows * TILE, alpha=True)
out.pixels[:] = sheet.ravel()
out.filepath_raw = OUT
out.file_format = "PNG"
out.save()
print("SHEET", OUT)
