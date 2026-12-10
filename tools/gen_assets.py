"""Draws the built-in face masks and backgrounds (all original, procedural art).

    python tools/gen_assets.py

Writes assets/masks/*.png + masks.json and assets/backgrounds/*.jpg. Run once; the
results are committed, so building the app doesn't need this.
"""
import json
import math
import os
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets")
MASKS = os.path.join(ROOT, "masks")
BGS = os.path.join(ROOT, "backgrounds")
SS = 4   # supersampling


# ---------------------------------------------------------------- drawing helpers

class Canvas:
    """RGBA drawing surface at SS× size; .out() returns the downsampled image."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        self.img = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))

    def layer(self):
        return Image.new("RGBA", self.img.size, (0, 0, 0, 0))

    def put(self, lay):
        self.img = Image.alpha_composite(self.img, lay)

    def d(self, lay=None):
        return ImageDraw.Draw(lay if lay is not None else self.img)

    def S(self, *v):
        return [x * SS for x in v]

    def out(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS)


def grad_fill(size, c1, c2, angle=90):
    """Linear gradient image (RGBA) for masking into shapes."""
    w, h = size
    a = math.radians(angle)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = (xx * math.cos(a) + yy * math.sin(a))
    t = (t - t.min()) / max(1e-6, (t.max() - t.min()))
    c1, c2 = np.array(c1, np.float32), np.array(c2, np.float32)
    arr = c1 + (c2 - c1) * t[..., None]
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGBA" if len(c1) == 4 else "RGB").convert("RGBA")


def shape_mask(size, fn):
    m = Image.new("L", size, 0)
    fn(ImageDraw.Draw(m))
    return m


def fill_shape(cv, fn, c1, c2=None, angle=90):
    """Draw a shape (fn(draw) on an L mask) filled with a solid colour or gradient."""
    m = shape_mask(cv.img.size, fn)
    fill = grad_fill(cv.img.size, c1, c2 or c1, angle)
    lay = cv.layer()
    lay.paste(fill, (0, 0), m)
    cv.put(lay)
    return m


def glow(cv, m, color, radius):
    g = Image.new("RGBA", cv.img.size, color)
    a = m.filter(ImageFilter.GaussianBlur(radius * SS))
    g.putalpha(a)
    cv.img = Image.alpha_composite(g, cv.img) if False else Image.alpha_composite(cv.img, g)


def shine(cv, m, strength=110):
    """Soft highlight on the top half of shape m, fading out smoothly."""
    bb = m.getbbox()
    if not bb:
        return
    w, h = cv.img.size
    y = np.arange(h, dtype=np.float32)
    t = np.clip((y - bb[1]) / max(1, (bb[3] - bb[1]) * 0.55), 0, 1)
    a = (strength * (1 - t) ** 1.6 * (y >= bb[1]))[:, None] * np.ones((1, w), np.float32)
    a = a * (np.array(m, np.float32) / 255)
    hl = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    hl.putalpha(Image.fromarray(a.clip(0, 255).astype(np.uint8), "L"))
    cv.put(hl)


def heart_poly(cx, cy, r, n=120):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = 16 * math.sin(t) ** 3
        y = -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t))
        pts.append((cx + x * r / 17, cy + y * r / 17))
    return pts


def star_poly(cx, cy, r, inner=0.45, n=5, rot=-90):
    pts = []
    for i in range(n * 2):
        rr = r if i % 2 == 0 else r * inner
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def save_mask(img, name):
    os.makedirs(MASKS, exist_ok=True)
    bb = img.getchannel("A").point(lambda v: 255 if v > 3 else 0).getbbox()
    if bb:
        img = img.crop(bb)
    img.save(os.path.join(MASKS, name + ".png"), optimize=True)
    return name + ".png"


# ---------------------------------------------------------------- masks

def lens_pair(cv, cx_l, cx_r, cy, shape, **kw):
    for cx in (cx_l, cx_r):
        shape(cv, cx, cy, **kw)


def m_shades():
    cv = Canvas(520, 170)
    S = cv.S
    # bridge + top bar
    fill_shape(cv, lambda d: d.rounded_rectangle(S(30, 22, 490, 40), S(9)[0], fill=255), (25, 27, 30, 255), (8, 8, 10, 255))
    def lensf(d, x0):
        d.rounded_rectangle(S(x0, 26, x0 + 205, 150), S(52)[0], fill=255)
    for x0 in (36, 279):
        m = fill_shape(cv, lambda d, x0=x0: lensf(d, x0), (40, 44, 52, 250), (4, 4, 6, 252))
        shine(cv, m, 70)
    # glare streak
    lay = cv.layer()
    d = cv.d(lay)
    for x0 in (36, 279):
        d.polygon(S(x0 + 30, 50, x0 + 70, 50, x0 + 30, 120, x0 + 10, 120), fill=(255, 255, 255, 38))
    cv.put(lay.filter(ImageFilter.GaussianBlur(3 * SS)))
    fill_shape(cv, lambda d: d.rectangle(S(0, 28, 36, 40), fill=255), (20, 20, 22, 255))
    fill_shape(cv, lambda d: d.rectangle(S(484, 28, 520, 40), fill=255), (20, 20, 22, 255))
    return save_mask(cv.out(), "shades")


def m_aviators():
    cv = Canvas(540, 200)
    S = cv.S
    def drop(d, cx, flip):
        pts = []
        for i in range(100):
            t = 2 * math.pi * i / 100
            x = 112 * math.cos(t)
            y = 78 * math.sin(t) + (22 if math.sin(t) > 0 else 0) * math.sin(t)
            x += (-18 if flip else 18) * max(0, math.sin(t)) * (1 if (math.cos(t) > 0) != flip else -0.4)
            pts.append(((cx + x) * SS, (92 + y) * SS))
        d.polygon(pts, fill=255)
    gold1, gold2 = (250, 216, 120, 255), (160, 112, 38, 255)
    for cx, flip in ((152, False), (388, True)):
        outer = shape_mask(cv.img.size, lambda d: drop(d, cx, flip))
        inner = outer.filter(ImageFilter.MinFilter(9 * SS // 2 * 2 + 1))
        ring = ImageChops.subtract(outer, inner)
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, gold1, gold2, 70), (0, 0), ring); cv.put(lay)
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (40, 90, 140, 225), (210, 120, 60, 235), 90), (0, 0), inner); cv.put(lay)
        shine(cv, inner, 80)
    fill_shape(cv, lambda d: d.line(S(250, 40, 290, 40), fill=255, width=S(7)[0]), gold1, gold2)
    fill_shape(cv, lambda d: d.arc(S(232, 40, 308, 100), 200, 340, fill=255, width=S(6)[0]), gold1, gold2)
    fill_shape(cv, lambda d: d.line(S(0, 46, 46, 50), fill=255, width=S(6)[0]), gold1, gold2)
    fill_shape(cv, lambda d: d.line(S(494, 50, 540, 46), fill=255, width=S(6)[0]), gold1, gold2)
    return save_mask(cv.out(), "aviators")


def m_pixel():
    grid = [
        "1111111111111111111111111111",
        "0111111111111111111111111110",
        "0011221111111001122111111100",
        "0011221111111001122111111100",
        "0001111111110000111111111000",
        "0000111111100000011111110000",
    ]
    cell = 20
    img = Image.new("RGBA", (len(grid[0]) * cell, len(grid) * cell), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for r, line in enumerate(grid):
        for c, ch in enumerate(line):
            if ch != "0":
                col = (10, 10, 10, 255) if ch == "1" else (255, 255, 255, 255)
                d.rectangle([c * cell, r * cell, c * cell + cell - 1, r * cell + cell - 1], fill=col)
    return save_mask(img, "pixel-shades")


def m_hearts():
    cv = Canvas(540, 220)
    for cx in (140, 400):
        m = fill_shape(cv, lambda d, cx=cx: d.polygon([(x * SS, y * SS) for x, y in heart_poly(cx, 112, 108)], fill=255),
                       (255, 92, 160, 250), (200, 20, 90, 250), 90)
        inner = m.filter(ImageFilter.MinFilter(15))
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (255, 150, 200, 200), (230, 40, 120, 210), 90), (0, 0), inner); cv.put(lay)
        shine(cv, inner, 120)
    fill_shape(cv, lambda d: d.line(cv.S(240, 80, 300, 80), fill=255, width=cv.S(8)[0]), (230, 40, 120, 255))
    return save_mask(cv.out(), "heart-glasses")


def m_stars():
    cv = Canvas(560, 240)
    for cx in (145, 415):
        m = fill_shape(cv, lambda d, cx=cx: d.polygon([(x * SS, y * SS) for x, y in star_poly(cx, 125, 125, 0.5)], fill=255),
                       (255, 236, 120, 255), (240, 150, 20, 255), 90)
        glow(cv, m, (255, 220, 80, 150), 10)
        inner = m.filter(ImageFilter.MinFilter(21))
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (255, 120, 200, 215), (120, 60, 255, 225), 60), (0, 0), inner); cv.put(lay)
        shine(cv, inner, 100)
    fill_shape(cv, lambda d: d.line(cv.S(255, 100, 305, 100), fill=255, width=cv.S(9)[0]), (250, 190, 40, 255))
    return save_mask(cv.out(), "star-glasses")


def m_nerd():
    cv = Canvas(520, 180)
    S = cv.S
    for x0 in (30, 280):
        outer = shape_mask(cv.img.size, lambda d, x0=x0: d.rounded_rectangle(S(x0, 30, x0 + 210, 160), S(30)[0], fill=255))
        inner = shape_mask(cv.img.size, lambda d, x0=x0: d.rounded_rectangle(S(x0 + 18, 48, x0 + 192, 142), S(20)[0], fill=255))
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (35, 30, 28, 255), (10, 8, 8, 255), 90), (0, 0), ImageChops.subtract(outer, inner)); cv.put(lay)
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (200, 230, 255, 40), (200, 230, 255, 18), 90), (0, 0), inner); cv.put(lay)
        d = cv.d(); d.line(S(x0 + 40, 70, x0 + 70, 60), fill=(255, 255, 255, 120), width=S(5)[0])
    fill_shape(cv, lambda d: d.rounded_rectangle(S(238, 60, 282, 80), S(8)[0], fill=255), (35, 30, 28, 255))
    tape = shape_mask(cv.img.size, lambda d: d.rectangle(S(248, 52, 272, 90), fill=255))
    lay = cv.layer(); lay.paste(Image.new("RGBA", cv.img.size, (245, 245, 235, 255)), (0, 0), tape); cv.put(lay)
    fill_shape(cv, lambda d: d.rectangle(S(0, 50, 32, 64), fill=255), (25, 22, 20, 255))
    fill_shape(cv, lambda d: d.rectangle(S(488, 50, 520, 64), fill=255), (25, 22, 20, 255))
    return save_mask(cv.out(), "nerd-glasses")


def m_monocle():
    cv = Canvas(220, 360)
    S = cv.S
    outer = shape_mask(cv.img.size, lambda d: d.ellipse(S(10, 10, 210, 210), fill=255))
    inner = shape_mask(cv.img.size, lambda d: d.ellipse(S(24, 24, 196, 196), fill=255))
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (255, 226, 140, 255), (150, 100, 30, 255), 60), (0, 0), ImageChops.subtract(outer, inner)); cv.put(lay)
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (220, 240, 255, 55), (220, 240, 255, 20), 90), (0, 0), inner); cv.put(lay)
    d = cv.d()
    d.arc(S(40, 40, 120, 120), 180, 260, fill=(255, 255, 255, 160), width=S(6)[0])
    pts = [(170 + 8 * math.sin(i / 6) , 200 + i * 4) for i in range(40)]
    d.line([(x * SS, y * SS) for x, y in pts], fill=(220, 180, 80, 255), width=S(4)[0])
    return save_mask(cv.out(), "monocle")


def m_tophat():
    cv = Canvas(420, 360)
    S = cv.S
    fill_shape(cv, lambda d: d.rounded_rectangle(S(95, 20, 325, 300), S(18)[0], fill=255), (40, 40, 46, 255), (12, 12, 14, 255), 0)
    fill_shape(cv, lambda d: d.rectangle(S(95, 225, 325, 268), fill=255), (150, 20, 40, 255), (90, 10, 25, 255), 90)
    m = fill_shape(cv, lambda d: d.ellipse(S(10, 270, 410, 345), fill=255), (45, 45, 52, 255), (8, 8, 10, 255), 90)
    shine(cv, m, 60)
    lay = cv.layer(); cv.d(lay).rectangle(S(120, 30, 150, 290), fill=(255, 255, 255, 30)); cv.put(lay.filter(ImageFilter.GaussianBlur(6 * SS)))
    return save_mask(cv.out(), "top-hat")


def m_party():
    cv = Canvas(300, 420)
    S = cv.S
    cone = shape_mask(cv.img.size, lambda d: d.polygon(S(150, 40, 285, 390, 15, 390), fill=255))
    stripes = Image.new("RGBA", cv.img.size, (60, 140, 255, 255))
    sd = ImageDraw.Draw(stripes)
    cols = [(255, 90, 150, 255), (255, 210, 60, 255), (70, 220, 160, 255)]
    for i in range(-10, 30):
        y = i * 34 * SS
        sd.polygon([(0, y), (300 * SS, y - 120 * SS), (300 * SS, y - 90 * SS), (0, y + 30 * SS)], fill=cols[i % 3])
    lay = cv.layer(); lay.paste(stripes, (0, 0), cone); cv.put(lay)
    shade = grad_fill(cv.img.size, (0, 0, 0, 0), (0, 0, 0, 90), 0)
    sh = cv.layer(); sh.paste(shade, (0, 0), cone); cv.put(sh)
    d = cv.d()
    for i in range(18):
        a = i / 18 * 2 * math.pi
        d.ellipse(S(150 + 30 * math.cos(a) - 13, 38 + 26 * math.sin(a) - 13, 150 + 30 * math.cos(a) + 13, 38 + 26 * math.sin(a) + 13), fill=(255, 245, 120, 255))
    d.ellipse(S(122, 12, 178, 66), fill=(255, 235, 90, 255))
    m = fill_shape(cv, lambda d: d.rounded_rectangle(S(8, 380, 292, 408), S(14)[0], fill=255), (255, 255, 255, 255), (220, 220, 230, 255))
    return save_mask(cv.out(), "party-hat")


def m_crown():
    cv = Canvas(460, 300)
    S = cv.S
    pts = [30, 270, 20, 80, 120, 170, 230, 40, 340, 170, 440, 80, 430, 270]
    m = fill_shape(cv, lambda d: d.polygon(S(*pts), fill=255), (255, 232, 130, 255), (190, 120, 20, 255), 90)
    glow(cv, m, (255, 210, 90, 110), 8)
    shine(cv, m, 120)
    fill_shape(cv, lambda d: d.rounded_rectangle(S(24, 230, 436, 286), S(12)[0], fill=255), (240, 190, 60, 255), (170, 110, 20, 255))
    d = cv.d()
    for x, c in ((110, (230, 30, 70)), (230, (40, 120, 255)), (350, (30, 200, 120))):
        d.ellipse(S(x - 20, 238, x + 20, 278), fill=c + (255,))
        d.ellipse(S(x - 10, 244, x, 256), fill=(255, 255, 255, 170))
    for x, y in ((20, 80), (230, 40), (440, 80)):
        d.ellipse(S(x - 16, y - 16, x + 16, y + 16), fill=(255, 245, 200, 255))
    return save_mask(cv.out(), "crown")


def m_cowboy():
    cv = Canvas(640, 330)
    S = cv.S
    brim = shape_mask(cv.img.size, lambda d: (d.ellipse(S(10, 190, 630, 320), fill=255), d.ellipse(S(10, 160, 120, 270), fill=255), d.ellipse(S(520, 160, 630, 270), fill=255)))
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (170, 110, 60, 255), (100, 60, 30, 255), 90), (0, 0), brim); cv.put(lay)
    crown = shape_mask(cv.img.size, lambda d: (d.rounded_rectangle(S(170, 40, 470, 260), S(70)[0], fill=255)))
    dent = shape_mask(cv.img.size, lambda d: d.ellipse(S(270, 20, 370, 80), fill=255))
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (190, 130, 70, 255), (120, 75, 35, 255), 0), (0, 0), ImageChops.subtract(crown, dent)); cv.put(lay)
    fill_shape(cv, lambda d: d.rectangle(S(172, 200, 468, 236), fill=255), (60, 35, 20, 255))
    shine(cv, crown, 50)
    return save_mask(cv.out(), "cowboy-hat")


def m_halo():
    cv = Canvas(420, 160)
    S = cv.S
    ring = shape_mask(cv.img.size, lambda d: d.ellipse(S(40, 40, 380, 120), outline=255, width=S(16)[0]))
    glow(cv, ring, (255, 230, 120, 200), 14)
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (255, 250, 200, 255), (255, 190, 60, 255), 90), (0, 0), ring); cv.put(lay)
    return save_mask(cv.out(), "halo")


def m_horns():
    cv = Canvas(560, 260)
    S = cv.S
    def horn(d, flip):
        pts = []
        for i in range(41):
            t = i / 40
            x = 60 + 90 * t + 40 * math.sin(t * 2.6)
            y = 250 - 220 * t ** 0.9
            pts.append((x, y))
        right = [(x + 78 * (1 - i / 40) ** 1.1, y + 14 * (1 - i / 40)) for i, (x, y) in enumerate(pts)]
        poly = pts + right[::-1]
        if flip:
            poly = [(560 - x, y) for x, y in poly]
        d.polygon([(x * SS, y * SS) for x, y in poly], fill=255)
    for flip in (False, True):
        m = fill_shape(cv, lambda d, f=flip: horn(d, f), (255, 70, 50, 255), (130, 0, 20, 255), 90)
        glow(cv, m, (255, 40, 30, 90), 8)
        shine(cv, m, 90)
    return save_mask(cv.out(), "devil-horns")


def m_cat_ears():
    cv = Canvas(600, 300)
    S = cv.S
    for flip in (False, True):
        def ear(d, inset=0, f=flip):
            p = [(60 + inset * 1.3, 290 - inset), (110 + inset * 0.2, 30 + inset * 2.2), (250 - inset * 1.5, 230 - inset * 0.3)]
            if f:
                p = [(600 - x, y) for x, y in p]
            d.polygon([(x * SS, y * SS) for x, y in p], fill=255)
        fill_shape(cv, lambda d: ear(d), (70, 60, 60, 255), (25, 20, 22, 255), 90)
        fill_shape(cv, lambda d: ear(d, 30), (255, 170, 190, 255), (230, 110, 140, 255), 90)
    return save_mask(cv.out(), "cat-ears")


def m_cat_nose():
    cv = Canvas(520, 220)
    S = cv.S
    d = cv.d()
    for side in (-1, 1):
        for i, ang in enumerate((-10, 2, 14)):
            x0 = 260 + side * 60
            x1 = 260 + side * 250
            y = 90 + i * 22
            d.line(S(x0, y, x1, y + side * 0 + math.tan(math.radians(ang)) * 190), fill=(30, 30, 30, 230), width=S(4)[0])
    fill_shape(cv, lambda d: d.polygon(S(222, 60, 298, 60, 260, 110), fill=255), (255, 140, 170, 255), (200, 70, 100, 255))
    fill_shape(cv, lambda d: d.line(S(260, 108, 260, 140), fill=255, width=S(5)[0]), (40, 30, 30, 255))
    fill_shape(cv, lambda d: d.arc(S(220, 110, 262, 160), 20, 160, fill=255, width=S(5)[0]), (40, 30, 30, 255))
    fill_shape(cv, lambda d: d.arc(S(258, 110, 300, 160), 20, 160, fill=255, width=S(5)[0]), (40, 30, 30, 255))
    return save_mask(cv.out(), "cat-nose")


def m_bunny_ears():
    cv = Canvas(460, 520)
    S = cv.S
    for cx, rot in ((150, -12), (310, 12)):
        lay_m = Image.new("L", cv.img.size, 0)
        ImageDraw.Draw(lay_m).ellipse(S(cx - 62, 10, cx + 62, 500), fill=255)
        lay_m = lay_m.rotate(rot, center=(cx * SS, 500 * SS), resample=Image.BICUBIC)
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (250, 250, 252, 255), (215, 215, 225, 255), 0), (0, 0), lay_m); cv.put(lay)
        inner = Image.new("L", cv.img.size, 0)
        ImageDraw.Draw(inner).ellipse(S(cx - 32, 60, cx + 32, 470), fill=255)
        inner = inner.rotate(rot, center=(cx * SS, 500 * SS), resample=Image.BICUBIC)
        lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (255, 185, 205, 255), (240, 140, 170, 255), 90), (0, 0), inner); cv.put(lay)
    return save_mask(cv.out(), "bunny-ears")


def m_mustache():
    cv = Canvas(460, 160)
    S = cv.S
    m = Image.new("L", cv.img.size, 0)
    for side in (-1, 1):
        lobe = Image.new("L", cv.img.size, 0)
        ImageDraw.Draw(lobe).ellipse(S(230 + side * 100 - 105, 42, 230 + side * 100 + 105, 118), fill=255)
        lobe = lobe.rotate(side * -14, center=(230 * SS, 60 * SS), resample=Image.BICUBIC)
        m = ImageChops.lighter(m, lobe)
    cut = Image.new("L", cv.img.size, 0)
    ImageDraw.Draw(cut).polygon(S(218, 140, 230, 86, 242, 140), fill=255)
    m = ImageChops.subtract(m, cut)
    lay = cv.layer(); lay.paste(grad_fill(cv.img.size, (100, 62, 34, 255), (36, 19, 9, 255), 90), (0, 0), m); cv.put(lay)
    shine(cv, m, 60)
    return save_mask(cv.out(), "mustache")


def m_clown():
    cv = Canvas(200, 200)
    S = cv.S
    m = fill_shape(cv, lambda d: d.ellipse(S(10, 10, 190, 190), fill=255), (255, 70, 70, 255), (170, 0, 20, 255), 60)
    d = cv.d(); d.ellipse(S(50, 40, 100, 80), fill=(255, 255, 255, 150))
    return save_mask(cv.out(), "clown-nose")


def m_patch():
    cv = Canvas(640, 220)
    S = cv.S
    fill_shape(cv, lambda d: d.line(S(0, 40, 640, 130), fill=255, width=S(12)[0]), (30, 30, 30, 255))
    m = fill_shape(cv, lambda d: d.ellipse(S(140, 50, 300, 200), fill=255), (40, 40, 42, 255), (5, 5, 6, 255), 90)
    shine(cv, m, 50)
    d = cv.d()
    d.line(S(190, 115, 250, 115), fill=(230, 230, 230, 230), width=S(6)[0])
    d.ellipse(S(205, 85, 235, 112), fill=(230, 230, 230, 230))
    return save_mask(cv.out(), "pirate-patch")


def m_visor():
    cv = Canvas(620, 170)
    S = cv.S
    m = fill_shape(cv, lambda d: d.rounded_rectangle(S(10, 20, 610, 150), S(65)[0], fill=255), (20, 30, 45, 250), (5, 8, 14, 252), 90)
    line = shape_mask(cv.img.size, lambda d: d.rounded_rectangle(S(70, 74, 550, 96), S(11)[0], fill=255))
    glow(cv, line, (40, 240, 255, 255), 10)
    lay = cv.layer(); lay.paste(Image.new("RGBA", cv.img.size, (190, 255, 255, 255)), (0, 0), line); cv.put(lay)
    edge = ImageChops.subtract(m, m.filter(ImageFilter.MinFilter(13)))
    lay = cv.layer(); lay.paste(Image.new("RGBA", cv.img.size, (60, 230, 255, 200)), (0, 0), edge); cv.put(lay)
    return save_mask(cv.out(), "robot-visor")


def m_blush():
    cv = Canvas(620, 160)
    S = cv.S
    lay = cv.layer(); d = cv.d(lay)
    for cx in (110, 510):
        d.ellipse(S(cx - 90, 30, cx + 90, 130), fill=(255, 90, 130, 150))
    cv.put(lay.filter(ImageFilter.GaussianBlur(18 * SS)))
    d = cv.d()
    for cx in (110, 510):
        for k in (-1, 0, 1):
            d.line(S(cx + k * 28 - 8, 70, cx + k * 28 + 8, 92), fill=(255, 255, 255, 160), width=S(4)[0])
    return save_mask(cv.out(), "blush")


def m_flowers():
    cv = Canvas(640, 260)
    S = cv.S
    rnd = random.Random(7)
    d = cv.d()
    for i in range(26):
        t = i / 25
        x = 30 + 580 * t
        y = 190 - 120 * math.sin(t * math.pi)
        d.ellipse(S(x - 26, y - 10, x + 26, y + 10), fill=(60, 150, 70, 255))
    cols = [(255, 120, 160), (255, 210, 80), (190, 130, 255), (255, 255, 255), (255, 150, 90)]
    for i in range(13):
        t = i / 12
        x = 30 + 580 * t
        y = 180 - 120 * math.sin(t * math.pi)
        r = rnd.randint(26, 38)
        c = cols[i % len(cols)]
        for k in range(6):
            a = k / 6 * 2 * math.pi + rnd.random()
            px, py = x + r * 0.6 * math.cos(a), y + r * 0.6 * math.sin(a)
            d.ellipse(S(px - r * 0.55, py - r * 0.55, px + r * 0.55, py + r * 0.55), fill=c + (255,))
        d.ellipse(S(x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35), fill=(255, 190, 40, 255))
    return save_mask(cv.out(), "flower-crown")


def m_beard():
    cv = Canvas(460, 420)
    S = cv.S
    rnd = random.Random(3)
    def shape(d):
        pts = []
        for i in range(81):
            t = i / 80 * math.pi
            x = 230 - 215 * math.cos(t)
            y = 40 + 330 * math.sin(t) ** 1.3
            pts.append((x, y))
        d.polygon([(x * SS, y * SS) for x, y in pts], fill=255)
        d.ellipse(S(150, 60, 310, 150), fill=0)
    m = fill_shape(cv, shape, (110, 70, 40, 255), (55, 32, 16, 255), 90)
    lay = cv.layer(); d = cv.d(lay)
    for _ in range(900):
        x, y = rnd.uniform(20, 440), rnd.uniform(40, 380)
        d.line(S(x, y, x + rnd.uniform(-6, 6), y + rnd.uniform(8, 18)), fill=(30, 18, 8, 140) if rnd.random() < .6 else (160, 110, 70, 120), width=S(2)[0])
    hair = cv.layer(); hair.paste(lay, (0, 0), m); cv.put(hair)
    return save_mask(cv.out(), "beard")


# ---------------------------------------------------------------- full-face masks
# Drawn on a 600x800 canvas with the eyes at (225, 330) / (375, 330) and the mouth at y=470, so
# the mid-point between eyes and mouth is the canvas centre: anchor "face", width 4.0 eye
# distances, puts the mask's eyes on the wearer's eyes.

def _face_canvas():
    cv = Canvas(600, 800)
    d = cv.d()
    for x, y in ((0, 0), (599, 799)):          # near-invisible corner dots keep the canvas centre
        d.point((x * SS, y * SS), fill=(0, 0, 0, 5))
    return cv


def _almond(cx, cy, w, h, tilt=0.0, n=60):
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        x = math.cos(t) * w / 2
        y = math.sin(t) * h / 2 * (1 - 0.35 * math.cos(t) ** 2)
        a = math.radians(tilt)
        pts.append((cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)))
    return pts


def _soft_shadow(cv, m, offset=10, blur=14, alpha=110):
    sh = Image.new("RGBA", cv.img.size, (0, 0, 0, 0))
    a = m.filter(ImageFilter.GaussianBlur(blur * SS)).point(lambda v: v * alpha // 255)
    sh.putalpha(a)
    sh = ImageChops.offset(sh, 0, offset * SS)
    cv.img = Image.alpha_composite(cv.img, sh)


def _holes(cv, polys):
    """Cut eye holes (transparent) so the wearer's own eyes show through."""
    m = Image.new("L", cv.img.size, 0)
    dm = ImageDraw.Draw(m)
    for p in polys:
        dm.polygon([(x * SS, y * SS) for x, y in p], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(1.2 * SS))
    a = np.array(cv.img.getchannel("A"), np.int16) - np.array(m, np.int16)
    cv.img.putalpha(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "L"))


