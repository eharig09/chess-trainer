"""Make Chess Lab's icons from the logo artwork (packaging/logo-source.png, a glowing logo on black).

    .venv\\Scripts\\python packaging\\make_icons.py [path\\to\\new-logo.png]

Crops to the logo (the empty black margin would make it tiny at taskbar sizes), rounds the corners and writes:
packaging/logo.png (1024 px), packaging/chess_lab.ico (exe and window icon, 16-256 px),
web/src/assets/logo.png (sidebar) and web/src/assets/favicon.png. Rebuild the exe afterwards (packaging\\build.ps1).
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = HERE / "logo-source.png"


def main() -> None:
    if len(sys.argv) > 1:                      # a new logo: keep it as the source for later rebuilds
        shutil.copyfile(sys.argv[1], SOURCE)
    src = Image.open(SOURCE).convert("RGB")
    lit = src.convert("L").point(lambda v: 255 if v > 40 else 0).getbbox()   # the glowing part
    l, t, r, b = lit
    cx, cy, side = (l + r) / 2, (t + b) / 2, max(r - l, b - t) * 1.12
    box = tuple(round(v) for v in (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2))
    square = src.crop(box).resize((1024, 1024), Image.LANCZOS)    # crop pads with black past the edges

    mask = Image.new("L", (4096, 4096), 0)    # drawn large and scaled down for smooth corners
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 4095, 4095), radius=820, fill=255)
    tile = square.convert("RGBA")
    tile.putalpha(mask.resize((1024, 1024), Image.LANCZOS))

    tile.save(HERE / "logo.png", optimize=True)
    tile.save(HERE / "chess_lab.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    web = ROOT / "web" / "src" / "assets"     # imported by the app, so Vite hashes the names (no stale caches)
    web.mkdir(parents=True, exist_ok=True)
    tile.resize((256, 256), Image.LANCZOS).save(web / "logo.png", optimize=True)
    tile.resize((64, 64), Image.LANCZOS).save(web / "favicon.png", optimize=True)
    print(f"logo area {lit}, cropped to {box}")


if __name__ == "__main__":
    main()
