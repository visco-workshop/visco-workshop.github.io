#!/usr/bin/env python3
"""Draw the hero image, the social card and the icons into static/.

    python tools/make_images.py [year]

The hero image is a mountain lake near Seattle at dusk, drawn with Gaussian
splats. Towards the right edge it is coded into blocks, then into bits, and a
detector box frames the summit. Writes static/img/hero-<year>-1200.webp and
-2400.webp, a JPEG fallback, static/img/og-<year>.jpg (1200 x 630, shown when
a page is shared), static/favicon.svg, static/favicon.ico and
static/apple-touch-icon.png.

Needs numpy, Pillow and the Inter and DejaVu Sans Mono fonts. The site does
not need this script: the images it draws are kept in the repository.
"""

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


def scenery(w, h, rng):
    """A mountain over a lake at dusk, in normalized coordinates u (right) and v (down)."""
    v, u = np.mgrid[0:h, 0:w].astype(float)
    u /= w
    v /= h
    horizon = 0.64
    img = ramp(v / horizon, [(0, "#081128"), (0.33, "#18265c"), (0.6, "#523a86"),
                             (0.8, "#bb5482"), (0.92, "#f08a55"), (1.0, "#ffc27c")])
    sun = ((u - 0.93) * 2) ** 2 + (v - 0.6) ** 2
    img += (rgb("#ffd9a0") - img) * (np.exp(-sun / 0.003) * 0.9)[..., None]
    img += rgb("#ff9a5a") * (np.exp(-sun / 0.04) * 0.16)[..., None]
    for _ in range(90):
        su, sv = rng.uniform(0, 1), rng.uniform(0, 0.3)
        star = np.exp(-(((u - su) * w) ** 2 + ((v - sv) * h) ** 2) / (2 * (w / 2400) ** 2))
        img += star[..., None] * rng.uniform(0.2, 0.7) * smooth(0.32, 0.05, sv)

    x = u - 0.64
    ax = np.sqrt(x * x + 0.0003)
    ridge = 0.17 + 1.1 * ax - 0.6 * ax * ax
    ridge += 0.006 * np.sin(u * 140 + 1.3) + 0.01 * np.sin(u * 55) * smooth(0.03, 0.15, ax)
    lit = smooth(-0.05, 0.1, x)
    rock = ramp(lit, [(0, "#24245a"), (1, "#6a4a86")])
    snow = ramp(lit, [(0, "#8f8fca"), (0.55, "#e2c2dc"), (1, "#ffe0cf")])
    snowline = 0.4 + 0.03 * np.sin(u * 47 + 0.4) + 0.02 * np.sin(u * 113)
    cover = smooth(snowline + 0.02, snowline - 0.04, v) * (0.92 + 0.08 * np.sin(u * 230 + 9 * v))
    mountain = rock * (1 - cover[..., None]) + snow * cover[..., None]
    img = np.where((v > ridge)[..., None], mountain, img)

    for base, amp, freq, phase, color in ((0.56, 0.03, 9, 0.5, "#1d2554"), (0.595, 0.025, 15, 2.1, "#131a40")):
        hill = base + amp * np.sin(u * freq + phase) + 0.012 * np.sin(u * freq * 3.1 + phase)
        img = np.where(((v > hill) & (v < horizon + 0.02))[..., None], rgb(color), img)

    trees = np.zeros_like(u, bool)
    for _ in range(130):
        cu = rng.uniform(-0.02, 1.02)
        tall = rng.uniform(0.03, 0.075) * (1.3 if cu < 0.3 or cu > 0.86 else 0.8)
        top = horizon - tall
        trees |= (v > top) & (v < horizon + 0.01) & (np.abs(u - cu) < (v - top) / tall * tall * 0.26)
    img = np.where(trees[..., None], rgb("#07101d"), img)

    below = v > horizon
    ripple = 0.004 * np.sin(v * 900 + np.sin(u * 40) * 3) * smooth(horizon, 1, v)
    rows = np.clip(((2 * horizon - v) * h).astype(int), 0, h - 1)
    cols = np.clip(((u + ripple) * w).astype(int), 0, w - 1)
    water = img[rows, cols] * 0.55 + rgb("#0a1430") * 0.45
    streak = (np.sin(v * 520 + np.sin(u * 13) * 2) > 0.92) * smooth(horizon, horizon + 0.12, v)
    water += streak[..., None] * 0.06
    img = np.where(below[..., None], water, img)
    return np.clip(img, 0, 1)