def mf_porcelain():
    cv = _face_canvas(); S = cv.S
    face = lambda d: d.ellipse(S(112, 105, 488, 665), fill=255)
    m = shape_mask(cv.img.size, face)
    _soft_shadow(cv, m)
    fill_shape(cv, face, (255, 252, 246, 255), (214, 206, 196, 255), 90)
    d = cv.d()
    d.ellipse(S(112, 105, 488, 665), outline=(214, 170, 72, 255), width=S(9)[0])
    for cx in (225, 375):                     # gold eye rims
        d.polygon(S(*sum(_almond(cx, 330, 118, 62), ())), outline=(214, 170, 72, 255), width=S(6)[0])
    # forehead filigree
    for k in (-1, 1):
        d.arc(S(300 + k * 10 - (90 if k > 0 else 0), 150, 300 + k * 10 + (0 if k > 0 else 90), 250), 200 if k < 0 else 250, 340 if k < 0 else 20, fill=(214, 170, 72, 255), width=S(5)[0])
    d.ellipse(S(288, 175, 312, 199), fill=(214, 170, 72, 255))
    # blush, lips, a painted tear
    blush = cv.layer(); db = ImageDraw.Draw(blush)
    for cx in (195, 405):
        db.ellipse(S(cx - 45, 400, cx + 45, 450), fill=(240, 120, 140, 110))
    cv.put(blush.filter(ImageFilter.GaussianBlur(10 * SS)))
    d = cv.d()
    d.chord(S(255, 440, 345, 500), 0, 180, fill=(200, 30, 60, 255))
    d.chord(S(262, 448, 338, 476), 180, 360, fill=(170, 20, 50, 255))
    d.polygon(S(225, 380, 216, 408, 225, 420, 234, 408), fill=(60, 110, 200, 230))
    shine(cv, m, 70)
    _holes(cv, [_almond(225, 330, 104, 50), _almond(375, 330, 104, 50)])
    return save_mask(cv.out(), "full-porcelain")


