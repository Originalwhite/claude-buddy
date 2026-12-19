"""Build Claude's desktop companion: the Claude Code block creature as a
physical figure (soft-touch terracotta vinyl), with a soft-body rig and actions.
    blender -b -P blender/build.py -- /path/to/claude.blend

Proportions come from the terminal block art:
     ▐▛███▜▌        body 6 wide x 4 tall, eyes are the missing quadrants
    ▝▜█████▛▘       arms: one quadrant poking out each side
      ▘▘ ▝▝         four legs in a row
One quadrant = 0.05 m wide x 0.1 m tall.
"""
import bpy, bmesh, math, os, random, sys
from mathutils import Vector, Matrix, Quaternion

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import look  # lighting, skin colour and colour management

OUT = sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else "/tmp/claude.blend"

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
coll = scene.collection

# ---------------------------------------------------------------- dimensions (m)
LEG_H = 0.10
BODY_W, BODY_H, BODY_D = 0.60, 0.40, 0.34
BODY_Z0 = LEG_H                      # body bottom
TOP = BODY_Z0 + BODY_H
EYE_W, EYE_H = 0.05, 0.10
EYE_X = 0.175                        # centre of each eye
EYE_Z = TOP - 0.10 - EYE_H / 2       # eyes sit one quadrant below the top
EYE_DEPTH = 0.022                    # recess into the front face
ARM_LEN, ARM_H, ARM_D = 0.10, 0.10, 0.10
ARM_Z = TOP - 0.25                   # upper half of the second row
LEG_W, LEG_D = 0.055, 0.12
LEGS = {"leg.1.L": 0.225, "leg.2.L": 0.125, "leg.2.R": -0.125, "leg.1.R": -0.225}
FRONT = -BODY_D / 2

# ---------------------------------------------------------------- materials

def srgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c], 1.0)


def material(name, color, rough=0.5, sss=0.0, coat=0.0, sheen=0.0, bump=0.0, bump_scale=250.0):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    b = nt.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = srgb(color)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Subsurface Weight"].default_value = sss
    b.inputs["Subsurface Radius"].default_value = (1.0, 0.45, 0.25)
    b.inputs["Subsurface Scale"].default_value = 0.01
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.06
    b.inputs["Sheen Weight"].default_value = sheen
    if bump:
        # fine surface grain so it reads as a moulded object, not CG plastic
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = bump_scale
        tex.inputs["Detail"].default_value = 6.0
        bn = nt.nodes.new("ShaderNodeBump")
        bn.inputs["Strength"].default_value = bump
        bn.inputs["Distance"].default_value = 0.001
        nt.links.new(tex.outputs["Fac"], bn.inputs["Height"])
        nt.links.new(bn.outputs["Normal"], b.inputs["Normal"])
    return m


M_SKIN = material("Terracotta", "#D97757", rough=0.48, sss=0.08, bump=0.2, bump_scale=400)  # look.apply tunes it
M_EYE = material("Eye", "#0B0A09", rough=0.08, coat=0.5)

# ---------------------------------------------------------------- geometry helpers

def box_object(name, center, size, mat, bevel=0.012, segments=6, cutters=()):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0,
                          matrix=Matrix.Translation(center) @ Matrix.Diagonal((*size, 1.0)))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.data.materials.append(mat)
    for c in cutters:
        bo = ob.modifiers.new("Cut", "BOOLEAN")
        bo.operation = "DIFFERENCE"
        bo.object = c
    if bevel:
        bv = ob.modifiers.new("Bevel", "BEVEL")
        bv.width = bevel
        bv.segments = segments
        bv.limit_method = "ANGLE"
    if ob.modifiers:
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        old = ob.data
        ob.modifiers.clear()
        ob.data = new
        bpy.data.meshes.remove(old)
    # Flat shading: bevel segments are small enough on screen to read as smooth,
    # and flat faces stay perfectly flat (no smooth-shading gradients).
    for p in ob.data.polygons:
        p.use_smooth = False
    return ob


parts = {}  # object -> bone

# eye recess cutters (temporary)
cutters = []
for sx in (1, -1):
    c = box_object("_cut", (sx * EYE_X, FRONT, EYE_Z), (EYE_W, EYE_DEPTH * 2, EYE_H), M_EYE, bevel=0)
    cutters.append(c)

body = box_object("Body", (0, 0, BODY_Z0 + BODY_H / 2), (BODY_W, BODY_D, BODY_H), M_SKIN,
                  bevel=0.022, segments=8, cutters=cutters)
for c in cutters:
    bpy.data.objects.remove(c)
parts[body] = "body"

