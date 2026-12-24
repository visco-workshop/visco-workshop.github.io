#!/usr/bin/env python3
"""Draw the hero image, the Gaussians of its animated version, the social card
and the icons into static/.

    python tools/make_images.py [year]

The hero is a field of 3D Gaussian splats on navy. Most of them drift in
depth across the whole hero; the others are the logo, a grid of 4 x 4 tiles
on the right, each tile filled with flat Gaussians that are thin along its
edges, as a 3D Gaussian splatting fit would make them. The tiles stand at
slightly different depths, so the logo has relief when the camera moves.
The still image shows the logo formed, seen from where the animated version
starts its orbit.

Writes static/img/hero-<year>-1200.webp and -2400.webp, a JPEG fallback,
static/img/hero-<year>-splats.bin (the splats that static/js/hero.js animates
on the home page), static/img/og-<year>.jpg (1200 x 630, shown when a page is
shared), static/favicon.svg, static/favicon.ico and
static/apple-touch-icon.png.

Needs numpy, Pillow and the Inter and DejaVu Sans Mono fonts. The site does
not need this script: the files it writes are kept in the repository.
"""

import gzip
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

STATIC = ROOT / "static"
NAVY = "#0a1430"
FONT_DIRS = [Path("/usr/share/fonts"), Path.home() / ".local/share/fonts", Path("/Library/Fonts"),
             Path.home() / "Library/Fonts", Path("C:/Windows/Fonts")]

# A splat at pixel (x, y) of the REF_W x REF_H frame and at depth z sits at
# ((x - REF_W / 2) z / FOCAL, (y - REF_H / 2) z / FOCAL, z), so the camera at
# rest sees it at (x, y). Sizes are standard deviations in pixels of the frame
# at the depth of the splat.
REF_W, REF_H = 2400, 1200
FOCAL = 2600
LOGO = (1960, 560, 460)         # centre and side of the logo, in pixels of the frame
LOGO_DEPTH = (40, 0.9)          # depth of the logo, and the step in depth from one tile diagonal to the next
AMBIENT = 2200                  # Gaussians of the drifting field
# Ranges of the stored values: position x, y, z, and the logarithm of the size.
SPAN = {"x": (-300, 2700), "y": (-200, 1400), "z": (20, 100), "size": (np.log(0.5), np.log(64))}
DILATION = 0.3                  # added to each projected variance, in square pixels, as in 3D Gaussian splatting


def font(names, size):
    for folder in FONT_DIRS:
        for name in names:
            for path in folder.rglob(name) if folder.exists() else []:
                return ImageFont.truetype(str(path), size)
    raise SystemExit(f"font not found: {names[0]}")


def rgb(color):
    color = color.lstrip("#")
    return np.array([int(color[i:i + 2], 16) for i in (0, 2, 4)], float) / 255


def ramp(t, stops):
    """Piecewise-linear color ramp through stops given as (position, color)."""
    pos = np.array([p for p, _ in stops])
    cols = np.stack([rgb(c) for _, c in stops])
    t = np.clip(t, pos[0], pos[-1])
    return np.stack([np.interp(t, pos, cols[:, k]) for k in range(3)], axis=-1)


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def quaternion(axis, angle):
    axis = np.asarray(axis, float)
    axis = axis / np.linalg.norm(axis, axis=-1, keepdims=True)
    half = np.asarray(angle, float)[..., None] / 2
    return np.concatenate([np.cos(half), axis * np.sin(half)], -1)


def multiply(a, b):
    """Product of quaternions (w, x, y, z), row by row."""
    w1, x1, y1, z1 = np.moveaxis(a, -1, 0)
    w2, x2, y2, z2 = np.moveaxis(b, -1, 0)
    return np.stack([w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2], -1)


def rotation(q):
    """Rotation matrices of unit quaternions (w, x, y, z), as static/js/hero.js builds them."""
    q = q / np.linalg.norm(q, axis=-1, keepdims=True)
    w, x, y, z = np.moveaxis(q, -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], -2)