def mf_frog():
    cv = _face_canvas(); S = cv.S
    def head(d):
        d.ellipse(S(70, 250, 530, 700), fill=255)
        d.ellipse(S(125, 205, 325, 405), fill=255)
        d.ellipse(S(275, 205, 475, 405), fill=255)
    m = shape_mask(cv.img.size, head)
    _soft_shadow(cv, m)
    fill_shape(cv, head, (150, 235, 90, 255), (60, 160, 60, 255), 90)
    d = cv.d()
    d.ellipse(S(130, 560, 470, 690), fill=(205, 245, 160, 255))           # pale chin
    for cx in (225, 375):                                                  # eye whites + rims
        d.ellipse(S(cx - 78, 252, cx + 78, 408), fill=(255, 255, 255, 255), outline=(40, 120, 40, 255), width=S(6)[0])
    d.arc(S(150, 380, 450, 560), 15, 165, fill=(40, 90, 40, 255), width=S(10)[0])   # big friendly smile
    for cx in (150, 450):
        d.ellipse(S(cx - 34, 470, cx + 34, 510), fill=(255, 140, 150, 170))
    d.ellipse(S(270, 430, 282, 442), fill=(40, 90, 40, 255)); d.ellipse(S(318, 430, 330, 442), fill=(40, 90, 40, 255))
    shine(cv, m, 80)
    _holes(cv, [_almond(225, 330, 96, 52), _almond(375, 330, 96, 52)])
    return save_mask(cv.out(), "full-frog")


