#!/usr/bin/env python3
"""Demo helpers: `start` makes and shows an empty virtual desktop and loads a
script that places the demo terminal; `stop` undoes both."""
import json, os, sys, time
from pathlib import Path
import dbus

STATE = Path("/tmp/buddy-demo-state.json")
SW, SH = (int(v) for v in os.environ.get("SCREEN", "3840x2160").split("x"))
GEOM = dict(x=SW // 2 + 70, y=SH // 2 + 25, width=1320, height=545)   # top-left of the recorded quarter
bus = dbus.SessionBus()
vdm_obj = bus.get_object("org.kde.KWin", "/VirtualDesktopManager")
vdm = dbus.Interface(vdm_obj, "org.kde.KWin.VirtualDesktopManager")
props = dbus.Interface(vdm_obj, "org.freedesktop.DBus.Properties")
scripting = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
IFACE = "org.kde.KWin.VirtualDesktopManager"

PLACE = """
workspace.windowAdded.connect(function (w) {
    if (w.resourceClass.indexOf("konsole") < 0) return;
    w.frameGeometry = {x: %(x)d, y: %(y)d, width: %(width)d, height: %(height)d};
});
""" % GEOM


def desktops():
    return [(str(d[1]), str(d[2])) for d in props.Get(IFACE, "desktops")]   # (id, name)


if sys.argv[1] == "start":
    prev = str(props.Get(IFACE, "current"))
    vdm.createDesktop(dbus.UInt32(len(desktops())), "Buddy demo")
    time.sleep(0.5)
    new = [i for i, n in desktops() if n == "Buddy demo"][-1]
    props.Set(IFACE, "current", new)
    js = Path("/tmp/buddy-demo-place.js")
    js.write_text(PLACE)
    if scripting.isScriptLoaded("buddy-demo-place"):
        scripting.unloadScript("buddy-demo-place")
    sid = scripting.loadScript(str(js), "buddy-demo-place", signature="ss")
    dbus.Interface(bus.get_object("org.kde.KWin", f"/Scripting/Script{int(sid)}"), "org.kde.kwin.Script").run()
    STATE.write_text(json.dumps({"prev": prev, "new": new}))
else:
    st = json.loads(STATE.read_text())
    props.Set(IFACE, "current", st["prev"])
    time.sleep(0.6)
    vdm.removeDesktop(st["new"])
    if scripting.isScriptLoaded("buddy-demo-place"):
        scripting.unloadScript("buddy-demo-place")
    STATE.unlink()
