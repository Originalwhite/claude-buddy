# Claude buddy

A little 3D version of the Claude Code block creature that lives on top of your
taskbar and reacts to what Claude Code is doing.

![demo](docs/demo.gif)

**[Watch the 2-minute demo video](https://github.com/Originalwhite/claude-buddy/raw/main/docs/demo.mp4)**: a
(simulated) Claude Code session adding a feature, with the buddy reacting to every
step, then passing the time.


https://github.com/user-attachments/assets/9f2a6a88-0fec-4fae-a192-07ccea4ef07c


> Unofficial fan project. Not affiliated with or endorsed by Anthropic. Claude and
> the Claude Code mascot belong to Anthropic.

## What it does

- **Follows your Claude Code session** through hooks: it walks in when a session
  starts, thinks while you prompt, jumps and shows Claude's reply in a speech bubble
  when it's done, and walks off when the session ends.
- **Works differently per tool**: typing for edits, scanning lines when reading or
  grepping files, hammering for shell commands, looking around for web searches and
  subagents.
- **Has a life of its own when idle**: a little dance, gazing at the moon, touching
  grass, a nap. After a long quiet spell it sleeps, and eventually heads off.
- **Notices you**: waves when your pointer comes close, giggles when you hover over
  it, and sometimes wanders over to a resting pointer.
- **Gets out of the way**: click-through, and menus, tooltips and notifications are
  drawn over it.

![poses](docs/poses.png)

## Requirements

- Linux desktop. Best on **KDE Plasma 6** (Wayland or X11): a small KWin script
  gives it the pointer position and the menu/notification overlap. Elsewhere it
  still walks, works and naps, just without those two niceties.
- Python 3 with PySide6 and numpy; `dbus-python` for the pointer reactions.
- Claude Code.

It runs as an XWayland/X11 window (Wayland apps can't position their own windows).
macOS and Windows aren't supported.

## Install

```sh
git clone https://github.com/Originalwhite/claude-buddy
cd claude-buddy
./install.sh
```

This copies the buddy to `~/.local/share/claude-buddy`, downloads the prebuilt
sprites from the latest release, enables the `claude-buddy` systemd user service and
adds six hooks to `~/.claude/settings.json` (a backup is kept next to it). Start a
Claude Code session and it walks in.

The hooks also start the service on session start and on each prompt if it isn't
running, so quitting it from the tray only lasts until your next prompt.

### Claude Code on another machine

If Claude Code runs on a server and your desktop is reachable from it over SSH (for
example through a reverse tunnel):

```sh
# on the desktop
./install.sh --no-hooks
# on the server
./install.sh --hooks-only
export CLAUDE_BUDDY_SSH="-p 2222 -i ~/.ssh/desktop_key you@localhost"   # your ssh args
```

The hook then appends events to the desktop over one reused SSH connection, in the
background, and fails silently while the desktop is off.

## Configuration

Optional `~/.local/share/claude-buddy/buddy/config.json` overrides the defaults at
the top of `buddy.py`, for example:

```json
{"region_width": 1200, "ground_offset": 60, "sleep_after": 600, "hobby_gap": [60, 180]}
```

`ground_offset` is the distance from the bottom of the screen to where its feet
stand: set it to your panel's height plus a few pixels. The tray icon menu has
show/hide, wave, and a Pastime submenu to trigger the idle animations.

## Scripting it

Besides the hook events, the overlay understands two events meant for demos and
scripts. Append them as JSON lines to `~/.cache/claude-buddy/events.jsonl`:

```sh
echo '{"event": "hobby", "name": "moon", "duration": 10, "text": "Pretty moon tonight…"}' >> ~/.cache/claude-buddy/events.jsonl
echo '{"event": "goto", "x": 3000}' >> ~/.cache/claude-buddy/events.jsonl   # screen x
```

Pastimes are `dance`, `moon`, `grass` and `nap`. Set `"wander": false` in
`config.json` to stop it strolling around on its own.

### Recording a demo

`demo/run.sh` records the video above on KDE Plasma 6: it opens a temporary empty
virtual desktop, plays a scripted Claude Code session (`demo/tui.py`) in Konsole
in sync with buddy events, and records the bottom-right quarter of the screen with
[gpu-screen-recorder](https://git.dec05eba.com/gpu-screen-recorder/about/).

```sh
SCREEN=2560x1440 systemd-run --user --collect ./demo/run.sh   # your screen size
# -> ~/Videos/claude-buddy-demo.mp4
```

## Making your own sprites

Everything is built by script in Blender 5.x; `claude.blend` is included if you'd
rather open it and play.

```sh
./render.sh          # rebuild claude.blend and render all ~1360 frames into ./sprites
./install.sh         # uses ./sprites when present
```

- `blender/build.py`: model, rig and every animation. Poses are plain Python
  functions of time, layered and blended for transitions, overshoot and
  follow-through. The body sits in a lattice skinned to two bones, which gives the
  block its squash, stretch, lean and wobble.
- `blender/look.py`: lights, material and colour management. The default
  ("khronos-soft") uses the Khronos PBR Neutral view transform, which keeps the
  orange on brand where AgX washed it out. `look_study.py` renders looks side by side.
- `blender/preview.py`: quick contact sheet, e.g.
  `SHOTS="walk:0,dance:0.6" blender -b claude.blend -P blender/preview.py -- sheet.png`.

Rendering takes about 12 minutes on an RTX 5080 (Cycles + OptiX).

## How it works

Claude Code hooks append one JSON line per event to
`~/.cache/claude-buddy/events.jsonl`; the overlay tails that file. The overlay is
a transparent, click-through strip along the panel that never moves: the buddy is
drawn into it at whole-pixel positions from a monotonic clock (about 240 Hz while
walking, 60 Hz otherwise, repainting only what changed), so movement and
animation frames always land in the same buffer. Moving an X window every frame
instead made the walk jitter. Animations change through intro and outro
transitions, and a walk always finishes its stride before the stop animation.

## License

MIT for the code. See the note above about the character.