def mf_robot():
    cv = _face_canvas(); S = cv.S
    head = lambda d: d.rounded_rectangle(S(105, 115, 495, 690), S(70)[0], fill=255)
    m = shape_mask(cv.img.size, head)
    _soft_shadow(cv, m)
    fill_shape(cv, head, (205, 214, 224, 255), (110, 120, 135, 255), 90)
    d = cv.d()
    d.line(S(300, 115, 300, 60), fill=(150, 160, 170, 255), width=S(10)[0])
    d.ellipse(S(282, 36, 318, 72), fill=(255, 70, 90, 255))
    d.rounded_rectangle(S(140, 280, 460, 385), S(40)[0], fill=(20, 26, 34, 255))       # visor
    for cx in (225, 375):
        d.ellipse(S(cx - 52, 300, cx + 52, 362), fill=(40, 220, 255, 255))
    d.rounded_rectangle(S(190, 450, 410, 560), S(18)[0], fill=(40, 46, 56, 255))      # grille
    for y in range(468, 550, 18):
        d.line(S(205, y, 395, y), fill=(120, 130, 145, 255), width=S(6)[0])
    for x, y in ((140, 160), (460, 160), (140, 640), (460, 640)):
        d.ellipse(S(x - 11, y - 11, x + 11, y + 11), fill=(150, 160, 172, 255), outline=(80, 88, 100, 255), width=S(3)[0])
    for x in (95, 505):
        d.rounded_rectangle(S(x - 22, 330, x + 22, 470), S(10)[0], fill=(130, 140, 155, 255))
    glow_m = shape_mask(cv.img.size, lambda dd: [dd.ellipse(S(cx - 52, 300, cx + 52, 362), fill=255) for cx in (225, 375)])
    glow(cv, glow_m, (40, 220, 255, 140), 14)
    shine(cv, m, 70)
    _holes(cv, [_almond(225, 331, 74, 34), _almond(375, 331, 74, 34)])
    return save_mask(cv.out(), "full-robot")