def rounded_box(px, py, x0, y0, side, radius):
    """Signed distance from points to a rounded square, negative inside."""
    half = side / 2
    qx = np.abs(px - (x0 + half)) - (half - radius)
    qy = np.abs(py - (y0 + half)) - (half - radius)
    outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
    return outside + np.minimum(np.maximum(qx, qy), 0) - radius


def logo_splats(rng):
    """Flat Gaussians that fill the 16 tiles of the logo: thin ones along the
    edge of each tile, larger ones inside, a little brighter towards the top
    left. Returns rows of x, y, z, three sizes, quaternion, color, opacity, tile."""
    cx, cy, side = LOGO
    unit = side / 31                 # the logo is 31 units wide: tiles of 7, gaps of 1
    cell, radius = 7 * unit, 1.2 * unit
    rows = []
    for ty in range(4):
        for tx in range(4):
            x0, y0 = cx - side / 2 + tx * 8 * unit, cy - side / 2 + ty * 8 * unit
            color = rgb(build.LOGO_COLORS[tx + ty])
            depth = LOGO_DEPTH[0] + LOGO_DEPTH[1] * (tx + ty - 3)
            # The edge: two rows of points along the outline, each turned along it.
            t = np.linspace(0, 2 * np.pi, 2000, endpoint=False)
            ox = x0 + cell / 2 + (cell / 2) * np.sign(np.cos(t)) * np.abs(np.cos(t)) ** 0.18
            oy = y0 + cell / 2 + (cell / 2) * np.sign(np.sin(t)) * np.abs(np.sin(t)) ** 0.18
            steps = np.hypot(np.diff(ox, append=ox[0]), np.diff(oy, append=oy[0]))
            along = np.cumsum(steps)
            count = int(along[-1] / 5)
            picks = np.searchsorted(along, (np.arange(count) + rng.uniform(0, 1, count)) * along[-1] / count)
            picks = np.clip(picks, 0, len(t) - 1)
            tangent = np.arctan2(np.roll(oy, -3) - np.roll(oy, 3), np.roll(ox, -3) - np.roll(ox, 3))[picks]
            inward = np.stack([np.sin(tangent), -np.cos(tangent)], 1)
            ex, ey = ox[picks], oy[picks]
            toward = (x0 + cell / 2 - ex) * inward[:, 0] + (y0 + cell / 2 - ey) * inward[:, 1]
            inward *= np.sign(toward)[:, None]
            tile = (depth, color, tx + 4 * ty)
            for x, y, angle in zip(ex + inward[:, 0] * 2.6, ey + inward[:, 1] * 2.6, tangent):
                rows.append((x, y, angle, rng.uniform(4.5, 6.5), rng.uniform(1.7, 2.3), 1.08, 0.9) + tile)
            for x, y, angle in zip(ex + inward[:, 0] * 8, ey + inward[:, 1] * 8, tangent):
                rows.append((x, y, angle, rng.uniform(6, 8), rng.uniform(3, 4), 1.0, 0.85) + tile)
            # The inside: larger splats that stop short of the edge.
            placed = 0
            while placed < 170:
                x, y = rng.uniform(x0, x0 + cell), rng.uniform(y0, y0 + cell)
                room = -rounded_box(x, y, x0, y0, cell, radius)
                if room < 4:
                    continue
                major = min(rng.uniform(7, 22), room / 2.2)
                minor = major * rng.uniform(0.35, 1)
                light = 1.12 - 0.24 * ((x - x0) + (y - y0)) / (2 * cell)
                rows.append((x, y, rng.uniform(0, np.pi), major, minor, light * rng.uniform(0.95, 1.05),
                             rng.uniform(0.8, 0.97)) + tile)
                placed += 1
    x, y, angle, major, minor, light, alpha, z, color, tile = (np.array(v) for v in zip(*rows))
    z = z + rng.uniform(-0.15, 0.15, len(x))
    tilt = quaternion(np.stack([rng.normal(size=len(x)), rng.normal(size=len(x)), np.zeros(len(x))], 1),
                      rng.normal(0, 0.05, len(x)))
    q = multiply(tilt, quaternion(np.tile([0, 0, 1], (len(x), 1)), angle))
    sizes = np.stack([major, minor, np.full(len(x), 1.0)], 1)
    colors = np.clip(color * light[:, None], 0, 1)
    return {"x": x, "y": y, "z": z, "size": sizes, "q": q, "rgb": colors, "alpha": alpha, "tile": tile}


