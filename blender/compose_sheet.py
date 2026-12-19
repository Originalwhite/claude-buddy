"""Lay out tiles as a labelled contact sheet.
    python3 compose_sheet.py TILEDIR OUT.png row1,row2,... [cols] [--swatch]
Each row is a tile-name prefix (TILEDIR/<prefix>_<n>.png)."""
import glob, os, sys
from PIL import Image, ImageDraw, ImageFont

tiles, out, rows = sys.argv[1], sys.argv[2], sys.argv[3].split(",")
swatch = "--swatch" in sys.argv
font = ImageFont.truetype(sorted(glob.glob("/usr/share/fonts/**/DejaVuSans.ttf", recursive=True) or
                                 glob.glob("/usr/share/fonts/**/*.ttf", recursive=True))[0], 22)
grid = [sorted(glob.glob(os.path.join(tiles, f"{r}_*.png")), key=lambda p: int(p.rsplit("_", 1)[1][:-4])) for r in rows]
T = Image.open(grid[0][0]).size[0]
cols = max(len(g) for g in grid)
LW = 200 + (110 if swatch else 0)
sheet = Image.new("RGB", (LW + cols * T, len(rows) * T), (205, 205, 210))
d = ImageDraw.Draw(sheet)
for r, (name, files) in enumerate(zip(rows, grid)):
    y = r * T
    # alternate light / dark backdrops so it reads on either panel theme
    for c, f in enumerate(files):
        bg = (214, 214, 218) if c % 2 == 0 else (38, 38, 42)
        tile = Image.new("RGB", (T, T), bg)
        im = Image.open(f).convert("RGBA")
        tile.paste(im, (0, 0), im)
        sheet.paste(tile, (LW + c * T, y))
    d.text((14, y + T // 2 - 12), name, fill=(20, 20, 20), font=font)
    if swatch:
        d.rectangle((200, y + T // 2 - 45, 290, y + T // 2 + 45), fill=(0xD9, 0x77, 0x57))
        d.text((204, y + T // 2 + 50), "#D97757", fill=(20, 20, 20), font=font)
    d.line((0, y, sheet.width, y), fill=(120, 120, 120), width=2)
sheet.save(out)
print("SHEET", out, sheet.size)