for side, sx in (("L", 1), ("R", -1)):
    # glossy eye insert at the back of the recess
    eye = box_object(f"Eye.{side}", (sx * EYE_X, FRONT + EYE_DEPTH - 0.006, EYE_Z),
                     (EYE_W - 0.002, 0.012, EYE_H - 0.002), M_EYE, bevel=0.006, segments=4)
    parts[eye] = "body"
    # eyelid: a terracotta block inside the recess, scaled down from the top to blink
    lid = box_object(f"Lid.{side}", (sx * EYE_X, FRONT + EYE_DEPTH / 2 - 0.004, EYE_Z),
                     (EYE_W - 0.003, EYE_DEPTH - 0.010, EYE_H - 0.002), M_SKIN, bevel=0.004, segments=3)
    parts[lid] = f"lid.{side}"
    arm = box_object(f"Arm.{side}", (sx * (BODY_W / 2 + ARM_LEN / 2 - 0.01), 0, ARM_Z),
                     (ARM_LEN + 0.02, ARM_D, ARM_H), M_SKIN, bevel=0.016, segments=6)
    parts[arm] = f"arm.{side}"

for name, x in LEGS.items():
    leg = box_object(name.replace("leg", "Leg"), (x, 0, (LEG_H + 0.03) / 2),
                     (LEG_W, LEG_D, LEG_H + 0.03), M_SKIN, bevel=0.012, segments=6)
    parts[leg] = name

# ---------------------------------------------------------------- rig
#
# The body is soft: body, eyes, lids and arms all sit inside a lattice, and the
# lattice points are skinned to two bones. "body" (pivot at the bottom) moves,
# leans and squashes the whole block; its child "top" bends and shears the upper
# half, which is where the squash-and-stretch, leaning into steps and
# follow-through come from. "base" turns the whole figure (legs included).
# Lids and arms do their own small motions first, then ride the lattice, so
# they always stay glued to the deformed body.

arm_data = bpy.data.armatures.new("ClaudeRig")
rig = bpy.data.objects.new("ClaudeRig", arm_data)
coll.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones

MID = BODY_Z0 + BODY_H / 2


def bone(name, head, tail, parent=None):
    b = eb.new(name)
    b.head, b.tail = Vector(head), Vector(tail)
    b.roll = 0
    if parent:
        b.parent = eb[parent]


bone("root", (0, 0, 0), (0, 0.2, 0))                     # never animated
bone("base", (0, 0, 0), (0, 0, 0.08), "root")             # turns: yaw about the feet
bone("body", (0, 0, BODY_Z0), (0, 0, TOP), "base")        # pivot at the bottom
bone("top", (0, 0, MID), (0, 0, TOP), "body")             # bends the upper half
for side, sx in (("L", 1), ("R", -1)):
    lid_top = (sx * EYE_X, FRONT, EYE_Z + EYE_H / 2)
    bone(f"lid.{side}", lid_top, (lid_top[0], FRONT, lid_top[2] - EYE_H), "root")  # points down
    bone(f"arm.{side}", (sx * BODY_W / 2, 0, ARM_Z), (sx * (BODY_W / 2 + ARM_LEN), 0, ARM_Z), "root")
for name, x in LEGS.items():
    bone(name, (x, 0, LEG_H), (x, 0, 0), "base")  # legs stay planted when the body bobs
bpy.ops.object.mode_set(mode="OBJECT")
arm_data.display_type = "STICK"
rig.show_in_front = True

# lattice: 2 x 2 x 3 points around body + arms, B-spline vertically
lat_data = bpy.data.lattices.new("BodyLattice")
lat_data.points_u, lat_data.points_v, lat_data.points_w = 2, 2, 3
lat_data.interpolation_type_u = lat_data.interpolation_type_v = "KEY_LINEAR"
lat_data.interpolation_type_w = "KEY_BSPLINE"
lat = bpy.data.objects.new("BodyLattice", lat_data)
coll.objects.link(lat)
lat.location = (0, 0, MID)
lat.scale = (0.96, 0.44, BODY_H + 0.08)
lat.parent = rig
vg_body, vg_top = lat.vertex_groups.new(name="body"), lat.vertex_groups.new(name="top")
for i in range(len(lat_data.points)):
    layer = i // 4                     # u fastest, then v, then w
    (vg_top if layer == 2 else vg_body).add([i], 1.0, "REPLACE")
lm = lat.modifiers.new("Armature", "ARMATURE")
lm.object = rig

SOFT_BONES = {"body", "lid.L", "lid.R", "arm.L", "arm.R"}   # parts that ride the lattice
for ob, bname in parts.items():
    if bname == "body":
        ob.parent = rig                # static mesh, the lattice does all the motion
    else:
        vg = ob.vertex_groups.new(name=bname)
        vg.add(range(len(ob.data.vertices)), 1.0, "REPLACE")
        mod = ob.modifiers.new("Armature", "ARMATURE")
        mod.object = rig
        ob.parent = rig
    if bname in SOFT_BONES:
        lmod = ob.modifiers.new("Lattice", "LATTICE")
        lmod.object = lat