def ambient_splats(rng, count=AMBIENT):
    """The drifting field: soft Gaussians of the logo colors, darker and
    fainter, denser towards the right, with fine bright dust among them. Few
    sit close in front of the logo."""
    palette = [rgb(c) for c in build.LOGO_COLORS] + [rgb("#1d2a66"), rgb("#2c3d8f")]
    dust_colors = [rgb("#ffe0c0"), rgb("#ffc07a"), rgb("#d6dbff")]
    cx, cy, side = LOGO
    rows = []
    while len(rows) < count:
        x = rng.uniform(-200, 2600)
        if rng.uniform() > 0.35 + 0.65 * np.clip(x / 2400, 0, 1):
            continue
        y, z = rng.uniform(-120, 1320), float(np.exp(rng.uniform(np.log(26), np.log(95))))
        if z < LOGO_DEPTH[0] + 4 and abs(x - cx) < side * 0.6 and abs(y - cy) < side * 0.6 and rng.uniform() < 0.85:
            continue
        if rng.uniform() < 0.25:
            s = rng.uniform(0.8, 2.0)
            rows.append((x, y, z, s, s * rng.uniform(0.7, 1), dust_colors[rng.integers(3)] * rng.uniform(0.6, 1),
                         rng.uniform(0.5, 0.9)))
        else:
            s = float(np.exp(rng.uniform(np.log(5), np.log(34))))
            rows.append((x, y, z, s, s * rng.uniform(0.2, 0.9), palette[rng.integers(len(palette))]
                         * rng.uniform(0.35, 0.8), rng.uniform(0.15, 0.5)))
    x, y, z, major, minor, color, alpha = (np.array(v) for v in zip(*rows))
    q = rng.normal(size=(count, 4))
    sizes = np.stack([major, minor, minor * rng.uniform(0.3, 1, count)], 1)
    return {"x": x, "y": y, "z": z, "size": sizes, "q": q / np.linalg.norm(q, axis=1, keepdims=True),
            "rgb": color, "alpha": alpha, "tile": np.full(count, 255)}


def quantize(splats):
    """The splats as they are stored, and as static/js/hero.js reads them back."""
    def scale(v, key):
        lo, hi = SPAN[key]
        return np.round(np.clip((v - lo) / (hi - lo), 0, 1) * 65535) / 65535 * (hi - lo) + lo
    x, y, z = (scale(splats[k], k) for k in ("x", "y", "z"))
    lo, hi = SPAN["size"]
    size = np.exp(np.round(np.clip((np.log(splats["size"]) - lo) / (hi - lo), 0, 1) * 255) / 255 * (hi - lo) + lo)
    q = np.round(np.clip(splats["q"], -1, 1) * 127) / 127
    color = np.round(np.clip(splats["rgb"], 0, 1) * 255) / 255
    alpha = np.round(np.clip(splats["alpha"], 0, 1) * 255) / 255
    return {"x": x, "y": y, "z": z, "size": size, "q": q, "rgb": color, "alpha": alpha, "tile": splats["tile"]}