def mf_skull():
    cv = _face_canvas(); S = cv.S
    def head(d):
        d.ellipse(S(115, 95, 485, 560), fill=255)
        d.rounded_rectangle(S(185, 430, 415, 680), S(60)[0], fill=255)
    m = shape_mask(cv.img.size, head)
    _soft_shadow(cv, m)
    fill_shape(cv, head, (250, 246, 236, 255), (196, 188, 172, 255), 90)
    d = cv.d()
    for cx in (225, 375):
        d.ellipse(S(cx - 70, 280, cx + 70, 390), fill=(28, 24, 30, 255))
    d.polygon(S(300, 400, 272, 455, 328, 455), fill=(28, 24, 30, 255))
    d.rounded_rectangle(S(210, 500, 390, 600), S(20)[0], fill=(232, 226, 212, 255), outline=(80, 72, 70, 255), width=S(4)[0])
    for x in range(232, 390, 26):
        d.line(S(x, 500, x, 600), fill=(80, 72, 70, 255), width=S(4)[0])
    d.line(S(210, 550, 390, 550), fill=(80, 72, 70, 255), width=S(4)[0])
    for cx, col in ((300, (240, 80, 120)), (232, (255, 190, 60)), (368, (90, 200, 255))):   # sugar-skull dots
        d.ellipse(S(cx - 13, 170, cx + 13, 196), fill=col + (255,))
    d.arc(S(120, 380, 220, 470), 200, 340, fill=(240, 80, 120, 255), width=S(6)[0])
    d.arc(S(380, 380, 480, 470), 200, 340, fill=(240, 80, 120, 255), width=S(6)[0])
    shine(cv, m, 60)
    _holes(cv, [_almond(225, 332, 86, 42), _almond(375, 332, 86, 42)])
    return save_mask(cv.out(), "full-skull")


