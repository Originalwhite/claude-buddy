"""Lighting / material / colour-management looks for the buddy.

build.py applies LOOK; look_study.py renders several side by side.
"khronos-soft" is the default: AgX desaturated the brand orange noticeably.
A look only touches objects by name, so it can be applied to an existing
claude.blend without rebuilding it.
"""
import bpy

# Light rigs: name -> (location, energy, size, colour, casts shadow)
STUDIO = {  # the original neutral studio rig (before)
    "Left":   ((-2.8, -0.9, 0.8), 112, 2.0, (1.0, 0.96, 0.9), False),
    "Right":  ((2.8, -0.9, 0.8), 75, 2.0, (1.0, 1.0, 1.0), False),
    "Top":    ((0.3, -0.5, 3.2), 128, 1.4, (1.0, 1.0, 1.0), True),
    "Bounce": ((0.2, -2.6, 0.08), 30, 2.5, (1.0, 1.0, 1.0), False),
    "Front":  ((-0.8, -3.2, 1.6), 45, 0.8, (1.0, 1.0, 1.0), False),
    "Rim":    ((0.6, 2.8, 2.2), 190, 1.5, (1.0, 0.93, 0.86), False),
}
# Warm key from the upper left, peachy fill, dimmer and softer overall so the
# albedo carries the colour instead of white light; the rim keeps a warm edge.
WARM = {
    "Left":   ((-2.8, -1.2, 1.2), 95, 2.4, (1.0, 0.82, 0.64), False),
    "Right":  ((2.8, -0.9, 0.7), 42, 2.4, (1.0, 0.74, 0.62), False),
    "Top":    ((0.3, -0.5, 3.2), 85, 1.6, (1.0, 0.88, 0.76), True),
    "Bounce": ((0.2, -2.6, 0.08), 16, 2.5, (1.0, 0.70, 0.55), False),
    "Front":  ((-0.8, -3.2, 1.6), 30, 1.2, (1.0, 0.86, 0.74), False),
    "Rim":    ((0.6, 2.8, 2.2), 150, 1.5, (1.0, 0.72, 0.50), False),
}

# Same layout, gentler tint: warm, but not so orange that it oversaturates.
SOFT = {k: (loc, e, sz, tuple(1 - (1 - c) * 0.55 for c in col), sh)
        for k, (loc, e, sz, col, sh) in WARM.items()}

LOOKS = {
    "before": dict(lights=STUDIO, skin="#C25E3A", rough=0.52, sheen=0.25, sss=0.12,
                   spec=0.5, view="AgX", look="AgX - Medium High Contrast", exposure=0.0,
                   world=(0.06, 0.06, 0.065)),
    "warm-khronos": dict(lights=WARM, skin="#D97757", rough=0.48, sheen=0.0, sss=0.08,
                         spec=0.3, view="Khronos PBR Neutral", look="None", exposure=0.0, world=(0.05, 0.035, 0.028)),
    "khronos-soft": dict(lights=SOFT, skin="#D97757", rough=0.48, sheen=0.0, sss=0.08,
                         spec=0.3, view="Khronos PBR Neutral", look="None", exposure=0.0,
                         world=(0.05, 0.04, 0.035)),
    "warm-punchy": dict(lights=WARM, skin="#CC5F3C", rough=0.48, sheen=0.0, sss=0.08,
                        spec=0.3, view="AgX", look="AgX - Punchy", exposure=0.15, world=(0.05, 0.035, 0.028)),
    "warm-standard": dict(lights=WARM, skin="#D97757", rough=0.48, sheen=0.0, sss=0.08,
                          spec=0.3, view="Standard", look="None", exposure=-0.35, world=(0.05, 0.035, 0.028)),
}
LOOK = "khronos-soft"


def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c], 1.0)


def aim(ob, target=(0, 0, 0.3)):
    from mathutils import Vector
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def apply(name, scene=None):
    scene = scene or bpy.context.scene
    L = LOOKS[name]
    for lname, (loc, energy, size, color, shadow) in L["lights"].items():
        ob = bpy.data.objects.get(lname)
        if ob is None:
            ld = bpy.data.lights.new(lname, "AREA")
            ob = bpy.data.objects.new(lname, ld)
            scene.collection.objects.link(ob)
        ob.location = loc
        ob.data.energy, ob.data.size, ob.data.color = energy, size, color
        ob.data.use_shadow = shadow
        aim(ob)
    b = bpy.data.materials["Terracotta"].node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = srgb(L["skin"])
    b.inputs["Roughness"].default_value = L["rough"]
    b.inputs["Sheen Weight"].default_value = L["sheen"]
    b.inputs["Subsurface Weight"].default_value = L["sss"]
    b.inputs["Specular IOR Level"].default_value = L["spec"]
    if scene.world:
        scene.world.node_tree.nodes["Background"].inputs["Color"].default_value = (*L["world"], 1)
    vs = scene.view_settings
    vs.view_transform = L["view"]
    try:
        vs.look = L["look"]
    except TypeError:
        vs.look = "None"
    vs.exposure = L["exposure"]
