#!/usr/bin/env python3
"""Draw the icons and the social card into static/.

    python tools/make_images.py [year]

Writes static/favicon.svg, static/favicon.ico, static/apple-touch-icon.png and
static/img/og-<year>.png (1200 x 630, the image shown when a page is shared).
Needs Pillow, and Chromium or Google Chrome for the social card. The site
itself does not need this script: the images are kept in the repository.
"""

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

STATIC = ROOT / "static"


def hex_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def draw_mark(size, cell, gap, background=None, margin=0):
    """The 4 x 4 block of the logo, drawn at its native pixel size."""
    img = Image.new("RGBA", (size, size), background or (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    rgb = hex_rgb(build.BRAND)
    span = 4 * cell + 3 * gap
    offset = margin + (size - 2 * margin - span) // 2
    for y, row in enumerate(build.logo_values()):
        for x, value in enumerate(row):
            if background:
                alpha = value
                fill = tuple(round(c * alpha + 255 * (1 - alpha)) for c in rgb) + (255,)
            else:
                fill = rgb + (round(255 * value),)
            x0 = offset + x * (cell + gap)
            y0 = offset + y * (cell + gap)
            draw.rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], fill=fill)
    return img


def icons():
    svg = build.block_svg(build.logo_values(), cell=7, gap=1, radius=1.2)
    (STATIC / "favicon.svg").write_text(svg + "\n", encoding="utf-8")
    sizes = {16: (3, 1), 32: (7, 1), 48: (11, 1)}
    frames = [draw_mark(s, *sizes[s]) for s in (48, 32, 16)]
    frames[0].save(STATIC / "favicon.ico", format="ICO",
                   sizes=[(48, 48), (32, 32), (16, 16)], append_images=frames[1:])
    draw_mark(180, 30, 4, background=(255, 255, 255, 255)).convert("RGB").save(
        STATIC / "apple-touch-icon.png", optimize=True)


CARD = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><style>
html, body {{ margin: 0; width: 1200px; height: 630px; overflow: hidden; }}
body {{ display: flex; align-items: center; color: #15212b;
  font-family: Inter, "Noto Sans", "Helvetica Neue", Arial, sans-serif;
  background: linear-gradient(135deg, #e3f0f1 0%, #ffffff 72%); }}
.wrap {{ display: flex; align-items: center; justify-content: space-between;
  width: 100%; padding: 0 84px; box-sizing: border-box; }}
.text {{ max-width: 650px; }}
.top {{ display: flex; align-items: center; gap: 20px; margin-bottom: 36px; }}
.top svg {{ width: 66px; height: 66px; }}
.name {{ font-size: 58px; font-weight: 800; letter-spacing: -1px; }}
h1 {{ margin: 0 0 34px; font-size: 52px; line-height: 1.12; font-weight: 750; letter-spacing: -0.5px; }}
.meta {{ font-size: 29px; line-height: 1.45; color: #074c55; font-weight: 600; }}
.motif svg {{ display: block; width: 310px; height: 310px; }}
</style></head><body><div class="wrap">
<div class="text"><div class="top">{logo}<span class="name">VisCo</span></div>
<h1>{title}</h1><div class="meta">{conference} Workshop<br>{place}</div></div>
<div class="motif">{motif}</div></div></body></html>
"""


def find_browser():
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        path = shutil.which(name)
        if path:
            return path
    return None


def social_card(year):
    site, editions, _, _ = build.load_content()
    ed = editions[year]
    conf = ed["conference"]
    month = build.MONTHS[conf["workshop_days"][0].month - 1]
    place = f"{conf['city']}, {month} {year}" if not ed.get("day") else f"{conf['city']}, {build.date_short(ed['day'])}"
    html = CARD.format(logo=build.logo_svg(css_class=""), motif=build.motif_svg(),
                       title=ed["title"], conference=conf["name"], place=place)
    browser = find_browser()
    if not browser:
        print("No Chromium or Chrome found: social card not drawn")
        return
    work = ROOT / "_card"
    work.mkdir(exist_ok=True)
    page = work / "card.html"
    page.write_text(html, encoding="utf-8")
    shot = work / "card.png"
    subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=1", "--window-size=1200,630",
                    f"--screenshot={shot}", page.as_uri()],
                   check=True, capture_output=True)
    target = STATIC / "img" / f"og-{year}.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.open(shot).convert("RGB").save(target, optimize=True)
    shutil.rmtree(work)
    print(f"wrote {target.relative_to(ROOT)}")


if __name__ == "__main__":
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
    icons()
    print("wrote static/favicon.svg, static/favicon.ico, static/apple-touch-icon.png")
    social_card(year)