def mf_fox():
    cv = _face_canvas(); S = cv.S
    def head(d):
        d.polygon(S(90, 30, 250, 190, 120, 300), fill=255)
        d.polygon(S(510, 30, 350, 190, 480, 300), fill=255)
        d.polygon(S(60, 300, 300, 150, 540, 300, 470, 520, 300, 680, 130, 520), fill=255)
    m = shape_mask(cv.img.size, head)
    _soft_shadow(cv, m)
    fill_shape(cv, head, (255, 150, 60, 255), (215, 85, 25, 255), 90)
    d = cv.d()
    d.polygon(S(115, 75, 215, 190, 135, 255), fill=(60, 30, 25, 255))
    d.polygon(S(485, 75, 385, 190, 465, 255), fill=(60, 30, 25, 255))
    d.polygon(S(60, 300, 230, 420, 300, 470, 370, 420, 540, 300, 470, 520, 300, 680, 130, 520), fill=(255, 248, 240, 255))
    d.polygon(S(300, 260, 275, 430, 325, 430), fill=(255, 175, 90, 255))
    d.ellipse(S(272, 425, 328, 470), fill=(30, 24, 26, 255))
    d.ellipse(S(284, 432, 300, 444), fill=(255, 255, 255, 140))
    d.arc(S(250, 455, 300, 515), 20, 160, fill=(70, 50, 50, 255), width=S(5)[0])
    d.arc(S(300, 455, 350, 515), 20, 160, fill=(70, 50, 50, 255), width=S(5)[0])
    for cx in (225, 375):
        d.polygon(S(*sum(_almond(cx, 330, 120, 58, tilt=(-12 if cx < 300 else 12)), ())), fill=(60, 30, 25, 255))
    shine(cv, m, 60)
    _holes(cv, [_almond(225, 330, 96, 42, tilt=-12), _almond(375, 330, 96, 42, tilt=12)])
    return save_mask(cv.out(), "full-fox")


def mf_alien():
    cv = _face_canvas(); S = cv.S
    def head(d):
        d.ellipse(S(80, 60, 520, 520), fill=255)
        d.polygon(S(95, 360, 505, 360, 360, 660, 300, 690, 240, 660), fill=255)
    m = shape_mask(cv.img.size, head)
    _soft_shadow(cv, m)
    fill_shape(cv, head, (180, 225, 170, 255), (110, 160, 110, 255), 90)
    d = cv.d()
    for cx, tilt in ((215, 25), (385, -25)):
        d.polygon(S(*sum(_almond(cx, 340, 170, 100, tilt=tilt), ())), fill=(14, 16, 20, 255))
        d.ellipse(S(cx - 30, 300, cx - 8, 322), fill=(255, 255, 255, 120))
    d.ellipse(S(288, 470, 296, 480), fill=(60, 90, 60, 255)); d.ellipse(S(304, 470, 312, 480), fill=(60, 90, 60, 255))
    d.line(S(270, 560, 330, 560), fill=(60, 90, 60, 255), width=S(5)[0])
    shine(cv, m, 70)
    _holes(cv, [_almond(225, 332, 70, 30), _almond(375, 332, 70, 30)])
    return save_mask(cv.out(), "full-alien")


MASK_DEFS = [
    # id, name, [(file-func, anchor, width (eye distances), dx, dy)]
    ("shades", "Shades", [(m_shades, "eyes", 2.35, 0, 0.05)]),
    ("aviators", "Aviators", [(m_aviators, "eyes", 2.45, 0, 0.12)]),
    ("pixel-shades", "8-bit shades", [(m_pixel, "eyes", 2.5, 0, 0.1)]),
    ("heart-glasses", "Heart glasses", [(m_hearts, "eyes", 2.5, 0, 0.05)]),
    ("star-glasses", "Star glasses", [(m_stars, "eyes", 2.6, 0, 0.05)]),
    ("nerd-glasses", "Nerd glasses", [(m_nerd, "eyes", 2.35, 0, 0.08)]),
    ("robot-visor", "Robot visor", [(m_visor, "eyes", 2.75, 0, 0.05)]),
    ("pirate", "Pirate", [(m_patch, "eyes", 2.9, 0, 0.0)]),
    ("gentleman", "Gentleman", [(m_tophat, "top", 2.4, 0, -0.95), (m_monocle, "eyes", 0.85, -0.5, 0.42), (m_mustache, "mouth", 1.55, 0, -0.33)]),
    ("party", "Party", [(m_party, "top", 1.5, 0.25, -1.15)]),
    ("crown", "Royal", [(m_crown, "top", 2.1, 0, -0.65)]),
    ("cowboy", "Cowboy", [(m_cowboy, "top", 3.6, 0, -0.5)]),
    ("halo", "Angel", [(m_halo, "top", 2.3, 0, -1.05)]),
    ("devil", "Devil", [(m_horns, "top", 2.9, 0, -0.6)]),
    ("cat", "Cat", [(m_cat_ears, "top", 3.1, 0, -0.55), (m_cat_nose, "nose", 2.6, 0, 0.25)]),
    ("bunny", "Bunny", [(m_bunny_ears, "top", 2.2, 0, -1.25), (m_clown, "nose", 0.32, 0, 0.05)]),
    ("mustache", "Mustache", [(m_mustache, "mouth", 1.55, 0, -0.33)]),
    ("beard", "Beard", [(m_beard, "mouth", 2.5, 0, 0.55)]),
    ("clown", "Clown nose", [(m_clown, "nose", 0.6, 0, 0.05)]),
    ("blush", "Blush", [(m_blush, "nose", 2.8, 0, 0.05)]),
    ("flowers", "Flower crown", [(m_flowers, "top", 2.9, 0, -0.45)]),
    ("full-porcelain", "Porcelain", [(mf_porcelain, "face", 4.0, 0, 0)]),
    ("full-frog", "Frog", [(mf_frog, "face", 4.0, 0, 0)]),
    ("full-robot", "Robot", [(mf_robot, "face", 4.0, 0, 0)]),
    ("full-skull", "Sugar skull", [(mf_skull, "face", 4.0, 0, 0)]),
    ("full-fox", "Fox", [(mf_fox, "face", 4.0, 0, 0)]),
    ("full-alien", "Alien", [(mf_alien, "face", 4.0, 0, 0)]),
]