# ---------------------------------------------------------------- pose helpers
#
# A pose is {bone: spec}. spec keys: rot = [(world axis, degrees), ...],
# loc = world offset (m), squash = volume-preserving vertical scale, lid = 0..1.
# Poses can be blended and layered, which is how transitions, overshoot and
# follow-through are built.

AX = {"x": Vector((1, 0, 0)), "y": Vector((0, 1, 0)), "z": Vector((0, 0, 1))}
ALL = [b.name for b in rig.pose.bones if b.name != "root"]
for pb in rig.pose.bones:
    pb.rotation_mode = "QUATERNION"

LID_OPEN = 0.001
TAU = 2 * math.pi


def pose_bone_apply(name, spec):
    pb = rig.pose.bones[name]
    inv = rig.data.bones[name].matrix_local.to_3x3().inverted()
    q = Quaternion()
    for ax, deg in spec.get("rot", []):
        q = Quaternion((inv @ AX[ax]).normalized(), math.radians(deg)) @ q
    pb.rotation_quaternion = q
    pb.location = inv @ Vector(spec.get("loc", (0, 0, 0)))
    if name.startswith("lid"):
        pb.scale = (1, max(LID_OPEN, min(1.0, spec.get("lid", 0.0))), 1)
    else:
        s = max(0.3, spec.get("squash", 1.0))
        w = 1 / math.sqrt(s)
        pb.scale = (w, s, w)          # these bones point up or down: local Y is vertical


def key(frame, pose):
    for n in ALL:
        pose_bone_apply(n, pose.get(n, {}))
        pb = rig.pose.bones[n]
        for path in ("location", "rotation_quaternion", "scale"):
            pb.keyframe_insert(path, frame=frame, group=n)


def blend(p, q, a):
    """p at a=0, q at a=1; a outside 0..1 overshoots, which is the point."""
    out = {}
    for n in set(p) | set(q):
        sp, sq = p.get(n, {}), q.get(n, {})
        lp, lq = Vector(sp.get("loc", (0, 0, 0))), Vector(sq.get("loc", (0, 0, 0)))
        out[n] = {
            "loc": tuple(lp + (lq - lp) * a),
            "rot": [(ax, d * (1 - a)) for ax, d in sp.get("rot", [])] +
                   [(ax, d * a) for ax, d in sq.get("rot", [])],
            "squash": sp.get("squash", 1.0) + (sq.get("squash", 1.0) - sp.get("squash", 1.0)) * a,
            "lid": sp.get("lid", 0.0) + (sq.get("lid", 0.0) - sp.get("lid", 0.0)) * a,
        }
    return out


def layer(p, q):
    """Add q's motion on top of p."""
    out = {n: dict(s) for n, s in p.items()}
    for n, sq in q.items():
        sp = out.setdefault(n, {})
        if "loc" in sq:
            sp["loc"] = tuple(Vector(sp.get("loc", (0, 0, 0))) + Vector(sq["loc"]))
        if "rot" in sq:
            sp["rot"] = list(sp.get("rot", [])) + list(sq["rot"])
        if "squash" in sq:
            sp["squash"] = sp.get("squash", 1.0) * sq["squash"]
        if "lid" in sq:
            sp["lid"] = max(sp.get("lid", 0.0), sq["lid"])
    return out


def arm_raise(side, deg):
    """Rotation that raises an arm by deg (negative lowers it)."""
    return [("y", -deg if side == "L" else deg)]


def arms(l, r, fwd_l=0.0, fwd_r=0.0):
    return {"arm.L": {"rot": [("x", -fwd_l)] + arm_raise("L", l)},
            "arm.R": {"rot": [("x", -fwd_r)] + arm_raise("R", r)}}


def lids(v):
    return {"lid.L": {"lid": v}, "lid.R": {"lid": v}}


def clamp01(x):
    return max(0.0, min(1.0, x))


def seg(t, a, b):
    return clamp01((t - a) / (b - a))


def smooth(u):
    u = clamp01(u)
    return u * u * (3 - 2 * u)


def back_out(u, s=1.7):
    """Ease out with overshoot: goes a bit past 1 and settles."""
    u = clamp01(u) - 1
    return 1 + u * u * ((s + 1) * u + s)


def wobble(u, freq=2.0, decay=5.0):
    """Damped oscillation for follow-through: starts at 0, rings down."""
    return math.exp(-decay * u) * math.sin(TAU * freq * u) if u > 0 else 0.0


