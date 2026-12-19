#!/bin/bash
# Record a demo video: a temporary empty virtual desktop, a simulated Claude Code
# session in Konsole, the buddy reacting to it. Records the bottom-right quarter
# of the screen at 60 fps, no audio, no cursor. KDE Plasma 6 + gpu-screen-recorder.
#   SCREEN=3840x2160 ./demo/run.sh      (your screen size; default 3840x2160)
# Run it from a terminal on another virtual desktop, or via
#   systemd-run --user --collect ./demo/run.sh
# Output: ~/Videos/claude-buddy-demo.mp4, log in /tmp/buddy-demo.log
set -u
D="$(cd "$(dirname "$0")" && pwd)"
export SCREEN="${SCREEN:-3840x2160}"
SW=${SCREEN%x*}; SH=${SCREEN#*x}
REGION="$((SW / 2))x$((SH / 2))+$((SW / 2))+$((SH / 2))"
OUT="$HOME/Videos/claude-buddy-demo.mp4"
CFG="$HOME/.local/share/claude-buddy/buddy/config.json"
exec > /tmp/buddy-demo.log 2>&1
rm -f /tmp/buddy-demo.done /tmp/buddy-demo-raw.mp4
mkdir -p "$HOME/Videos" "$HOME/.local/share/konsole"
cp "$D/BuddyDemo.profile" "$HOME/.local/share/konsole/"
[ -f "$CFG" ] && cp "$CFG" "$CFG.bak-demo"

cleanup() {
    [ -n "${GSR:-}" ] && kill -INT "$GSR" 2>/dev/null && wait "$GSR"
    python3 "$D/kwin_demo.py" stop
    rm -f "$CFG" "$HOME/.local/share/konsole/BuddyDemo.profile"
    [ -f "$CFG.bak-demo" ] && mv "$CFG.bak-demo" "$CFG"
    systemctl --user restart claude-buddy.service
}
trap cleanup EXIT

sleep 16   # let recent events age out: a restarted buddy replays the last 15 s
# scripted run: no random pastimes, wandering, napping or busy timeouts
echo '{"hobby_after": 100000, "sleep_after": 100000, "busy_timeout": 100000, "wander": false}' > "$CFG"
systemctl --user restart claude-buddy.service
python3 "$D/kwin_demo.py" start
sleep 3
gpu-screen-recorder -w region -region "$REGION" -f 60 -cursor no -k h264 -q very_high \
    -o /tmp/buddy-demo-raw.mp4 &
GSR=$!
sleep 1.5
konsole --profile BuddyDemo --hide-menubar --hide-tabbar --separate -e python3 "$D/tui.py" &
for i in $(seq 1 200); do [ -f /tmp/buddy-demo.done ] && break; sleep 1; done
sleep 1
kill -INT "$GSR"; wait "$GSR"; GSR=
# constant 60 fps, web-friendly
ffmpeg -nostdin -v error -y -i /tmp/buddy-demo-raw.mp4 -vf fps=60 -c:v libx264 -preset slow -crf 20 \
    -pix_fmt yuv420p -movflags +faststart -an "$OUT" && rm -f /tmp/buddy-demo-raw.mp4
echo "DONE $OUT"