def splat(scene, count, rng):
    """Redraw a picture with anisotropic Gaussians, as a 3D Gaussian splatting renderer would."""
    h, w, _ = scene.shape
    lum = scene @ np.array([0.3, 0.59, 0.11])
    gy, gx = np.gradient(lum)
    edge = np.hypot(gx, gy)
    edge /= edge.max() + 1e-9
    soft = edge.copy()
    step = max(1, w // 800)
    for _ in range(3):
        soft = (soft + np.roll(soft, step, 0) + np.roll(soft, -step, 0)
                + np.roll(soft, step, 1) + np.roll(soft, -step, 1)) / 5
    weight = (0.12 + np.sqrt(soft) * 3).ravel()
    picks = rng.choice(weight.size, size=count, p=weight / weight.sum())
    cy, cx = np.divmod(picks, w)
    scale = w / 2400
    splats = []
    for y0, x0 in zip(cy, cx):
        e = soft[y0, x0]
        size = (26 - 18 * min(1, e * 4)) * scale * rng.uniform(0.6, 1.5)
        if e > 0.02:
            aspect = rng.uniform(0.25, 0.7)
            theta = np.arctan2(gy[y0, x0], gx[y0, x0]) + np.pi / 2
        else:
            aspect = rng.uniform(0.35, 0.9)
            theta = rng.normal(0, 0.25)
        splats.append((size, y0, x0, aspect, theta))
    splats.sort(key=lambda s: -s[0])

    small = Image.fromarray((scene * 255).astype(np.uint8)).resize((w // 10, h // 10), Image.BILINEAR)
    out = np.asarray(small.resize((w, h), Image.BICUBIC)).astype(float) / 255 * 0.8
    for size, y0, x0, aspect, theta in splats:
        r = int(3 * size) + 1
        ya, yb, xa, xb = max(0, y0 - r), min(h, y0 + r + 1), max(0, x0 - r), min(w, x0 + r + 1)
        yy, xx = np.mgrid[ya:yb, xa:xb]
        dy, dx = yy - y0, xx - x0
        c, s = np.cos(theta), np.sin(theta)
        q = ((c * dx + s * dy) / size) ** 2 + ((-s * dx + c * dy) / (size * aspect)) ** 2
        alpha = (np.exp(-0.9 * q) * (q < 6.0) * rng.uniform(0.75, 0.98))[..., None]
        color = scene[y0, x0] * rng.uniform(0.94, 1.06)
        out[ya:yb, xa:xb] = out[ya:yb, xa:xb] * (1 - alpha) + color * alpha
    return np.clip(out, 0, 1)


def palette_of(img, rng, count=14):
    """A small palette of the colors of a picture, from a few rounds of k-means."""
    pixels = img[::8, ::8].reshape(-1, 3)
    centers = pixels[rng.choice(len(pixels), count, replace=False)].copy()
    for _ in range(12):
        labels = ((pixels[:, None, :] - centers[None]) ** 2).sum(-1).argmin(1)
        for k in range(count):
            members = pixels[labels == k]
            if len(members):
                centers[k] = members.mean(0)
    return centers


def code_blocks(img, rng, start=0.8):
    """Code the right part as block means, with blocks that grow towards the
    edge and a ragged front, as in a progressive decoder. The coarse blocks
    take the nearest color of a small palette."""
    h, w, _ = img.shape
    out = img.copy()
    palette = palette_of(img, rng)
    unit = w / 1200 * 8
    zones = [(0.0, 0.875, 1), (0.875, 0.93, 2), (0.93, 1.0, 4)]
    gap = max(1, round(unit / 8))
    for u0, u1, mult in zones:
        size = int(unit * mult)
        for y in range(0, h, size):
            front = start + rng.uniform(-0.012, 0.012) + 0.01 * np.sin(y / h * 9)
            for x in range(0, w, size):
                u = (x + size / 2) / w
                if not (u0 <= u < u1) or u < front:
                    continue
                mean = img[y:y + size, x:x + size].reshape(-1, 3).mean(0)
                if mult > 1:
                    mean = palette[((palette - mean) ** 2).sum(1).argmin()]
                out[y:y + size, x:x + size] = mean
                if mult > 1:
                    out[y + size - gap:y + size, x:x + size] = mean * 0.7
                    out[y:y + size, x + size - gap:x + size] = mean * 0.7
    return out


def draw_bits(im, scene, rng, start=0.965):
    """Write the right edge as a column of bits, colored after the picture."""
    w, h = im.size
    size = round(w / 1200 * 11)
    mono = font(["DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"], size)
    draw = ImageDraw.Draw(im)
    cell_w, cell_h = round(size * 0.75), round(size * 1.25)
    x0 = int(start * w)
    draw.rectangle([x0, 0, w, h], fill=NAVY)
    for y in range(cell_h // 4, h - cell_h // 2, cell_h):
        for x in range(x0 + cell_w // 3, w - cell_w // 2, cell_w):
            color = scene[min(h - 1, y + cell_h // 2), min(w - 1, x)]
            color = np.clip(color * 1.35 + 0.08, 0, 1)
            draw.text((x, y), "01"[rng.integers(2)], font=mono,
                      fill=tuple(int(c * 255) for c in color))


def draw_detector(im, box, label):
    """Corner brackets around the summit with a detector label, as a vision model would draw them."""
    w, _ = im.size
    k = w / 1200
    layer = Image.new("RGBA", im.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x0, y0, x1, y1 = (round(c) for c in box)
    arm, width = round(18 * k), max(2, round(2 * k))
    white = (255, 255, 255, 225)
    for cx, cy, dx, dy in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        draw.line([(cx, cy + dy * arm), (cx, cy), (cx + dx * arm, cy)], fill=white, width=width, joint="curve")
    text_font = font(["DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"], round(12 * k))
    left, top, right, bottom = draw.textbbox((0, 0), label, font=text_font)
    pad = round(5 * k)
    tag = [x0, y0 - (bottom - top) - 2 * pad - round(4 * k), x0 + (right - left) + 2 * pad, y0 - round(4 * k)]
    draw.rounded_rectangle(tag, radius=round(3 * k), fill=(255, 255, 255, 225))
    draw.text((tag[0] + pad, tag[1] + pad - top), label, font=text_font, fill=NAVY)
    im.alpha_composite(layer)


def hero(year, width=2400, count=52000):
    rng = np.random.default_rng(year)
    h = width // 2
    scene = scenery(width, h, rng)
    picture = code_blocks(splat(scene, count, rng), rng)
    im = Image.fromarray((picture * 255).astype(np.uint8)).convert("RGBA")
    draw_bits(im, picture, rng)
    k = width / 1200
    draw_detector(im, (0.64 * width - 90 * k, 0.17 * h - 20 * k, 0.64 * width + 90 * k, 0.17 * h + 80 * k),
                  "mountain 0.98")
    im = im.convert("RGB")
    folder = STATIC / "img"
    folder.mkdir(parents=True, exist_ok=True)
    im.save(folder / f"hero-{year}-2400.webp", quality=74, method=6)
    small = im.resize((1200, 600), Image.LANCZOS)
    small.save(folder / f"hero-{year}-1200.webp", quality=78, method=6)
    small.save(folder / f"hero-{year}-1200.jpg", quality=80, optimize=True, progressive=True)
    for name in (f"hero-{year}-2400.webp", f"hero-{year}-1200.webp", f"hero-{year}-1200.jpg"):
        print(f"wrote static/img/{name} ({(folder / name).stat().st_size / 1024:.0f} kB)")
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
