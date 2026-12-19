#!/bin/bash
# Rebuild the model and render every sprite (needs Blender 5.x; an NVIDIA GPU with
# OptiX makes it ~12 minutes). Output replaces ./sprites. Log: render.log
set -e
cd "$(dirname "$0")"
rm -rf sprites.new && mkdir sprites.new
blender -b -P blender/build.py -- "$PWD/claude.blend" 2>&1 | grep -E "SAVED|Error|Traceback" > render.log
blender -b claude.blend -P blender/render_sprites.py -- "$PWD/sprites.new" 2>&1 \
    | grep --line-buffered -E "ACTION DONE|PROP DONE|RENDER DONE|Error|Traceback" >> render.log
python3 blender/process_sprites.py sprites.new 0.55 >> render.log 2>&1
rm -rf sprites.old && { [ -d sprites ] && mv sprites sprites.old || true; } && mv sprites.new sprites
echo ALLDONE >> render.log
