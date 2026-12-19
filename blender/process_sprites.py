"""Crop all rendered frames to one shared box and pre-scale them to display size.
Props get their own box; the manifest records where they sit relative to the
character sprite.
    python3 process_sprites.py SPRITE_DIR [SCALE] [--props-only | --reuse-crop]
(both modes expect the existing manifest.json copied into SPRITE_DIR)
"""
import json
import os
import sys

import numpy as np
from PIL import Image

root = sys.argv[1]
scale = float(sys.argv[2]) if len(sys.argv) > 2 and not sys.argv[2].startswith("-") else 0.55
man = json.load(open(os.path.join(root, "manifest_raw.json")))
if "--props-only" in sys.argv:   # re-do props against an existing sprite set
    done = json.load(open(os.path.join(root, "manifest.json")))
    man = {**done, "props": man["props"]}
if "--reuse-crop" in sys.argv:  # re-do some actions against an existing sprite set
    done = json.load(open(os.path.join(root, "manifest.json")))
    man = {**done, "actions": man["actions"], "props": man.get("props", {})}
frames = [] if "--props-only" in sys.argv else [(a, i) for a, m in man["actions"].items() for i in range(m["frames"])]


def bbox(path, thresh=40):
    a = np.asarray(Image.open(path))[:, :, 3]
    ys, xs = np.nonzero(a > thresh)   # ignore faint shadow-catcher noise
    return (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) if len(xs) else None


def union(a, b):
    return b if a is None else (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def pad(b, m, W, H):
    return (max(0, b[0] - m), max(0, b[1] - m), min(W, b[2] + m), min(H, b[3] + m))


box = man.get("crop") and tuple(man["crop"])
for a, i in ([] if box else frames):
    b = bbox(os.path.join(root, a, f"{i:04d}.png"))
    if b:
        box = union(box, b)
if "crop" in man:
    W, H = man["source_size"]
else:
    W, H = Image.open(os.path.join(root, *frames[0][:1], "0000.png")).size
    box = pad(box, 8, W, H)
out_size = (round((box[2] - box[0]) * scale), round((box[3] - box[1]) * scale))

for a, i in frames:
    p = os.path.join(root, a, f"{i:04d}.png")
    Image.open(p).crop(box).resize(out_size, Image.LANCZOS).save(p, optimize=True)

for name, meta in man.get("props", {}).items():
    p = os.path.join(root, "props", f"{name}.png")
    pb = pad(bbox(p), 10, W, H)
    size = (round((pb[2] - pb[0]) * scale), round((pb[3] - pb[1]) * scale))
    Image.open(p).crop(pb).resize(size, Image.LANCZOS).save(p, optimize=True)
    meta.update(offset=[round((pb[0] - box[0]) * scale), round((pb[1] - box[1]) * scale)], size=list(size))

man.update(size=list(out_size), scale=scale, crop=[int(v) for v in box], source_size=[W, H],
           walk_speed_px_s=man["walk_speed_mps"] * man["px_per_m"] * scale)
json.dump(man, open(os.path.join(root, "manifest.json"), "w"), indent=2)
print("PROCESSED", len(frames), "frames, box", box, "size", out_size)
