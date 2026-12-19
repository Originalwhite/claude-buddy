// KWin script for the Claude buddy.
// 1. Report the pointer position over D-Bus: XWayland apps can't see the
//    pointer over Wayland windows, KWin can. Throttled to ~20 updates/s.
// 2. Report popup/menu/notification rects so they appear above the buddy.
var last = 0;
workspace.cursorPosChanged.connect(function () {
    var now = Date.now();
    if (now - last < 50) {
        return;
    }
    last = now;
    var p = workspace.cursorPos;
    callDBus("org.claude.Buddy", "/Buddy", "org.claude.Buddy", "Cursor", Math.round(p.x), Math.round(p.y));
});

// Popups, menus, applet popups and notifications should appear above the
// buddy, but the buddy is override-redirect (a managed window would make the
// floating panel stop floating), so it's always on top. Instead, tell it where
// those windows are and it leaves those areas unpainted.
var occluders = [];

function isOccluder(w) {
    return w && (w.popupWindow || w.appletPopup || w.notification || w.criticalNotification
                 || w.onScreenDisplay || w.dropdownMenu || w.popupMenu || w.tooltip)
        && w.caption !== "Claude buddy";
}

function report() {
    var parts = [];
    for (var i = 0; i < occluders.length; i++) {
        var w = occluders[i];
        if (w.hidden || w.minimized) continue;
        var g = w.frameGeometry;
        parts.push([Math.round(g.x), Math.round(g.y), Math.round(g.width), Math.round(g.height)].join(","));
    }
    callDBus("org.claude.Buddy", "/Buddy", "org.claude.Buddy", "Occluders", parts.join(";"));
}

function track(w) {
    if (!isOccluder(w) || occluders.indexOf(w) >= 0) return;
    occluders.push(w);
    w.frameGeometryChanged.connect(report);
    report();
}

function untrack(w) {
    var i = occluders.indexOf(w);
    if (i < 0) return;
    occluders.splice(i, 1);
    report();
}

workspace.windowAdded.connect(track);
workspace.windowRemoved.connect(untrack);
workspace.windowList().forEach(track);
report();