def render(splats, w=REF_W, h=REF_H):
    """Draw the splats on navy, far to near, as static/js/hero.js draws them
    with the camera at rest: each 3D Gaussian projected to a 2D one."""
    out = np.tile(rgb(NAVY), (h, w, 1))
    order = np.argsort(-splats["z"], kind="stable")
    rot = rotation(splats["q"])
    for i in order:
        x, y, z = splats["x"][i], splats["y"][i], splats["z"][i]
        world = np.diag((splats["size"][i] * z / FOCAL) ** 2)
        sigma3 = rot[i] @ world @ rot[i].T
        wx, wy = (x - REF_W / 2) * z / FOCAL, (y - REF_H / 2) * z / FOCAL
        jac = np.array([[FOCAL / z, 0, -FOCAL * wx / z ** 2], [0, FOCAL / z, -FOCAL * wy / z ** 2]])
        sigma = jac @ sigma3 @ jac.T + DILATION * np.eye(2)
        reach = 3 * np.sqrt(np.max(np.linalg.eigvalsh(sigma)))
        xa, xb = max(0, int(x - reach)), min(w, int(x + reach) + 1)
        ya, yb = max(0, int(y - reach)), min(h, int(y + reach) + 1)
        if xa >= xb or ya >= yb:
            continue
        yy, xx = np.mgrid[ya:yb, xa:xb]
        dx, dy = xx + 0.5 - x, yy + 0.5 - y
        inv = np.linalg.inv(sigma)
        power = inv[0, 0] * dx * dx + 2 * inv[0, 1] * dx * dy + inv[1, 1] * dy * dy
        weight = (np.minimum(0.99, splats["alpha"][i] * np.exp(-0.5 * power)) * (power < 9))[..., None]
        out[ya:yb, xa:xb] = out[ya:yb, xa:xb] * (1 - weight) + splats["rgb"][i] * weight
    return np.clip(out, 0, 1)