def build_masks():
    out = []
    cache = {}
    for mid, name, parts in MASK_DEFS:
        pl = []
        for fn, anchor, width, dx, dy in parts:
            if fn not in cache:
                cache[fn] = fn()
            pl.append({"file": cache[fn], "anchor": anchor, "width": width, "dx": dx, "dy": dy})
        out.append({"id": mid, "name": name, "parts": pl})
    with open(os.path.join(MASKS, "masks.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print(len(out), "masks")


# ---------------------------------------------------------------- backgrounds

W, H = 1920, 1080


def np_grad(c_top, c_bot, w=W, h=H):
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    return (np.array(c_top, np.float32) * (1 - t) + np.array(c_bot, np.float32) * t) * np.ones((1, w, 1), np.float32)


def radial(cx, cy, r, w=W, h=H):
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    return np.clip(1 - np.hypot(xx - cx, yy - cy) / r, 0, 1)


def to_img(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")


def blur(img, r):
    return img.filter(ImageFilter.GaussianBlur(r))


def stars(img, n, seed, maxr=2.2, ymax=1.0):
    rnd = random.Random(seed)
    d = ImageDraw.Draw(img)
    for _ in range(n):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H * ymax) ** 1.0
        r = rnd.random() ** 3 * maxr + 0.4
        a = rnd.randint(120, 255)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(a, a, min(255, a + 20)))
    return img


def noise(w, h, scale, seed, octaves=4):
    rnd = np.random.RandomState(seed)
    acc = np.zeros((h, w), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        s = max(2, int(scale * 2 ** o))
        n = rnd.rand(max(2, h * s // w + 2), s + 2).astype(np.float32)
        up = np.array(Image.fromarray((n * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255
        acc += up * amp
        tot += amp
        amp *= 0.5
    return acc / tot


def bg_studio():
    a = np_grad((34, 38, 44), (12, 13, 16))
    a += radial(W * 0.5, H * 0.38, W * 0.55)[..., None] * np.array([46, 50, 56], np.float32)
    a += (noise(W, H, 3, 1, 2)[..., None] - 0.5) * 6
    return to_img(a)


def bg_aurora():
    a = np_grad((6, 10, 28), (14, 32, 48))
    img = stars(to_img(a), 900, 2, 1.8, 0.75)
    a = np.array(img, np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for k, (col, off, amp, th) in enumerate([((60, 255, 170), 0.33, 90, 120), ((120, 120, 255), 0.25, 70, 90), ((40, 220, 220), 0.42, 60, 70)]):
        center = H * off + amp * np.sin(xx / W * 2 * math.pi * (1.2 + k * 0.3) + k)
        band = np.exp(-((yy - center) / th) ** 2) * (0.6 + 0.4 * noise(W, H, 6, 10 + k, 3))
        streak = 0.65 + 0.35 * np.sin(xx / 9 + noise(W, H, 4, 20 + k, 2) * 20)
        a += (band * streak)[..., None] * np.array(col, np.float32) * 0.75
    img = to_img(a)
    d = ImageDraw.Draw(img)
    pts = [(0, H)] + [(x, H * 0.82 - 60 * math.sin(x / 300) - 40 * math.sin(x / 97)) for x in range(0, W + 20, 20)] + [(W, H)]
    d.polygon(pts, fill=(4, 8, 14))
    return img


def bg_sunset():
    a = np_grad((40, 30, 90), (255, 150, 90))
    a += radial(W * 0.5, H * 0.66, W * 0.45)[..., None] ** 2 * np.array([90, 60, 0], np.float32)
    img = to_img(a)
    d = ImageDraw.Draw(img)
    d.ellipse([W / 2 - 150, H * 0.6 - 150, W / 2 + 150, H * 0.6 + 150], fill=(255, 220, 140))
    img = blur(img, 2)
    d = ImageDraw.Draw(img)
    for k, (col, base, amp, f) in enumerate([((120, 60, 100), 0.66, 90, 380), ((80, 40, 80), 0.74, 70, 260), ((40, 22, 50), 0.84, 50, 190)]):
        pts = [(0, H)] + [(x, H * base - amp * abs(math.sin(x / f + k)) - 25 * math.sin(x / 61 + k)) for x in range(0, W + 10, 10)] + [(W, H)]
        d.polygon(pts, fill=col)
    return img


def bg_bokeh():
    a = np_grad((10, 16, 40), (30, 12, 40))
    img = to_img(a)
    rnd = random.Random(5)
    for layer, (n, rr, bl) in enumerate([(30, (80, 160), 18), (40, (40, 90), 8), (25, (20, 45), 3)]):
        lay = Image.new("RGB", (W, H), (0, 0, 0))
        d = ImageDraw.Draw(lay)
        for _ in range(n):
            x, y, r = rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(*rr)
            c = rnd.choice([(255, 170, 80), (255, 90, 140), (90, 180, 255), (120, 255, 200), (255, 230, 140)])
            k = rnd.uniform(0.35, 0.8)
            d.ellipse([x - r, y - r, x + r, y + r], fill=tuple(int(v * k) for v in c))
        img = ImageChops.add(img, blur(lay, bl))
    return img


def bg_synthwave():
    a = np_grad((20, 6, 40), (120, 30, 110))
    img = stars(to_img(a), 400, 8, 1.6, 0.5)
    d = ImageDraw.Draw(img)
    cx, cy, r = W / 2, H * 0.5, 260
    sun = Image.new("L", (W, H), 0)
    ImageDraw.Draw(sun).ellipse([cx - r, cy - r - 60, cx + r, cy + r - 60], fill=255)
    for i in range(7):
        y = cy - 60 + 40 + i * 30
        ImageDraw.Draw(sun).rectangle([0, y, W, y + 4 + i * 2], fill=0)
    sg = grad_fill((W, H), (255, 230, 90, 255), (255, 60, 150, 255), 90).convert("RGB")
    img.paste(sg, (0, 0), sun)
    img = ImageChops.add(img, blur(Image.composite(sg, Image.new("RGB", (W, H)), sun), 40))
    d = ImageDraw.Draw(img)
    hz = H * 0.62
    d.rectangle([0, hz, W, H], fill=(18, 4, 30))
    for i in range(1, 22):
        y = hz + (H - hz) * (i / 21) ** 2.2
        d.line([0, y, W, y], fill=(255, 60, 200), width=2)
    for k in range(-30, 31):
        d.line([W / 2 + k * 40, hz, W / 2 + k * 260, H], fill=(255, 60, 200), width=2)
    glowl = blur(img, 6)
    return ImageChops.lighter(img, glowl)


def bg_ocean():
    a = np_grad((120, 190, 235), (230, 240, 245), W, int(H * 0.55))
    sea = np_grad((40, 120, 170), (10, 50, 90), W, H - int(H * 0.55))
    a = np.concatenate([a, sea], 0)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    waves = np.sin(xx / 37 + np.sin(yy / 13) * 2 + yy / 5) * (yy > H * 0.55) * np.clip((yy - H * 0.55) / H * 2, 0, None) ** 0.7
    a += waves[..., None] * 18
    a += radial(W * 0.7, H * 0.3, 260)[..., None] ** 2 * 80
    return blur(to_img(a), 1)


def bg_paper():
    a = np_grad((236, 228, 214), (214, 204, 188))
    a += (noise(W, H, 40, 9, 3)[..., None] - 0.5) * 16
    a += radial(W * 0.3, H * 0.2, W)[..., None] * 18
    return to_img(a)


def bg_mint():
    a = np.zeros((H, W, 3), np.float32) + np.array([10, 24, 22], np.float32)
    for (x, y, r, c) in [(0.2, 0.3, 0.55, (46, 229, 157)), (0.85, 0.2, 0.5, (31, 209, 193)), (0.6, 0.95, 0.55, (60, 120, 255)), (0.05, 0.95, 0.4, (180, 255, 140))]:
        a += radial(W * x, H * y, W * r)[..., None] ** 1.6 * np.array(c, np.float32) * 0.85
    return blur(to_img(a), 30)


def bg_nebula():
    a = np.zeros((H, W, 3), np.float32) + np.array([4, 4, 12], np.float32)
    n1, n2 = noise(W, H, 3, 31, 6), noise(W, H, 4, 32, 6)
    a += (np.clip(n1 - 0.45, 0, 1) * 2.4)[..., None] ** 1.5 * np.array([180, 60, 200], np.float32)
    a += (np.clip(n2 - 0.48, 0, 1) * 2.6)[..., None] ** 1.5 * np.array([40, 140, 255], np.float32)
    img = stars(to_img(a), 1500, 33, 2.4)
    return ImageChops.lighter(img, blur(img, 3))


def bg_forest():
    a = np_grad((205, 222, 214), (150, 175, 165))
    img = to_img(a)
    rnd = random.Random(12)
    layers = [(170, 192, 182), (132, 158, 148), (96, 124, 114), (58, 84, 76), (28, 44, 40)]
    for k, col in enumerate(layers):
        lay = Image.new("L", (W, H), 0)
        d = ImageDraw.Draw(lay)
        base = H * (0.5 + k * 0.1)
        for _ in range(22 + k * 5):
            x = rnd.uniform(-60, W + 60)
            sc = rnd.uniform(0.8, 1.2) * (1 + k * 0.12)
            th = 230 * sc
            for tier in range(6):
                ty = base - th + tier * th / 6.5
                tw = (28 + tier * 17) * sc
                d.polygon([(x, ty - th / 7), (x - tw, ty + th / 5), (x + tw, ty + th / 5)], fill=255)
            d.rectangle([x - 6 * sc, base, x + 6 * sc, base + 60], fill=255)
        d.rectangle([0, base + 40, W, H], fill=255)
        img.paste(Image.new("RGB", (W, H), col), (0, 0), lay.filter(ImageFilter.GaussianBlur(max(0, 2.5 - k * 0.6))))
        fog = to_img(np_grad((225, 235, 230), (190, 205, 198)))
        img = Image.blend(img, fog, 0.12 if k < 4 else 0.04)
    return img


def bg_city():
    a = np_grad((10, 12, 30), (40, 30, 70))
    img = to_img(a)
    rnd = random.Random(21)
    for k, (shade, hmin, hmax) in enumerate([(26, 200, 500), (16, 300, 700), (8, 250, 560)]):
        d = ImageDraw.Draw(img)
        x = -40
        while x < W:
            bw = rnd.uniform(70, 170)
            bh = rnd.uniform(hmin, hmax)
            top = H - bh
            d.rectangle([x, top, x + bw, H], fill=(shade, shade + 2, shade + 12))
            for wy in range(int(top) + 14, H - 10, 22):
                for wx in range(int(x) + 10, int(x + bw) - 10, 18):
                    if rnd.random() < 0.33 - k * 0.08:
                        c = rnd.choice([(255, 210, 120), (255, 240, 200), (140, 200, 255)])
                        d.rectangle([wx, wy, wx + 8, wy + 11], fill=tuple(int(v * (0.5 + 0.2 * k)) for v in c))
            x += bw + rnd.uniform(4, 20)
        img = blur(img, 2.5 - k)
    return ImageChops.lighter(img, blur(img, 10))


def bg_loft():
    img = Image.new("RGB", (W, H), (120, 62, 44))
    d = ImageDraw.Draw(img)
    rnd = random.Random(4)
    bw, bh = 150, 56
    for r in range(H // bh + 2):
        off = (r % 2) * bw / 2
        for c in range(-1, W // bw + 2):
            x, y = c * bw + off, r * bh
            k = rnd.uniform(0.75, 1.15)
            col = (int(150 * k), int(76 * k), int(52 * k))
            d.rectangle([x + 3, y + 3, x + bw - 3, y + bh - 3], fill=col)
    a = np.array(img, np.float32)
    a *= (0.35 + 0.9 * radial(W * 0.55, H * 0.35, W * 0.75))[..., None]
    a += (noise(W, H, 60, 5, 2)[..., None] - 0.5) * 30
    return blur(to_img(a), 1.2)


BG_DEFS = [("studio", "Studio", bg_studio), ("mint", "Mint glow", bg_mint), ("aurora", "Aurora", bg_aurora),
           ("sunset", "Sunset", bg_sunset), ("bokeh", "Bokeh lights", bg_bokeh), ("synthwave", "Synthwave", bg_synthwave),
           ("city", "Night city", bg_city), ("nebula", "Nebula", bg_nebula), ("ocean", "Ocean", bg_ocean),
           ("forest", "Misty forest", bg_forest), ("loft", "Brick loft", bg_loft), ("paper", "Paper", bg_paper)]


def build_backgrounds():
    os.makedirs(BGS, exist_ok=True)
    meta = []
    for bid, name, fn in BG_DEFS:
        img = fn().convert("RGB")
        img.save(os.path.join(BGS, bid + ".jpg"), quality=90, optimize=True)
        meta.append({"id": bid, "name": name, "file": bid + ".jpg"})
        print("bg", bid)
    with open(os.path.join(BGS, "backgrounds.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=1)


if __name__ == "__main__":
    build_masks()
    build_backgrounds()
