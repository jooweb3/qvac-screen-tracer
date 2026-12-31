"""Generate the ScreenGuide logo (PNG) into a NON-PUBLIC docs folder.

The output folder is never hardcoded in the public repo: pass it via
VISIONPSY_DOCS_DIR (or as argv[1]).

Run:  VISIONPSY_DOCS_DIR=/path/to/private-docs .venv/bin/python -m tools.build_logo
"""
import os
import sys
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

_docs = os.environ.get("VISIONPSY_DOCS_DIR") or (sys.argv[1] if len(sys.argv) > 1 else "")
if not _docs:
    raise SystemExit(
        "Set VISIONPSY_DOCS_DIR to your non-public docs folder, e.g.\n"
        "  VISIONPSY_DOCS_DIR=../my-private-docs .venv/bin/python -m tools.build_logo"
    )
OUT = Path(_docs).expanduser() / "logo.png"

W = H = 1024
# Palette: deep navy background, cyan/teal scan glow, warm accent.
BG = (13, 27, 42)
CYAN = (56, 224, 255)
TEAL = (24, 160, 200)
AMBER = (255, 193, 94)
WHITE = (235, 244, 250)

img = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(img)


def rounded_rect(box, radius, fill=None, outline=None, width=1):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


# --- Screen / monitor frame -------------------------------------------------
frame = (200, 250, 824, 620)  # outer monitor body
rounded_rect(frame, 36, fill=(20, 40, 60), outline=CYAN, width=10)
# screen inner
rounded_rect((232, 282, 792, 588), 22, fill=(9, 20, 32))
# stand
d.rectangle((472, 620, 552, 680), fill=(20, 40, 60))
rounded_rect((392, 680, 632, 704), 12, fill=CYAN)

# --- Eye over the screen (vision motif) --------------------------------------
cx, cy, rx, ry = 512, 435, 210, 130
# glow layers
for gr, alpha_col in ((250, (30, 80, 105)), (230, TEAL)):
    d.ellipse((cx - gr, cy - int(gr * 0.62), cx + gr, cy + int(gr * 0.62)),
              outline=alpha_col, width=4)
# eyelid shape: two arcs meeting at corners
pts_top = [(cx - rx, cy)]
for i in range(1, 60):
    t = i / 59
    pts_top.append((cx - rx + 2 * rx * t, cy - ry * sin(pi * t)))
pts_bot = [(cx - rx, cy)]
for i in range(1, 60):
    t = i / 59
    pts_bot.append((cx - rx + 2 * rx * t, cy + ry * 0.82 * sin(pi * t)))
d.line(pts_top, fill=WHITE, width=10)
d.line(pts_bot, fill=WHITE, width=10)
# iris + pupil
d.ellipse((cx - 86, cy - 86, cx + 86, cy + 86), fill=CYAN)
d.ellipse((cx - 44, cy - 44, cx + 44, cy + 44), fill=BG)
# glint
d.ellipse((cx + 18, cy - 66, cx + 52, cy - 32), fill=WHITE)

# --- Scan line across the eye (agent "reading" the screen) -------------------
for off in (14, 22, 30):
    y = cy - 130 + off * 6
    d.line((252, y, 772, y), fill=(40, 120, 150), width=3)

# --- Cursor dot with click ring (grounded click, no coordinates hint) --------
px, py = 700, 545
d.ellipse((px - 14, py - 14, px + 14, py + 14), fill=AMBER)
for rr, wcol in ((26, (255, 193, 94)), (38, (150, 110, 60))):
    d.ellipse((px - rr, py - rr, px + rr, py + rr), outline=wcol, width=4)

# --- Wordmark ----------------------------------------------------------------
f_big = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 104)
f_small = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)

def center(draw, text, font, cy_, fill):
    bb = draw.textbbox((0, 0), text, font=font)
    draw.text(((W - (bb[2] - bb[0])) / 2, cy_), text, font=font, fill=fill)

center(d, "ScreenGuide", f_big, 760, WHITE)
center(d, "VisionPsy2  ·  Screen-Use Agent", f_small, 906, CYAN)

OUT.parent.mkdir(parents=True, exist_ok=True)
img.save(OUT, "PNG")
print(f"wrote {OUT}")
