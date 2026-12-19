#!/usr/bin/env python3
"""Claude desktop buddy.

Claude's block creature lives on top of the KDE panel. It reacts to Claude
Code hook events appended (one JSON object per line) to
~/.cache/claude-buddy/events.jsonl:

    {"ts": 1734567890.1, "event": "tool", "tool": "Edit", "text": "Editing build.py"}

Events: session_start, prompt, tool, stop, notify, session_end, wave, plus
for demos and scripting: {"event": "hobby", "name": "dance", "duration": 8}
and {"event": "goto", "x": 3000} (screen x).

While Claude works, the animation follows the tool (typing for edits, reading
for searches through files, hammering for shell commands, looking around for
web searches). When nothing is going on it finds things to do: a little dance,
gazing at the moon, touching grass, a nap.

Smooth motion: the window is a fixed transparent strip along the panel and
never moves. The buddy is painted into it at whole-pixel positions from a
monotonic clock ticking at ~240 Hz (repainting only when something changed),
so position and animation frame always land in the same buffer. (Moving an X window every tick put the move and the repaint on
different compositor frames, which was the walk jitter.)

Runs under XWayland (QT_QPA_PLATFORM=xcb): Wayland clients can't place their
own windows. A tiny KWin script reports the pointer so it can notice you.
"""
import json
import math
import os
import random
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

import numpy as np
from PySide6.QtCore import QByteArray, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetrics, QIcon, QImage,
                           QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

HERE = Path(__file__).resolve().parent
DEFAULTS = {
    "sprites": str(HERE.parent / "sprites"),
    "region_width": 1500,      # how far from the right edge the buddy roams (px)
    "right_margin": 40,        # keep clear of the screen edge when parked
    "ground_offset": 52,       # px from the screen bottom up to where the feet stand
    "bubble_area": 170,        # headroom above the sprite for speech bubbles
    "sleep_after": 300,        # seconds without events before napping for real
    "hide_after": 1800,        # seconds without events before walking off
    "busy_timeout": 120,       # think/work with no new event falls back to idle
    "hobby_after": 20,         # idle this long before pastimes start (s)
    "hobby_gap": [35, 110],    # seconds between pastimes
    "cursor": True,            # react to the pointer
    "wander": True,            # stroll around on its own when idle
    "start_visible": False,
}
CFG = dict(DEFAULTS)
if (HERE / "config.json").exists():
    CFG.update(json.loads((HERE / "config.json").read_text()))

EVENTS = Path("~/.cache/claude-buddy/events.jsonl").expanduser()
TICK_MS = 4                    # ~240 Hz while walking: whole-pixel steps land on the right refresh
WORK_DWELL = 4                 # min seconds per work animation
FX_MS = 16                     # stars and z's only need 60 Hz
MOON_SHIFT = QPointF(70, -75)  # hang the moon higher in the sky than where it was rendered

# which work animation a tool gets
TOOL_ANIM = {
    "Edit": "type", "MultiEdit": "type", "Write": "type", "NotebookEdit": "type",
    "Read": "read", "Grep": "read", "Glob": "read",
    "Bash": "build",
    "WebSearch": "search", "WebFetch": "search", "Agent": "search", "Task": "search",
}
# pastimes: (weight, min s, max s, opening line)
HOBBIES = {
    "dance": (3, 8, 14, ["♪ ♫", "Dance break!", "♫"]),
    "moon":  (2, 14, 24, ["Pretty moon tonight…", "Look at that moon.", None]),
    "grass": (2, 10, 16, ["Touching grass.", "Grass is nice.", None]),
    "nap":   (2, 20, 40, [None]),
}


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ sprites

def decode(data):
    return QImage.fromData(data, "PNG").convertToFormat(QImage.Format_ARGB32_Premultiplied)