def blink(t, secs, at, dur=0.22):
    """Lid value from blinks at the given times (s): fast close, slower open."""
    now, v = t * secs, 0.0
    for b in at:
        u = (now - b) / dur
        if 0 <= u < 1:
            v = max(v, 1 - abs(2 * u - 0.7) / (1.3 if u > 0.35 else 0.7))
    return clamp01(v)


def action_fcurves(act):
    try:
        return list(act.fcurves)
    except AttributeError:
        from bpy_extras import anim_utils
        return list(anim_utils.action_get_channelbag_for_slot(act, act.slots[0]).fcurves)


def make_action(name, secs, pose_fn, fps=30, cyclic=True):
    """Key pose_fn(t in 0..1) on every frame; the action plays at its own fps."""
    n = max(2, round(secs * fps))
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    act.use_frame_range = True
    act.frame_start, act.frame_end = 1, n + 1
    act.use_cyclic = cyclic
    act["fps"] = fps
    rig.animation_data.action = act
    for f in range(1, n + 2):
        key(f, pose_fn((f - 1) / n))
    for fc in action_fcurves(act):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()
    return act


rig.animation_data_create()
REST = {}
SIT = {"body": {"loc": (0, 0, -0.078), "squash": 0.97}}    # legs tuck inside the body

# ---------------------------------------------------------------- idle

IDLE_S = 4.0


def idle(t):
    br = math.sin(TAU * t)
    sway = math.sin(TAU * t + 0.8)
    return {
        "body": {"squash": 1 + 0.014 * br},
        "top": {"loc": (0.006 * sway, 0, 0), "rot": [("y", 1.2 * sway)]},
        **arms(4 * math.sin(TAU * t + 0.6), 4 * math.sin(TAU * t + 0.6)),
        **lids(blink(t, IDLE_S, [1.2, 3.1])),
    }


make_action("idle", IDLE_S, idle)

# ---------------------------------------------------------------- walk
# 0.6 s ripple gait, in place, toward screen-right, rendered at 60 fps.
# The body glides: its motion runs once per stride, never per foot plant. (A bob
# and squash on every plant ran at 8 Hz and read as the whole body jittering.)
WALK_S, STRIDE, LIFT, SWING = 0.6, 0.0432, 0.026, 0.25
LEG_ORDER = ["leg.1.R", "leg.2.R", "leg.2.L", "leg.1.L"]   # trailing -> leading
WALK_SPEED = STRIDE / ((1 - SWING) * WALK_S)              # m/s, feet don't slide


def leg_cycle(t):
    """x offset and lift for one leg at phase t: quick swing forward, then stance."""
    t %= 1.0
    if t < SWING:
        u = t / SWING
        return -STRIDE / 2 + STRIDE * (0.5 - 0.5 * math.cos(math.pi * u)), LIFT * math.sin(math.pi * u)
    return STRIDE / 2 - STRIDE * (t - SWING) / (1 - SWING), 0.0


def walk(t):
    sway = math.sin(TAU * t)
    sp = {
        "body": {"rot": [("y", 2.0 + 0.6 * sway)], "squash": 1 + 0.006 * math.sin(TAU * t + 1.2)},
        # leaning into the walk, the top trailing the body's sway a little
        "top": {"loc": (0.016 + 0.004 * math.sin(TAU * t - 1.0), 0, 0),
                "rot": [("y", 2.5 + 0.8 * math.sin(TAU * t - 1.0))]},
        **arms(12 * sway, -12 * sway),
    }
    for k, name in enumerate(LEG_ORDER):
        x, z = leg_cycle(t - k * 0.25)
        sp[name] = {"loc": (x, 0, z)}
    return sp


make_action("walk", WALK_S, walk, fps=60)


# stop (one-shot, starts exactly at walk(0)): feet shuffle home, the top keeps
# going forward and springs back, the body settles with a little squash.
def stop(t):
    w0 = walk(0.0)
    settle = smooth(seg(t, 0.0, 0.35))
    p = blend({k: v for k, v in w0.items() if not k.startswith("leg")}, REST, settle)
    for i, name in enumerate(["leg.1.L", "leg.2.R", "leg.2.L", "leg.1.R"]):
        x0 = w0[name]["loc"][0]
        u = smooth(seg(t, 0.05 + 0.07 * i, 0.22 + 0.07 * i))
        p[name] = {"loc": (x0 * (1 - u), 0, 0.016 * math.sin(math.pi * u) if abs(x0) > 0.004 else 0)}
    ft = wobble(t, freq=2.2, decay=4.5)
    return layer(p, {"top": {"loc": (0.045 * ft, 0, 0), "rot": [("y", 7 * ft)]},
                     "body": {"squash": 1 - 0.05 * wobble(t, freq=2.2, decay=5, ) ** 2 - 0.03 * ft,
                              "rot": [("y", 2.5 * ft)]}})