def write_splats(path, splats):
    """Write what static/js/hero.js needs, compressed with gzip: the length of
    a JSON header, the header, then per splat its position (three 16-bit
    integers over the ranges of SPAN), its three sizes (bytes, logarithmic),
    its quaternion (signed bytes), its color and opacity (bytes) and its
    tile of the logo (255 for the drifting field)."""
    def unit(v, key):
        lo, hi = SPAN[key]
        return np.round(np.clip((v - lo) / (hi - lo), 0, 1) * 65535).astype("<u2")
    lo, hi = SPAN["size"]
    head = {"count": len(splats["x"]), "frame": [REF_W, REF_H], "focal": FOCAL, "logo": list(LOGO),
            "logoDepth": LOGO_DEPTH[0], "span": {k: [round(float(a), 6), round(float(b), 6)] for k, (a, b) in SPAN.items()},
            "dilation": DILATION}
    text = json.dumps(head, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    columns = [
        np.stack([unit(splats[k], k) for k in ("x", "y", "z")], 1).tobytes(),
        np.round(np.clip((np.log(splats["size"]) - lo) / (hi - lo), 0, 1) * 255).astype(np.uint8).tobytes(),
        np.round(np.clip(splats["q"], -1, 1) * 127).astype(np.int8).tobytes(),
        np.round(np.clip(np.concatenate([splats["rgb"], splats["alpha"][:, None]], 1), 0, 1) * 255)
        .astype(np.uint8).tobytes(),
        splats["tile"].astype(np.uint8).tobytes(),
    ]
    data = np.array([len(text)], "<u4").tobytes() + text
    for column in columns:
        data += column + bytes(-len(column) % 4)
    path.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
    print(f"wrote static/img/{path.name} ({head['count']} splats, {path.stat().st_size / 1024:.0f} kB)")


def hero(year):
    rng = np.random.default_rng(year)
    logo, field = logo_splats(rng), ambient_splats(rng)
    splats = quantize({k: np.concatenate([field[k], logo[k]]) for k in logo})
    im = Image.fromarray(np.round(render(splats) * 255).astype(np.uint8))
    folder = STATIC / "img"
    folder.mkdir(parents=True, exist_ok=True)
    im.save(folder / f"hero-{year}-2400.webp", quality=80, method=6)
    small = im.resize((1200, 600), Image.LANCZOS)
    small.save(folder / f"hero-{year}-1200.webp", quality=82, method=6)
    small.save(folder / f"hero-{year}-1200.jpg", quality=84, optimize=True, progressive=True)
    for name in (f"hero-{year}-2400.webp", f"hero-{year}-1200.webp", f"hero-{year}-1200.jpg"):
        print(f"wrote static/img/{name} ({(folder / name).stat().st_size / 1024:.0f} kB)")
    write_splats(folder / f"hero-{year}-splats.bin", splats)
    return im


def gradient_text(draw_target, xy, text, text_font, colors):
    """Draw text filled with a left-to-right color gradient."""
    mask = Image.new("L", draw_target.size, 0)
    ImageDraw.Draw(mask).text(xy, text, font=text_font, fill=255)
    left, top, right, bottom = mask.getbbox()
    span = np.linspace(0, 1, right - left)
    fill = ramp(span, [(i / (len(colors) - 1), c) for i, c in enumerate(colors)])
    band = np.zeros((draw_target.size[1], draw_target.size[0], 3))
    band[:, left:right] = fill[None, :, :]
    layer = Image.fromarray((band * 255).astype(np.uint8)).convert("RGBA")
    layer.putalpha(mask)
    draw_target.alpha_composite(layer)


def social_card(year, art):
    _, editions, _, _ = build.load_content()
    ed = editions[year]
    conf = ed["conference"]
    when = (build.date_short(ed["day"]) if ed.get("day")
            else f"{build.MONTHS[conf['workshop_days'][0].month - 1]} {year}")
    card = Image.new("RGBA", (1200, 630), NAVY)
    crop = art.resize((1260, 630), Image.LANCZOS).crop((420, 0, 1260, 630))
    card.paste(crop, (360, 0))
    shade = np.zeros((630, 1200, 4), np.uint8)
    shade[..., :3] = (rgb(NAVY) * 255).astype(np.uint8)
    fade = smooth(0.62, 0.3, np.linspace(0, 1, 1200))
    shade[..., 3] = (fade[None, :] * 255).astype(np.uint8)
    card.alpha_composite(Image.fromarray(shade))
    draw = ImageDraw.Draw(card)
    regular = ["Inter-SemiBold.otf", "Inter-Medium.otf"]
    bold = ["InterDisplay-ExtraBold.otf", "Inter-ExtraBold.otf", "Inter-Bold.otf"]
    card.alpha_composite(mark_image(88, 0), (72, 82))
    gradient_text(card, (184, 62), "VisCo", font(bold, 112), ["#ffc07a", "#f0736a", "#b14f8c"])
    title_font = font(["InterDisplay-Bold.otf", "Inter-Bold.otf"], 50)
    y = 232
    for line in ("Visual Coding for 3D,", "Perception, and Machines"):
        draw.text((72, y), line, font=title_font, fill="#ffffff")
        y += 62
    draw.text((72, 400), f"{conf['name']} Workshop", font=font(regular, 34), fill="#ffc07a")
    draw.text((72, 448), f"{conf['city']}, {when}", font=font(regular, 34), fill="#d6dbf0")
    target = STATIC / "img" / f"og-{year}.jpg"
    card.convert("RGB").save(target, quality=88, optimize=True, progressive=True)
    print(f"wrote {target.relative_to(ROOT)} ({target.stat().st_size / 1024:.0f} kB)")


def mark_image(size, margin):
    """The logo drawn as pixels, for the .ico and touch icons."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    span = size - 2 * margin
    gap = max(1, span // 28)
    cell = (span - 3 * gap) / 4
    for y in range(4):
        for x in range(4):
            x0 = margin + x * (cell + gap)
            y0 = margin + y * (cell + gap)
            draw.rounded_rectangle([x0, y0, x0 + cell - 1, y0 + cell - 1], radius=max(0, cell * 0.12),
                                   fill=build.LOGO_COLORS[x + y])
    return img


def icons():
    (STATIC / "favicon.svg").write_text(build.logo_svg(css_class="") + "\n", encoding="utf-8")
    frames = [mark_image(s, 0) for s in (48, 32, 16)]
    frames[0].save(STATIC / "favicon.ico", format="ICO", sizes=[(48, 48), (32, 32), (16, 16)],
                   append_images=frames[1:])
    touch = Image.new("RGBA", (180, 180), NAVY)
    touch.alpha_composite(mark_image(180, 30))
    touch.convert("RGB").save(STATIC / "apple-touch-icon.png", optimize=True)
    print("wrote static/favicon.svg, static/favicon.ico, static/apple-touch-icon.png")


if __name__ == "__main__":
    year = int(sys.argv[1]) if len(sys.argv) > 1 else 2027
    icons()
    art = hero(year)
    social_card(year, art)