class Sprites:
    """Frames stay as PNG bytes in memory; only the frame on screen is decoded."""

    def __init__(self, root: Path):
        man = json.loads((root / "manifest.json").read_text())
        self.meta = man["actions"]
        self.walk_speed = man["walk_speed_px_s"]
        self.w, self.h = man["size"]
        self.frames = {a: [QByteArray((root / a / f"{i:04d}.png").read_bytes()) for i in range(m["frames"])]
                       for a, m in self.meta.items()}
        self.props = {}
        for name, p in man.get("props", {}).items():
            self.props[name] = (decode(QByteArray((root / "props" / f"{name}.png").read_bytes())),
                                QPointF(*p["offset"]))
        # feet line and head top from the rest pose (opaque pixels only, so the
        # soft shadow doesn't count)
        img = QImage.fromData(self.frames["idle"][0], "PNG").convertToFormat(QImage.Format_RGBA8888)
        alpha = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes()).reshape(img.height(), img.width(), 4)[:, :, 3]
        rows = np.nonzero((alpha > 240).any(axis=1))[0]
        self.head_y, self.feet_y = int(rows[0]), int(rows[-1])
        cols = np.nonzero((alpha > 240).any(axis=0))[0]
        self.body_x0, self.body_x1 = int(cols[0]), int(cols[-1])
        self._key, self._img = None, None

    def has(self, action):
        return action in self.meta

    def loops(self, action):
        return self.meta[action]["loop"]

    def duration(self, action):
        return self.meta[action]["frames"] / self.meta[action]["fps"]

    def index(self, action, t):
        n = self.meta[action]["frames"]
        i = int(t * self.meta[action]["fps"])
        return i % n if self.loops(action) else min(i, n - 1)

    def image(self, action, t, mirror=False):
        key = (action, self.index(action, t), mirror)
        if key != self._key:
            img = decode(self.frames[action][key[1]])
            if mirror:
                img = img.flipped(Qt.Horizontal) if hasattr(img, "flipped") else img.mirrored(True, False)
            self._img = img
            self._key = key
        return self._img


# ------------------------------------------------------------------ cursor over D-Bus

def cursor_service(bus, on_cursor, on_occluders):
    import dbus.service

    class CursorService(dbus.service.Object):
        def __init__(self):
            self.name = dbus.service.BusName("org.claude.Buddy", bus)
            super().__init__(bus, "/Buddy")

        @dbus.service.method("org.claude.Buddy")  # no signature: KWin may send ints or doubles
        def Cursor(self, x, y):
            on_cursor(int(x), int(y))

        @dbus.service.method("org.claude.Buddy", in_signature="s")
        def Occluders(self, spec):
            """Popups/menus/notifications on screen: "x,y,w,h;x,y,w,h" (screen px)."""
            rects = []
            for part in str(spec).split(";"):
                try:
                    x, y, w, h = (int(float(v)) for v in part.split(","))
                    rects.append(QRect(x, y, w, h))
                except ValueError:
                    pass
            on_occluders(rects)

    return CursorService()


def load_kwin_script(bus):
    import dbus
    scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
    name = "claude-buddy-cursor"
    if scripting.isScriptLoaded(name):
        scripting.unloadScript(name)
    sid = scripting.loadScript(str(HERE / "cursor.js"), name, signature="ss")  # overloaded method
    dbus.Interface(bus.get_object("org.kde.KWin", f"/Scripting/Script{int(sid)}"), "org.kde.kwin.Script").run()
    return lambda: scripting.unloadScript(name)


# ------------------------------------------------------------------ the buddy