make_action("stop", 0.7, stop, fps=60, cyclic=False)


# ---------------------------------------------------------------- wave (loved: keep the feel)
def wave(t):
    env = max(0.0, min(1.0, t / 0.2, (1 - t) / 0.2))
    active = 0.2 < t < 0.8
    flap = 18 * math.sin(TAU * 3 * t) if active else 0
    hop = abs(math.sin(TAU * 3 * t)) if active else 0
    return {
        "body": {"loc": (0, 0, 0.02 * hop * env),
                 "rot": [("y", -6 * env + 3 * env * math.sin(TAU * 3 * t))],
                 "squash": 1 + env * (0.02 + 0.07 * (hop - 0.5))},
        "top": {"loc": (-0.012 * env * math.sin(TAU * 3 * t - 0.9), 0, 0),
                "rot": [("y", -3 * env * math.sin(TAU * 3 * t - 0.9))]},
        **arms(env * 68 + flap * env, env * (12 + 8 * hop)),
        **lids(0.35 * env),
    }


make_action("wave", 2.0, wave, cyclic=False)


# ---------------------------------------------------------------- jump (loved; now with a real landing)
def jump(t):
    crouch = math.sin(math.pi * seg(t, 0.0, 0.16))
    up = seg(t, 0.16, 0.46)
    air = math.sin(math.pi * up)
    land_u = seg(t, 0.46, 1.0)
    impact = math.sin(math.pi * seg(t, 0.46, 0.56))
    ring = wobble(land_u, freq=2.6, decay=5.0)
    lift = 0.17 * air
    stretch = 0.12 * math.sin(math.pi * min(1.0, up * 1.6)) if 0 < up < 0.62 else 0
    sp = {
        "body": {"loc": (0, 0, lift),
                 "squash": 1 - 0.15 * crouch + stretch - 0.16 * impact + 0.06 * ring},
        "top": {"loc": (0, 0.012 * ring, 0), "rot": [("x", -4 * ring)]},
        **arms(65 * air - 14 * crouch - 18 * impact + 10 * ring, 65 * air - 14 * crouch - 18 * impact + 10 * ring),
        **lids(0.4 * air),
    }
    for name in LEGS:
        sp[name] = {"loc": (0, 0, lift * 0.95)}
    return sp


make_action("jump", 1.6, jump, cyclic=False)

# ---------------------------------------------------------------- working
THINK_S = 3.2


def think(t):
    rock = math.sin(TAU * t)
    return {
        "body": {"rot": [("y", 4 * rock)], "squash": 1 + 0.012 * math.sin(2 * TAU * t)},
        "top": {"loc": (-0.01 * rock, 0, 0), "rot": [("y", -3 * math.sin(TAU * t - 0.5))]},
        **arms(-5, 35 + 12 * max(0, math.sin(TAU * 4 * t)), fwd_r=10),
        **lids(max(0.45, blink(t, THINK_S, [2.0]))),
    }


make_action("think", THINK_S, think)

TALK_S = 1.6
random.seed(5)
SYL = [random.uniform(0.4, 1.0) for _ in range(8)]


def talk(t):
    s = SYL[int(t * 8) % 8] * math.sin(TAU * 8 * t)
    return {
        "body": {"squash": 1 + 0.045 * s, "rot": [("y", 2 * math.sin(TAU * t))]},
        "top": {"loc": (0.006 * math.sin(TAU * 2 * t), 0, 0), "rot": [("x", 2.5 * s)]},
        **arms(25 + 15 * math.sin(TAU * 2 * t), 10 + 12 * math.sin(TAU * 2 * t + 2)),
        **lids(blink(t, TALK_S, [1.2])),
    }


make_action("talk", TALK_S, talk)


# type (Edit/Write): hunched over a keyboard, arms tapping, a nod per burst
def type_(t):
    tap_l = max(0, math.sin(TAU * 4 * t))
    tap_r = max(0, -math.sin(TAU * 4 * t))
    return {
        "body": {"rot": [("x", 3)], "squash": 1 - 0.012 * (tap_l + tap_r)},
        "top": {"rot": [("x", 6 + 2 * math.sin(TAU * 2 * t))], "loc": (0, -0.012, -0.004 * (tap_l + tap_r))},
        **arms(-22 + 16 * tap_l, -22 + 16 * tap_r, fwd_l=35, fwd_r=35),
        **lids(0.25),
    }


make_action("type", 1.0, type_)

READ_S = 3.0