class Buddy(QWidget):
    def __init__(self, sprites: Sprites):
        # Override-redirect on purpose: a managed window touching the panel makes
        # Plasma un-float it. Menus still appear "above" the buddy because
        # cursor.js reports popup rects and paintEvent leaves them unpainted.
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.X11BypassWindowManagerHint | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("Claude buddy")
        self.s = sprites
        self.scr = QApplication.primaryScreen().geometry()
        self.feet_screen = self.scr.bottom() + 1 - CFG["ground_offset"]
        self.roam_lo = self.scr.right() + 1 - CFG["region_width"] + self.s.w / 2
        self.roam_hi = self.scr.right() + 1 - CFG["right_margin"] - self.s.w / 2
        self.offscreen_x = self.scr.right() + 1 + self.s.w / 2 + 10
        # the fixed strip: from left of the roaming range (room for a bubble) to
        # the screen edge, bubble headroom above the sprite
        self.win_x = int(self.roam_lo - self.s.w / 2 - 200)
        self.win_y = self.feet_screen - CFG["bubble_area"] - self.s.feet_y
        self.win_w = self.scr.right() + 1 - self.win_x
        self.win_h = CFG["bubble_area"] + self.s.h
        self.setGeometry(self.win_x, self.win_y, self.win_w, self.win_h)
        self.sprite_top = CFG["bubble_area"]              # sprite y inside the window

        self.font = QFont()
        self.font.setPixelSize(19)
        self.zfont = QFont()
        self.zfont.setBold(True)
        self.state = "hidden"        # hidden | entering | present | leaving
        self.activity = "idle"       # idle | think | work | talk | sleep | hobby
        self.work_anim = "type"
        self.work_next = "type"      # tool calls come in bursts: switch at most every WORK_DWELL s
        self.work_since = 0.0
        self.hobby = None
        self.loop = "idle"           # loop animation currently settled into
        self.queue = []              # transitions and one-shots to play first
        self.anim, self.t = "idle", 0.0
        self.x = float(self.offscreen_x)  # sprite centre, screen coords
        self.facing = -1
        self.target = None
        self.stopping = False
        self.speed_mul = 1.0
        self.pending_greet = None
        now = time.time()
        self.next_wander = now + 5
        self.next_hobby = now + CFG["hobby_after"]
        self.last_event = now
        self.activity_until = None
        self.bubble, self.bubble_until = None, 0.0
        self.events_pos = self.recent_events_start()
        self.cursor = None           # (x, y, time)
        self.hover_since = None
        self.cooldown = {}
        self.dirty = QRect()
        self.last_sig = None
        self.occluded = QRegion()    # window areas covered by menus/popups: don't paint
        self.last_fx = 0.0
        self.clock = time.monotonic()

        self.tick_timer = QTimer(self, timeout=self.tick)
        self.tick_timer.setTimerType(Qt.PreciseTimer)
        self.tick_timer.start(TICK_MS)
        self.poll_timer = QTimer(self, timeout=self.poll_events)
        self.poll_timer.start(250)
        if CFG["start_visible"]:
            self.enter()

    # ------------------------------------------------------------ helpers

    def ready(self, key, seconds):
        """Cooldown gate for behaviours that shouldn't repeat too often."""
        now = time.time()
        if now < self.cooldown.get(key, 0):
            return False
        self.cooldown[key] = now + seconds
        return True

    def sprite_left(self):
        """Sprite's left edge in window coordinates (float, sub-pixel)."""
        return self.x - self.s.w / 2 - self.win_x

    def sprite_rect(self):
        """Opaque body rect on screen (x0, y0, x1, y1)."""
        left = self.x - self.s.w / 2
        top = self.feet_screen - self.s.feet_y
        return (left + self.s.body_x0, top + self.s.head_y, left + self.s.body_x1, self.feet_screen)

    def activity_anim(self):
        return {"idle": "idle", "think": "think", "work": self.work_anim, "talk": "talk",
                "sleep": "nap", "hobby": self.hobby or "idle"}[self.activity]

    def family(self):
        """'moon' for moon_in / moon / moon_out etc."""
        return self.anim.split("_")[0]

    # ------------------------------------------------------------ behaviour

    def enter(self, greet="Hi! I'm here."):
        if self.state in ("present", "entering"):
            return
        self.state = "entering"
        self.x = float(self.offscreen_x)
        self.loop, self.queue = "walk", []
        self.walk_to(self.roam_hi - random.uniform(0, 300))
        self.pending_greet = greet
        self.show()

    def leave(self, farewell="Bye for now!"):
        if self.state in ("hidden", "leaving"):
            return
        self.say(farewell, 3)
        self.set_activity("idle")
        self.target = None
        self.play("wave")
        self.state = "leaving"

    def walk_to(self, x, speed_mul=1.0):
        self.target = float(max(self.roam_lo, min(x, self.offscreen_x)))
        self.speed_mul = speed_mul
        self.stopping = False

    def set_activity(self, activity, duration=None):
        if self.activity == "hobby" and activity != "hobby":
            self.hobby = None
            self.next_hobby = time.time() + random.uniform(*CFG["hobby_gap"])
        self.activity = activity
        self.activity_until = time.time() + duration if duration else None

    def say(self, text, seconds):
        text = " ".join((text or "").split())
        if len(text) > 160:
            text = text[:157].rsplit(" ", 1)[0] + "…"
        self.bubble, self.bubble_until = text or None, time.time() + seconds

    def play(self, oneshot):
        """Play a one-shot; get up first if sitting (moon, nap, grass…)."""
        if not self.queue and self.s.has(self.loop + "_out"):
            self.queue.append(self.loop + "_out")
            self.loop = "idle"
        self.queue.append(oneshot)

    def start_hobby(self, now):
        names = list(HOBBIES)
        name = random.choices(names, weights=[HOBBIES[n][0] for n in names])[0]
        _, lo, hi, lines = HOBBIES[name]
        self.hobby = name
        self.set_activity("hobby", duration=random.uniform(lo, hi))
        line = random.choice(lines)
        if line:
            self.say(line, 3)

    def on_event(self, ev):
        kind, text = ev.get("event"), ev.get("text") or ""
        self.last_event = time.time()
        if kind == "session_end":
            self.leave()
            return
        if self.state == "leaving":      # called back mid-exit: turn around
            self.state, self.pending_greet = "entering", None
            self.queue = []
            self.walk_to(self.roam_hi - random.uniform(0, 300))
        elif self.state == "hidden":
            self.enter(greet="Hi! I'm here." if kind == "session_start" else None)
        if self.activity in ("sleep", "hobby"):
            self.set_activity("idle")
        if kind == "session_start":
            if self.state == "present":
                self.play("wave")
                self.say("Hi! I'm here.", 4)
        elif kind == "prompt":
            self.set_activity("think")
            self.say(text or "Let me think…", 3)
        elif kind == "tool":
            self.work_next = TOOL_ANIM.get(ev.get("tool", ""), "type")
            if self.activity != "work":
                self.work_anim, self.work_since = self.work_next, time.time()
            self.set_activity("work")
            if text:
                self.say(text, 3.5)
        elif kind == "stop":
            self.set_activity("idle")
            self.play("jump")
            self.say(text or "Done!", 8)
            self.next_wander = time.time() + random.uniform(4, 8)
        elif kind == "notify":
            self.set_activity("talk", duration=4)
            self.say(text or "I need you for a sec.", 10)
        elif kind == "wave":
            self.play("wave")
            if text:
                self.say(text, 4)
        elif kind == "hobby" and ev.get("name") in HOBBIES:
            _, lo, hi, _ = HOBBIES[ev["name"]]
            self.hobby = ev["name"]
            self.set_activity("hobby", duration=ev.get("duration") or random.uniform(lo, hi))
            if text:
                self.say(text, 3)
        elif kind == "goto":
            self.walk_to(float(ev.get("x", self.x)))

    @staticmethod
    def recent_events_start(window=15):
        """Start reading at events from the last few seconds: when the hook starts
        the service, the event that woke it shouldn't be skipped."""
        try:
            size = EVENTS.stat().st_size
            with EVENTS.open("rb") as f:
                f.seek(max(0, size - 16384))
                tail = f.read()
        except FileNotFoundError:
            return 0
        pos = size - len(tail)
        cutoff = time.time() - window
        for line in tail.splitlines(keepends=True):
            try:
                if json.loads(line).get("ts", 0) >= cutoff:
                    return pos
            except ValueError:
                pass
            pos += len(line)
        return size

    def poll_events(self):
        try:
            size = EVENTS.stat().st_size
        except FileNotFoundError:
            return
        if size < self.events_pos:   # file was truncated/rotated
            self.events_pos = 0
        if size == self.events_pos:
            return
        with EVENTS.open("rb") as f:
            f.seek(self.events_pos)
            chunk = f.read()
        complete = chunk.rfind(b"\n") + 1  # leave a half-written line for next time
        self.events_pos += complete
        for line in chunk[:complete].splitlines():
            try:
                self.on_event(json.loads(line))
            except (ValueError, AttributeError):
                continue

    def on_cursor(self, x, y):
        self.cursor = (x, y, time.time())

    def on_occluders(self, rects):
        """Menus and popups that should appear on top of the buddy."""
        local = QRegion()
        for r in rects:
            local = local.united(QRegion(r.translated(-self.win_x, -self.win_y)))
        self.occluded = local.intersected(QRegion(self.rect()))
        self.update()   # full repaint: the clip changed

    def react_to_cursor(self, now):
        if not self.cursor or self.state != "present" or self.queue:
            return
        cx, cy, seen = self.cursor
        x0, y0, x1, y1 = self.sprite_rect()
        dx = max(x0 - cx, 0, cx - x1)
        dy = max(y0 - cy, 0, cy - y1)
        dist = (dx * dx + dy * dy) ** 0.5
        if dist == 0:
            self.hover_since = self.hover_since or now
            if now - self.hover_since > 1.2 and self.ready("hover", 30):
                if self.activity in ("sleep", "hobby"):
                    self.set_activity("idle")
                self.play("jump")
                self.say(random.choice(["Hehe, that tickles.", "Hey there!", "Boop."]), 3)
            return
        self.hover_since = None
        busy = self.activity in ("think", "work", "talk")
        if dist < 140 and not busy and self.ready("approach", 90):
            if self.activity == "sleep":
                self.last_event = now - CFG["sleep_after"] / 2  # nap again later
            if self.activity in ("sleep", "hobby"):
                self.set_activity("idle")
            self.target = None
            self.play("wave")
            self.say(random.choice(["Oh, hi!", "Hello!", "Need me?"]), 2.5)
        elif (self.activity == "idle" and self.target is None and now - seen > 2
              and cy > self.scr.bottom() - 400 and abs(cx - self.x) > 200
              and self.roam_lo <= cx <= self.roam_hi and self.ready("follow", 25)):
            # pointer resting near the bottom: wander over for a look
            self.walk_to(cx + (120 if cx < self.x else -120))

    # ------------------------------------------------------------ animation

    def tick(self):
        mono = time.monotonic()
        dt = min(0.1, mono - self.clock)   # a stall shouldn't teleport the buddy
        self.clock = mono
        if self.state == "hidden":
            return
        now = time.time()
        idle_for = now - self.last_event
        if self.activity_until and now > self.activity_until:
            self.set_activity("idle")
        if self.activity in ("think", "work") and idle_for > CFG["busy_timeout"]:
            self.set_activity("idle")
        if self.state == "present":
            if self.activity in ("idle", "hobby") and idle_for > CFG["sleep_after"]:
                self.set_activity("sleep")
            if idle_for > CFG["hide_after"]:
                self.leave("Heading off. Call me when you need me!")
            if (self.activity == "idle" and self.target is None and not self.queue
                    and idle_for > CFG["hobby_after"] and now > self.next_hobby):
                self.start_hobby(now)
        if self.work_next != self.work_anim and now - self.work_since > WORK_DWELL:
            self.work_anim, self.work_since = self.work_next, now
        if CFG["cursor"]:
            self.react_to_cursor(now)

        # settle into the wanted loop, via outro/intro transitions
        want = "walk" if self.target is not None else self.activity_anim()
        if not self.queue and self.loop != want:
            self.queue = [a for a in (self.loop + "_out", want + "_in") if self.s.has(a)]
            self.loop = want
        anim = self.queue[0] if self.queue else self.loop
        if anim != self.anim:
            self.anim, self.t = anim, 0.0

        if self.anim == "walk":
            self.advance_walk(dt)
        else:
            self.t += dt
            if not self.s.loops(self.anim) and self.t >= self.s.duration(self.anim):
                self.finish_oneshot()

        if (CFG["wander"] and self.state == "present" and self.target is None and not self.queue
                and self.activity in ("idle", "work") and now > self.next_wander):
            span = 200 if self.activity == "work" else self.roam_hi - self.roam_lo
            self.walk_to(min(self.roam_hi, max(self.roam_lo, self.x + random.uniform(-span, span))))
            self.next_wander = now + (random.uniform(20, 40) if self.activity == "work"
                                      else random.uniform(6, 15))
        if self.state != "hidden":
            self.schedule_paint()
        # tick fast only while gliding; 60 Hz is plenty for everything else
        interval = TICK_MS if self.anim == "walk" else FX_MS
        if self.tick_timer.interval() != interval:
            self.tick_timer.setInterval(interval)

    def advance_walk(self, dt):
        if not self.stopping:   # while finishing the stride he may pass the target: don't turn round
            self.facing = 1 if self.target > self.x else -1 if self.target < self.x else self.facing
        cycle = self.s.duration("walk")
        before = self.t
        self.t += dt * self.speed_mul
        step = self.s.walk_speed * self.speed_mul * dt
        if not self.stopping:
            d = self.target - self.x
            if abs(d) <= step:
                if self.target >= self.offscreen_x:   # walked off: no need to stop nicely
                    self.x, self.target = self.target, None
                    self.arrived()
                    return
                self.stopping = True               # finish the stride, then stop
            else:
                self.x += step * self.facing
                return
        # keep walking until the cycle wraps, so "stop" starts from walk(0)
        if int(self.t / cycle) > int(before / cycle):
            self.x += step * self.facing * ((cycle - before % cycle) / (self.t - before))
            self.target, self.stopping = None, False
            self.queue = ["stop"] + self.queue
            self.arrived()
        else:
            self.x += step * self.facing

    def finish_oneshot(self):
        if self.queue:
            self.queue.pop(0)
        if self.state == "leaving" and not self.queue and self.target is None:
            self.walk_to(self.offscreen_x, speed_mul=1.6)

    def arrived(self):
        if self.state == "entering":
            self.state = "present"
            self.play("wave")
            if self.pending_greet:
                self.say(self.pending_greet, 4)
        elif self.state == "leaving":
            self.state = "hidden"
            self.bubble = None
            self.queue, self.loop = [], "idle"
            self.hide()

    # ------------------------------------------------------------ painting

    def mirrored(self):
        return self.facing < 0 and self.anim in ("walk", "stop")

    def prop_layout(self):
        """[(name, image, target rect, opacity)] for the current pastime."""
        fam = self.family()
        if fam not in self.s.props or fam not in ("moon", "grass"):
            return []
        img, off = self.s.props[fam]
        u = min(1.0, self.t / max(0.01, self.s.duration(self.anim)))
        k = {"in": u, "out": 1 - u}.get(self.anim.rsplit("_", 1)[-1], 1.0)
        left = self.sprite_left()
        if fam == "moon":
            off = off + MOON_SHIFT
        r = QRectF(left + off.x(), self.sprite_top + off.y(), img.width(), img.height())
        if fam == "grass":   # sprouts up and sinks back down
            h = r.height() * k
            r = QRectF(r.x(), r.bottom() - h, r.width(), h)
            return [(fam, img, r, min(1.0, k * 3))]
        return [(fam, img, r, k)]

    def bubble_layout(self):
        fm = QFontMetrics(self.font)
        pad, max_w = 16, 456
        r = fm.boundingRect(QRect(0, 0, max_w - 2 * pad, 400), Qt.TextWordWrap, self.bubble)
        bw, bh = r.width() + 2 * pad, r.height() + 2 * pad - 4
        cx = self.sprite_left() + self.s.w / 2
        tip_y = self.sprite_top + self.s.head_y - 8
        vis_hi = self.win_w   # the strip ends at the screen edge
        bx = max(6, min(cx - bw / 2, vis_hi - bw - 6))
        by = max(4, tip_y - 18 - bh)
        tx = max(bx + 22, min(cx, bx + bw - 22))
        return QRectF(bx, by, bw, bh), tx, pad

    def schedule_paint(self):
        """Repaint only what changed: last frame's area plus this frame's."""
        now = time.time()
        bubble_on = bool(self.bubble) and now < self.bubble_until + 0.1
        sig = (self.anim, self.s.index(self.anim, self.t), self.mirrored(), round(self.sprite_left()),
               bubble_on and self.bubble, bubble_on and int(min(1.0, (self.bubble_until - now) / 0.4) * 20))
        fx = self.family() in ("moon", "nap") and time.monotonic() - self.last_fx > FX_MS / 1000
        if sig == self.last_sig and not fx:
            return                      # nothing on screen would change
        self.last_sig = sig
        if fx:
            self.last_fx = time.monotonic()
        left = round(self.sprite_left())
        area = QRect(left - 2, self.sprite_top - 2, self.s.w + 5, self.s.h + 4)
        for _, img, r, _ in self.prop_layout():
            area = area.united(r.toAlignedRect().adjusted(-40, -40, 40, 40))
        if self.bubble and time.time() < self.bubble_until + 0.1:
            r, _, _ = self.bubble_layout()
            area = area.united(r.toAlignedRect().adjusted(-4, -4, 4, 24))
        if self.family() == "nap":
            area = area.united(QRect(left + self.s.w // 2, 0, self.s.w // 2 + 60, self.sprite_top + self.s.head_y))
        self.update(area.united(self.dirty))
        self.dirty = area

    def paintEvent(self, _):
        p = QPainter(self)
        if not self.occluded.isEmpty():
            p.setClipRegion(QRegion(self.rect()).subtracted(self.occluded))
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        props = self.prop_layout()
        for name, img, r, k in props:
            if name == "moon":
                self.paint_moon(p, img, r, k)
        self.paint_sprite(p)
        for name, img, r, k in props:
            if name == "grass":
                p.setOpacity(k)
                p.drawImage(r, img, QRectF(0, 0, img.width(), r.height()))  # tips first
                p.setOpacity(1.0)
        if self.family() == "nap":
            self.paint_zzz(p)
        if self.bubble and time.time() < self.bubble_until:
            self.paint_bubble(p)
        p.end()

    def paint_sprite(self, p):
        """Whole pixels only: blending between two positions made the edges
        shimmer half-transparent while walking."""
        img = self.s.image(self.anim, self.t, self.mirrored())
        p.drawImage(round(self.sprite_left()), self.sprite_top, img)

    def paint_moon(self, p, img, r, k):
        c = r.center()
        glow = QRadialGradient(c, r.width() * 1.1)
        glow.setColorAt(0, QColor(255, 236, 190, int(70 * k)))
        glow.setColorAt(1, QColor(255, 236, 190, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(c, r.width() * 1.1, r.width() * 1.1)
        # a few twinkling stars around it
        tw = time.monotonic()
        for i, (dx, dy, s) in enumerate(((-1.3, -0.2, 5), (1.0, -0.9, 4), (-0.6, -1.1, 3), (1.4, 0.5, 3))):
            a = k * (0.55 + 0.45 * math.sin(tw * 2.2 + i * 1.7))
            sc = QPointF(c.x() + dx * r.width(), c.y() + dy * r.height())
            p.setBrush(QColor(255, 244, 214, int(230 * a)))
            star = QPainterPath()
            star.moveTo(sc.x(), sc.y() - s)
            star.quadTo(sc, QPointF(sc.x() + s, sc.y()))
            star.quadTo(sc, QPointF(sc.x(), sc.y() + s))
            star.quadTo(sc, QPointF(sc.x() - s, sc.y()))
            star.quadTo(sc, QPointF(sc.x(), sc.y() - s))
            p.drawPath(star)
        p.setOpacity(k)
        p.drawImage(r, img)
        p.setOpacity(1.0)

    def paint_zzz(self, p):
        """Little z's drifting up from the sleeping buddy."""
        if self.anim == "nap_in" and self.t < self.s.duration("nap_in") * 0.8:
            return
        base_x = self.sprite_left() + self.s.w * 0.62
        base_y = self.sprite_top + self.s.head_y
        tw = time.monotonic()
        for i in range(3):
            u = ((tw / 2.4) + i / 3) % 1.0
            size = 14 + 14 * u
            self.zfont.setPixelSize(int(size))
            p.setFont(self.zfont)
            alpha = int(255 * min(1.0, u * 4) * (1 - u))
            x = base_x + 40 * u + 8 * math.sin(u * 6 + i)
            y = base_y - 10 - 110 * u
            p.setPen(QColor(250, 249, 245, alpha))
            p.drawText(QPointF(x + 1.5, y + 1.5), "z")
            p.setPen(QColor(0xD9, 0x77, 0x57, alpha))
            p.drawText(QPointF(x, y), "z")

    def paint_bubble(self, p):
        fade = min(1.0, (self.bubble_until - time.time()) / 0.4)
        p.setOpacity(max(0.0, fade))
        rect, tx, pad = self.bubble_layout()
        bx, by, bw, bh = rect.x(), rect.y(), rect.width(), rect.height()
        path = QPainterPath()
        path.addRoundedRect(rect, 14, 14)
        tail = QPainterPath()
        tail.moveTo(tx - 11, by + bh - 1)
        tail.lineTo(tx + 3, by + bh + 16)
        tail.lineTo(tx + 11, by + bh - 1)
        tail.closeSubpath()
        path = path.united(tail)
        p.setPen(QPen(QColor("#D97757"), 2.5))
        p.setBrush(QColor(250, 249, 245, 245))
        p.drawPath(path)
        p.setPen(QColor("#141413"))
        p.setFont(self.font)
        p.drawText(QRectF(bx + pad, by + pad - 2, bw - 2 * pad, bh - 2 * pad + 4),
                   Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignVCenter, self.bubble)
        p.setOpacity(1.0)


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setDesktopFileName("claude-buddy")
    t0 = time.time()
    sprites = Sprites(Path(CFG["sprites"]).expanduser())
    buddy = Buddy(sprites)
    log(f"loaded sprites in {time.time() - t0:.1f}s")

    cleanup = []
    if CFG["cursor"]:
        try:
            import dbus
            from dbus.mainloop.glib import DBusGMainLoop
            DBusGMainLoop(set_as_default=True)
            bus = dbus.SessionBus()
            buddy.cursor_service = cursor_service(bus, buddy.on_cursor, buddy.on_occluders)
            cleanup.append(load_kwin_script(bus))
        except Exception as e:  # a nicety; never let it stop the buddy
            log("cursor tracking unavailable:", e)

    icon = QImage.fromData(sprites.frames["idle"][0], "PNG")
    tray = QSystemTrayIcon(QIcon(QPixmap.fromImage(icon)), app)
    tray.setToolTip("Claude buddy")
    menu = QMenu()
    menu.addAction(QAction("Show / hide", menu, triggered=lambda: buddy.leave()
                           if buddy.state in ("present", "entering") else buddy.enter()))
    menu.addAction(QAction("Wave", menu, triggered=lambda: buddy.on_event({"event": "wave", "text": "Hello!"})))
    pastimes = menu.addMenu("Pastime")
    for name in HOBBIES:
        def go(_=False, n=name):
            if buddy.state != "present":
                return
            buddy.hobby = n
            buddy.set_activity("hobby", duration=random.uniform(*HOBBIES[n][1:3]))
        pastimes.addAction(QAction(name.capitalize(), pastimes, triggered=go))
    menu.addAction(QAction("Quit", menu, triggered=app.quit))
    tray.setContextMenu(menu)
    tray.show()
    code = app.exec()
    for fn in cleanup:
        try:
            fn()
        except Exception:
            pass
    sys.exit(code)


if __name__ == "__main__":
    main()