# read (Read/Grep/Glob): leaning in, eyes narrowed, scanning lines left to
# right with a quick carriage return, one arm "scrolling"
def read(t):
    line = (t * 3) % 1.0
    scan = -1 + 2 * smooth(line / 0.8) if line < 0.8 else 1 - 2 * smooth((line - 0.8) / 0.2)
    return {
        "body": {"rot": [("x", 4), ("z", -6 * scan)], "squash": 1 + 0.008 * math.sin(TAU * 3 * t)},
        "top": {"loc": (0.012 * scan, -0.016, 0), "rot": [("x", 5)]},
        **arms(-8, 22 + 6 * math.sin(TAU * 6 * t), fwd_r=30),
        **lids(max(0.38, blink(t, READ_S, [1.9]))),
    }


make_action("read", READ_S, read)


# build (Bash): hammering away. Raise, slam, squash on impact, the top recoils.
def build(t):
    u = (t * 2) % 1.0                     # two hits per loop
    if u < 0.55:
        arm = 85 * smooth(u / 0.55)       # wind up
        impact = 0.0
    elif u < 0.68:
        arm = 85 - 105 * ((u - 0.55) / 0.13) ** 2  # slam
        impact = 0.0
    else:
        arm = -20 + 20 * smooth((u - 0.68) / 0.32)
        impact = math.exp(-9 * (u - 0.68)) * (1 if u >= 0.68 else 0)
    return {
        "body": {"rot": [("y", -3 + 2 * impact)], "squash": 1 - 0.07 * impact},
        "top": {"loc": (-0.02 * impact, 0, 0), "rot": [("y", -6 * impact)]},
        **arms(arm, -6, fwd_l=20),
        **lids(0.2 + 0.5 * impact),
    }


make_action("build", 1.2, build)

SEARCH_S = 3.0


# search (WebSearch/WebFetch/Agent): hand over the brow, turning to look around
def search(t):
    look = math.sin(TAU * t)
    return {
        "base": {"rot": [("z", 22 * look)]},
        "body": {"rot": [("x", 3)], "squash": 1 + 0.01 * math.sin(TAU * 2 * t)},
        "top": {"loc": (0, -0.01, 0), "rot": [("y", -3 * math.cos(TAU * t))]},
        **arms(118, -4, fwd_l=25),
        **lids(max(0.3, blink(t, SEARCH_S, [0.7]))),
    }


make_action("search", SEARCH_S, search)

# ---------------------------------------------------------------- idle hobbies
DANCE_S = 4.0          # two bars at 120 bpm


def dance(t):
    beat = t * 8                              # 8 beats per loop
    b = beat % 1.0
    side = math.sin(TAU * t * 2)              # sway left/right each bar half
    bounce = abs(math.sin(math.pi * beat))
    hop = 0.0
    spin = 0.0
    if 5 <= beat < 6.5:                        # hop-spin on beats 6-7
        u = (beat - 5) / 1.5
        spin = 360 * smooth(u)
        hop = 0.06 * math.sin(math.pi * u)
    disco = beat < 4
    sp = {
        "base": {"rot": [("z", spin)]},
        "body": {"loc": (0.022 * side, 0, 0.012 * bounce + hop),
                 "rot": [("y", -5 * side)],
                 "squash": 1 + 0.05 * (bounce - 0.5) - 0.05 * math.exp(-10 * b)},
        "top": {"loc": (-0.02 * math.sin(TAU * t * 2 - 0.9), 0, 0),
                "rot": [("y", 6 * math.sin(TAU * t * 2 - 0.9))]},
        **(arms(70 + 25 * math.sin(math.pi * beat), -10, fwd_l=10) if disco and int(beat) % 2 == 0 else
           arms(-10, 70 + 25 * math.sin(math.pi * beat), fwd_r=10) if disco else
           arms(45 + 20 * bounce, 45 + 20 * bounce)),
        **lids(0.4),
    }
    for k, name in enumerate(LEG_ORDER):
        lift = 0.018 * max(0, math.sin(math.pi * beat + k * math.pi / 2)) if not hop else 0
        sp[name] = {"loc": (0, 0, lift + hop)}
    return sp


make_action("dance", DANCE_S, dance)

# moon: sit down, lean back and gaze up to the upper right where the moon hangs
MOON_POSE = layer(SIT, {
    "base": {"rot": [("z", 16)]},
    "body": {"rot": [("x", -9)]},
    "top": {"rot": [("x", -9)], "loc": (0, 0.01, 0)},
    **arms(-14, -14), **lids(0.22),
})
MOON_S = 5.0


def moon(t):
    br = math.sin(TAU * t)
    sigh = math.sin(math.pi * seg(t, 0.55, 0.8))     # one slow happy sigh
    return layer(MOON_POSE, {
        "body": {"squash": 1 + 0.012 * br + 0.035 * sigh},
        "top": {"rot": [("x", -3 * sigh), ("y", 1.5 * math.sin(TAU * t + 1))]},
        **lids(max(0.22, blink(t, MOON_S, [1.6], dur=0.4), 0.5 * sigh)),
    })


def sit_in(pose, secs, anticip=0.04):
    """Get from rest into a seated pose: small anticipation, drop, overshoot."""
    def fn(t):
        a = back_out(seg(t, 0.15, 0.85), 1.4)
        drop = math.sin(math.pi * seg(t, 0.55, 0.9))
        p = blend(REST, pose, a)
        pre = math.sin(math.pi * seg(t, 0.0, 0.3))
        return layer(p, {"body": {"squash": (1 + anticip * pre) * (1 - 0.05 * drop)}})
    return fn


def sit_out(pose, secs):
    """Pop back up from a seated pose with a little hop and wobble."""
    def fn(t):
        a = smooth(seg(t, 0.0, 0.55))
        p = blend(pose, REST, a)
        hop = math.sin(math.pi * seg(t, 0.25, 0.6))
        ring = wobble(seg(t, 0.6, 1.0), freq=2.0, decay=5)
        p = layer(p, {"body": {"loc": (0, 0, 0.03 * hop), "squash": 1 + 0.06 * hop + 0.04 * ring},
                      "top": {"loc": (0.012 * ring, 0, 0)}})
        for name in LEGS:
            p[name] = {"loc": (0, 0, 0.025 * hop)}
        return p
    return fn


make_action("moon_in", 1.2, sit_in(moon(0.0), 1.2), cyclic=False)
make_action("moon", MOON_S, moon)
make_action("moon_out", 0.9, sit_out(moon(0.0), 0.9), cyclic=False)

# grass: crouch beside the tuft to the right and pat it, very content
GRASS_POSE = {
    "body": {"loc": (0, 0, -0.03), "rot": [("y", 9)], "squash": 0.95},
    "top": {"loc": (0.012, 0, 0), "rot": [("y", 4)]},
    **arms(-58, 8), **lids(0.45),
}
GRASS_S = 3.0


def grass(t):
    pat = max(0, math.sin(TAU * 3 * t)) if t < 0.66 else 0.0
    content = math.sin(math.pi * seg(t, 0.68, 1.0))
    return layer(GRASS_POSE, {
        "arm.L": {"rot": arm_raise("L", 14 * pat)},
        "body": {"squash": 1 + 0.015 * pat + 0.03 * content},
        "top": {"rot": [("y", 2 * pat)]},
        **lids(0.45 + 0.4 * content),
    })


def crouch_in(t):
    a = back_out(seg(t, 0.0, 0.8), 1.2)
    return blend(REST, grass(0.0), a)


def crouch_out(t):
    a = smooth(seg(t, 0.0, 0.7))
    ring = wobble(seg(t, 0.55, 1.0), freq=2.2, decay=5)
    return layer(blend(grass(0.0), REST, a), {"top": {"loc": (-0.015 * ring, 0, 0)},
                                              "body": {"squash": 1 + 0.03 * ring}})


make_action("grass_in", 0.8, crouch_in, cyclic=False)
make_action("grass", GRASS_S, grass)
make_action("grass_out", 0.7, crouch_out, cyclic=False)

# nap: a big yawn and stretch, plop down, sleep with slow deep breaths
NAP_POSE = layer(SIT, {"top": {"rot": [("x", 7)], "loc": (0, -0.012, -0.006)},
                       "body": {"rot": [("y", 1.5)]}, **arms(-16, -16), **lids(1.0)})
NAP_S = 4.0


def nap(t):
    br = math.sin(TAU * t)
    return layer(NAP_POSE, {"body": {"squash": 1 + 0.03 * br},
                            "top": {"rot": [("x", 1.5 * br)]}})


def nap_in(t):
    yawn = math.sin(math.pi * seg(t, 0.0, 0.5))
    p = layer(REST, {"body": {"squash": 1 + 0.09 * yawn},
                     "top": {"rot": [("x", -5 * yawn)]},
                     **arms(55 * yawn, 55 * yawn), **lids(0.8 * yawn)})
    a = back_out(seg(t, 0.5, 0.92), 1.3)
    plop = math.sin(math.pi * seg(t, 0.75, 0.95))
    return layer(blend(p, nap(0.0), a), {"body": {"squash": 1 - 0.06 * plop}})


def nap_out(t):
    stretch = math.sin(math.pi * seg(t, 0.35, 0.85))
    p = sit_out(nap(0.0), 1.0)(t)
    return layer(p, {**arms(60 * stretch, 60 * stretch), **lids(0.5 * (1 - seg(t, 0, 0.4)))})


make_action("nap_in", 1.6, nap_in, cyclic=False)
make_action("nap", NAP_S, nap)
make_action("nap_out", 1.1, nap_out, cyclic=False)

rig.animation_data.action = bpy.data.actions["idle"]
try:
    rig.animation_data.action_slot = bpy.data.actions["idle"].slots[0]
except Exception:
    pass

# ---------------------------------------------------------------- props (rendered as separate sprites)

def prop_material(name, color, emit=0.0, rough=0.6):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = look.srgb(color)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = look.srgb(color)
        b.inputs["Emission Strength"].default_value = emit
    return m


props = bpy.data.collections.new("Props")
scene.collection.children.link(props)

# crescent moon: a sphere with a sphere bitten out, hanging up to the right
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.07, segments=48, ring_count=24, location=(0.28, 0.0, 0.70))
moon_ob = bpy.context.active_object
moon_ob.name = "Moon"
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.066, segments=48, ring_count=24, location=(0.315, -0.03, 0.725))
bite = bpy.context.active_object
bo = moon_ob.modifiers.new("Bite", "BOOLEAN")
bo.operation, bo.object = "DIFFERENCE", bite
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
moon_ob.data = bpy.data.meshes.new_from_object(moon_ob.evaluated_get(dg))
moon_ob.modifiers.clear()
bpy.data.objects.remove(bite)
for p in moon_ob.data.polygons:
    p.use_smooth = True
moon_ob.data.materials.append(prop_material("Moon", "#F6E7C1", emit=1.6, rough=0.9))

# grass tuft to the buddy's right, where its arm reaches when crouched
random.seed(11)
M_GRASS = prop_material("Grass", "#6FA34A", rough=0.7)
blades = []
for i in range(30):
    h = random.uniform(0.07, 0.15)
    x = 0.425 + random.uniform(-0.06, 0.06)
    y = -0.06 + random.uniform(-0.05, 0.04)
    bm = bmesh.new()
    w = 0.009
    v = [bm.verts.new((-w, 0, 0)), bm.verts.new((w, 0, 0)),
         bm.verts.new((w * 0.5, 0, h * 0.6)), bm.verts.new((-w * 0.5, 0, h * 0.6)),
         bm.verts.new((0, 0, h))]
    bm.faces.new(v[:4])
    bm.faces.new((v[3], v[2], v[4]))
    me = bpy.data.meshes.new("Blade")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("Blade", me)
    ob.location = (x, y, 0)
    ob.rotation_euler = (random.uniform(-0.25, 0.25), random.uniform(-0.35, 0.35), random.uniform(0, math.pi))
    ob.modifiers.new("Solid", "SOLIDIFY").thickness = 0.003
    me.materials.append(M_GRASS)
    blades.append(ob)
    coll.objects.link(ob)
for ob in [moon_ob] + blades:
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    props.objects.link(ob)
    ob.hide_render = True             # render_sprites.py shows them one at a time
    if ob is moon_ob:
        ob.visible_shadow = False     # no stray shadow on the floor far below it
    ob["prop"] = "moon" if ob is moon_ob else "grass"

# ---------------------------------------------------------------- stage

look.apply(look.LOOK, scene)          # creates and places the lights
world_lights = [o for o in bpy.data.objects if o.type == "LIGHT"]

world = bpy.data.worlds.new("World")
scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
look.apply(look.LOOK, scene)          # again, now that the world exists

floor = box_object("ShadowCatcher", (0, 0, -0.005), (6, 6, 0.01), material("Floor", "#808080"), bevel=0)
floor.is_shadow_catcher = True

target = bpy.data.objects.new("CamTarget", None)
coll.objects.link(target)
target.location = (0, 0, 0.3)
cam_data = bpy.data.cameras.new("Cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = 1.05
cam = bpy.data.objects.new("Cam", cam_data)
coll.objects.link(cam)
az, el = math.radians(14), math.radians(1)   # eye level: looking down made it look glum
cam.location = (8 * math.sin(az), -8 * math.cos(az), 0.3 + 8 * math.tan(el))
tc = cam.constraints.new("TRACK_TO")
tc.target = target
tc.track_axis = "TRACK_NEGATIVE_Z"
tc.up_axis = "UP_Y"
scene.camera = cam

scene.render.engine = "CYCLES"
scene.cycles.samples = 96
scene.cycles.use_denoising = True
scene.render.film_transparent = True
scene.render.resolution_x = scene.render.resolution_y = 768
scene.render.fps = 60
scene.frame_start, scene.frame_end = 1, 120
# read by the sprite pipeline so the overlay moves at the walk cycle's speed;
# the camera is turned 14 degrees, so world X shortens on screen by cos(az)
scene["walk_speed_mps"] = WALK_SPEED * math.cos(az)
scene["px_per_m"] = 768 / cam_data.ortho_scale

bpy.ops.wm.save_as_mainfile(filepath=OUT)
print("SAVED", OUT, "objects:", len(bpy.data.objects), "actions:", sorted(a.name for a in bpy.data.actions))
