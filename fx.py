"""Creative pipeline: colour grading, stylise effects, background removal / green screen,
face tracking, face masks, beauty and overlays.

Everything here works on BGR uint8 frames at output size and is written to stay inside a
few milliseconds per frame. The two neural networks (YuNet face detector, MODNet person
matting) run on their own threads, so the video never waits for them.
"""
import json
import math
import os
import threading
import time

import cv2
import numpy as np

import config

MODELS = os.path.join(config.BASE, "models")
ASSETS = os.path.join(config.BASE, "assets")
USER_MASKS = os.path.join(config.DATA, "masks")
USER_BGS = os.path.join(config.DATA, "backgrounds")
FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")


# ================================================================ colour grading

def _hue_rgb(h):
    """Hue (degrees) → unit RGB offset centred on zero."""
    c = np.array([math.cos(math.radians(h - a)) for a in (0, 120, 240)], np.float32)
    return c / max(1e-6, np.abs(c).max())


# Looks: starting points for the grade. Keys are the tone controls in config.TONE_DEFAULT.
LOOKS = [
    ("Natural", {}),
    ("Bright & clean", {"exposure": 10, "gamma": 12, "contrast": 6, "vibrance": 12, "highlights": -10}),
    ("Warm", {"exposure": 4, "gamma": 6, "warmth": 30, "tint": 4, "vibrance": 10, "vignette": 15}),
    ("Cool", {"warmth": -28, "tint": -4, "vibrance": 6, "vignette": 10}),
    ("Punchy", {"exposure": 4, "contrast": 22, "gamma": -8, "warmth": 6, "vibrance": 35, "vignette": 25}),
    ("Low light", {"exposure": 18, "gamma": 40, "warmth": 4, "vibrance": 12, "vignette": 30, "highlights": -20}),
    ("Cinematic", {"contrast": 18, "split_shadow": 190, "split_high": 30, "split_amount": 45, "saturation": -8, "vignette": -30, "fade": 8}),
    ("Teal & orange", {"contrast": 14, "split_shadow": 185, "split_high": 28, "split_amount": 70, "vibrance": 18}),
    ("Golden hour", {"exposure": 6, "warmth": 45, "tint": 8, "split_high": 40, "split_amount": 35, "vibrance": 15, "vignette": -15}),
    ("Moonlight", {"exposure": -6, "warmth": -40, "tint": 6, "saturation": -25, "contrast": 10, "vignette": -35}),
    ("Matte film", {"fade": 30, "contrast": -10, "saturation": -12, "split_shadow": 210, "split_amount": 25, "grain": 25}),
    ("Vintage", {"fade": 22, "warmth": 25, "saturation": -30, "split_shadow": 30, "split_high": 50, "split_amount": 30, "vignette": -40, "grain": 35}),
    ("Kodachrome", {"contrast": 20, "saturation": 18, "warmth": 12, "split_shadow": 200, "split_amount": 20, "fade": 6}),
    ("Faded", {"fade": 40, "contrast": -20, "saturation": -20, "highlights": -15}),
    ("Pastel", {"exposure": 12, "fade": 25, "contrast": -25, "saturation": -15, "tint": 10, "warmth": 6}),
    ("Vivid", {"contrast": 12, "saturation": 30, "vibrance": 30, "sharpen": 25}),
    ("Dramatic", {"contrast": 40, "highlights": -30, "gamma": -12, "saturation": -15, "vignette": -45, "sharpen": 30}),
    ("Bleach bypass", {"contrast": 35, "saturation": -55, "highlights": -10, "sharpen": 20, "vignette": -20}),
    ("Cyberpunk", {"contrast": 18, "split_shadow": 280, "split_high": 175, "split_amount": 80, "saturation": 20, "tint": 25}),
    ("Arctic", {"exposure": 8, "warmth": -55, "saturation": -20, "highlights": 10, "fade": 10}),
    ("Rose", {"tint": 30, "warmth": 14, "fade": 12, "split_high": 330, "split_amount": 30}),
    ("Forest", {"tint": -25, "warmth": 5, "split_shadow": 150, "split_amount": 35, "contrast": 10}),
    ("Sepia", {"sepia": 100, "contrast": 8, "vignette": -30, "grain": 15}),
    ("Mono", {"saturation": -100, "vignette": 20}),
    ("Noir", {"saturation": -100, "contrast": 45, "gamma": -15, "vignette": -55, "grain": 30}),
    ("Silver", {"saturation": -100, "contrast": 15, "fade": 15, "exposure": 8, "highlights": 10}),
    ("Infrared", {"infrared": 100, "contrast": 15}),
]
LOOK_NAMES = [n for n, _ in LOOKS]


def look_tone(name):
    base = dict(config.TONE_DEFAULT)
    base.update(dict(LOOKS)[name] if name in dict(LOOKS) else {})
    base["look"] = name
    return base


class Grade:
    """Exposure, contrast, curves, white balance, split toning, saturation, vignette, grain, sharpen."""

    KEYS = ("exposure", "gamma", "contrast", "highlights", "warmth", "tint", "vibrance", "saturation", "vignette",
            "fade", "split_amount", "grain", "sharpen", "sepia", "infrared")

    def __init__(self, t, w, h):
        g = lambda k: float(t.get(k, 0) or 0)
        self.identity = not any(g(k) for k in self.KEYS)
        if self.identity:
            return
        x = np.arange(256, dtype=np.float32) / 255.0
        y = np.clip(x * 2.0 ** (g("exposure") / 100.0 * 1.5), 0, 1)
        gm = g("gamma")
        y = y ** (1.0 / (1.0 + gm / 100.0 * 0.6) if gm >= 0 else 1.0 - gm / 100.0 * 0.6)
        c = g("contrast") / 100.0
        if c:
            s = y * y * (3 - 2 * y)                        # smoothstep S-curve
            y = y + (s - y) * c * 1.6 if c > 0 else 0.5 + (y - 0.5) * (1 + c * 0.6)
        hl = g("highlights") / 100.0
        if hl:
            wt = np.clip((y - 0.5) * 2, 0, 1) ** 1.5
            y = y + wt * hl * 0.25 * (1 - y if hl > 0 else y)
        y = np.clip(y, 0, 1)
        fade = g("fade") / 100.0
        y = fade * 0.14 + y * (1 - fade * 0.2)
        warm, tint = g("warmth") / 100.0, g("tint") / 100.0
        mul = np.array([1.0 - 0.18 * warm + 0.06 * tint, 1.0 - 0.10 * tint, 1.0 + 0.14 * warm + 0.06 * tint], np.float32)
        lut = y[:, None] * mul[None, :]                    # (256, 3) in BGR order
        sa = g("split_amount") / 100.0
        if sa:
            sh = _hue_rgb(g("split_shadow"))[::-1]         # RGB → BGR
            hi = _hue_rgb(g("split_high"))[::-1]
            ws = (1 - y) ** 2
            wh = y ** 2
            lut = lut + sa * 0.09 * (ws[:, None] * sh[None, :] + wh[:, None] * hi[None, :])
        self.lut = (np.clip(lut, 0, 1) * 255 + 0.5).astype(np.uint8).reshape(1, 256, 3)
        sat = 1.0 + g("saturation") / 100.0 + g("vibrance") / 100.0 * 0.6
        self.sat = None if abs(sat - 1) < 1e-3 else sat
        self.sepia = g("sepia") / 100.0
        self.infrared = g("infrared") / 100.0
        v = g("vignette") / 100.0
        self.vig = None
        if v:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            r2 = ((xx - w / 2) / (w / 2)) ** 2 * (w / h) + ((yy - h / 2) / (h / 2)) ** 2
            r2 /= r2.max()
            gain = 1.0 + 0.55 * v * r2 ** 1.5 if v > 0 else 1.0 + 0.85 * v * r2 ** 1.2
            m = np.clip(gain * 128, 0, 255).astype(np.uint8)
            self.vig = cv2.merge([m, m, m])
        self.grain = g("grain") / 100.0
        self.noise = None
        if self.grain:
            rnd = np.random.default_rng(1)
            n = rnd.normal(128, 40, (h + 64, w + 64)).clip(0, 255).astype(np.uint8)
            n = cv2.GaussianBlur(n, (0, 0), 0.7)
            self.noise = cv2.merge([n, n, n])
        self.sharp = g("sharpen") / 100.0

    def apply(self, img):
        if self.identity:
            return img
        if self.infrared:
            b, gg, r = cv2.split(img)
            ir = cv2.merge([b, r, gg])                    # swap channels for a false-colour look
            img = cv2.addWeighted(img, 1 - self.infrared, ir, self.infrared, 0)
        img = cv2.LUT(img, self.lut)
        if self.sat is not None:
            gray = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            img = cv2.addWeighted(img, self.sat, gray, 1 - self.sat, 0)
        if self.sepia:
            k = np.array([[0.131, 0.534, 0.272], [0.168, 0.686, 0.349], [0.189, 0.769, 0.393]], np.float32)
            sep = cv2.transform(img, k)
            img = cv2.addWeighted(img, 1 - self.sepia, sep, self.sepia, 0) if self.sepia < 1 else sep
        if self.sharp:
            bl = cv2.GaussianBlur(img, (0, 0), 1.3)
            img = cv2.addWeighted(img, 1 + self.sharp * 1.2, bl, -self.sharp * 1.2, 0)
        if self.vig is not None and self.vig.shape[:2] == img.shape[:2]:
            img = cv2.multiply(img, self.vig, scale=1 / 128.0)
        if self.noise is not None:
            h, w = img.shape[:2]
            ox, oy = np.random.randint(0, 64, 2)
            n = self.noise[oy:oy + h, ox:ox + w]
            if n.shape[:2] == img.shape[:2]:
                k = self.grain * 0.35
                img = cv2.addWeighted(img, 1.0, n, k, -128 * k)
        return img


# ================================================================ stylise effects

def _posterize_lut(levels):
    x = np.arange(256)
    step = 255.0 / (levels - 1)
    return (np.round(x / step) * step).clip(0, 255).astype(np.uint8)


def _glyph_atlas(chars, cell, color=(255, 255, 255)):
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype(os.path.join(FONTS, "consolab.ttf"), int(cell * 1.15))
    except OSError:
        font = ImageFont.load_default()
    tiles = []
    for ch in chars:
        im = Image.new("L", (cell, cell), 0)
        d = ImageDraw.Draw(im)
        bb = d.textbbox((0, 0), ch, font=font)
        d.text(((cell - (bb[2] - bb[0])) / 2 - bb[0], (cell - (bb[3] - bb[1])) / 2 - bb[1]), ch, fill=255, font=font)
        tiles.append(np.array(im))
    return np.stack(tiles)                                 # (n, cell, cell)


class Stylize:
    """One stylise effect at a time, blended with the original by `amount`."""

    EFFECTS = [
        ("none", "None"), ("cartoon", "Cartoon"), ("comic", "Comic book"), ("sketch", "Pencil sketch"),
        ("color-sketch", "Colour sketch"), ("watercolor", "Watercolour"), ("halftone", "Halftone"),
        ("ascii", "ASCII"), ("matrix", "Matrix"), ("pixelate", "Pixel art"), ("posterize", "Pop art"),
        ("duotone", "Duotone"), ("thermal", "Thermal"), ("night-vision", "Night vision"), ("vhs", "VHS"),
        ("glitch", "Glitch"), ("crt", "Retro CRT"), ("neon", "Neon edges"), ("emboss", "Emboss"),
        ("dreamy", "Dreamy glow"), ("tilt-shift", "Tilt-shift"), ("mirror", "Mirror world"),
        ("kaleido", "Kaleidoscope"), ("invert", "Negative"),
    ]
    NAMES = dict(EFFECTS)

    def __init__(self):
        self._cache = {}
        self.t0 = time.time()

    def _get(self, key, fn):
        v = self._cache.get(key)
        if v is None:
            v = self._cache[key] = fn()
        return v

    def apply(self, img, name, amount=1.0, faces=None):
        if not name or name == "none" or amount <= 0:
            return img
        fn = getattr(self, "fx_" + name.replace("-", "_"), None)
        if fn is None:
            return img
        out = fn(img)
        if amount >= 0.999 or out.shape != img.shape:
            return out
        return cv2.addWeighted(out, amount, img, 1 - amount, 0)

    # --- effects
    def fx_cartoon(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        for _ in range(2):
            sm = cv2.bilateralFilter(sm, 7, 40, 7)
        col = cv2.LUT(cv2.resize(sm, (w, h)), _posterize_lut(7))
        gray = cv2.medianBlur(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), 5)
        edges = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 9, 4)
        edges = cv2.resize(edges, (w, h))
        return cv2.bitwise_and(col, cv2.cvtColor(edges, cv2.COLOR_GRAY2BGR))

    def fx_comic(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
        sm = cv2.bilateralFilter(sm, 9, 60, 9)
        hsv = cv2.cvtColor(sm, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = cv2.LUT(hsv[..., 1], np.clip(np.arange(256) * 1.5, 0, 255).astype(np.uint8))
        col = cv2.LUT(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), _posterize_lut(4))
        gray = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
        ed = cv2.Canny(cv2.GaussianBlur(gray, (0, 0), 1.2), 40, 110)
        ed = cv2.dilate(ed, np.ones((2, 2), np.uint8))
        col[ed > 0] = (20, 16, 16)
        return cv2.resize(col, (w, h), interpolation=cv2.INTER_LINEAR)

    def _dodge(self, img):
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(255 - gray, (0, 0), 6)
        return cv2.divide(gray, 255 - blur, scale=256)

    def fx_sketch(self, img):
        s = self._dodge(img)
        s = cv2.LUT(s, (np.clip(np.arange(256) / 255.0, 0, 1) ** 2.2 * 255).astype(np.uint8))
        return cv2.cvtColor(s, cv2.COLOR_GRAY2BGR)

    def fx_color_sketch(self, img):
        s = self._dodge(img)
        s = cv2.cvtColor(cv2.LUT(s, (np.clip(np.arange(256) / 255.0, 0, 1) ** 1.6 * 255).astype(np.uint8)), cv2.COLOR_GRAY2BGR)
        soft = cv2.GaussianBlur(img, (0, 0), 3)
        return cv2.multiply(soft, s, scale=1 / 255.0)

    def fx_watercolor(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        sm = cv2.medianBlur(sm, 5)
        sm = cv2.bilateralFilter(sm, 9, 60, 9)
        out = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
        ed = cv2.Canny(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY), 30, 90)
        ed = cv2.GaussianBlur(cv2.resize(ed, (w, h)), (0, 0), 1.5)
        paper = self._get(("paper", w, h), lambda: cv2.merge([np.random.default_rng(3).normal(128, 6, (h, w)).clip(0, 255).astype(np.uint8)] * 3))
        out = cv2.subtract(out, cv2.cvtColor(ed // 3, cv2.COLOR_GRAY2BGR))
        return cv2.addWeighted(out, 1.04, paper, 1.0, 8 - 128)

    def fx_halftone(self, img):
        h, w = img.shape[:2]
        cell = max(6, w // 140)
        cols, rows = w // cell, h // cell
        levels = 12
        atlas = self._get(("dots", cell), lambda: np.stack([
            cv2.circle(np.zeros((cell, cell), np.uint8), (cell // 2, cell // 2), max(0, int(round(cell * 0.72 * (i / (levels - 1)) ** 0.5))), 255, -1, cv2.LINE_AA)
            for i in range(levels)]))
        small = cv2.resize(img, (cols, rows), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        idx = ((255 - g.astype(np.int32)) * (levels - 1) // 255)
        tiles = atlas[idx]                                       # rows, cols, cell, cell
        dots = tiles.transpose(0, 2, 1, 3).reshape(rows * cell, cols * cell)
        canvas = self._get(("htc", rows, cols, cell), lambda: np.full((rows * cell, cols * cell, 3), (232, 240, 246), np.uint8))
        colr = cv2.resize(cv2.convertScaleAbs(cv2.LUT(small, _posterize_lut(4)), alpha=0.6), (cols * cell, rows * cell), interpolation=cv2.INTER_NEAREST)
        m = cv2.cvtColor(dots, cv2.COLOR_GRAY2BGR)
        out = cv2.add(cv2.multiply(canvas, 255 - m, scale=1 / 255.0), cv2.multiply(colr, m, scale=1 / 255.0))
        return cv2.resize(out, (w, h), interpolation=cv2.INTER_LINEAR)

    def _ascii(self, img, green):
        h, w = img.shape[:2]
        cell = max(8, w // 120)
        cols, rows = w // cell, h // cell
        chars = " .:-=+*#%@" if not green else " .:-=+*01ｱ#@"[:12].replace("ｱ", "7")
        atlas = self._get(("ascii", cell, chars), lambda: _glyph_atlas(chars, cell))
        small = cv2.resize(img, (cols, rows), interpolation=cv2.INTER_AREA)
        g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        g = cv2.equalizeHist(g)
        idx = (g.astype(np.int32) * (len(chars) - 1) // 255)
        tiles = atlas[idx]
        txt = tiles.transpose(0, 2, 1, 3).reshape(rows * cell, cols * cell)
        if green:
            out = np.zeros((rows * cell, cols * cell, 3), np.uint8)
            txt = cv2.convertScaleAbs(txt, alpha=1.5)
            out[..., 1] = txt
            out[..., 0] = txt // 3
            out[..., 2] = txt // 4
            glow = cv2.GaussianBlur(out, (0, 0), 3)
            out = cv2.add(out, glow)
        else:
            colr = cv2.resize(cv2.convertScaleAbs(small, alpha=1.35, beta=40), (cols * cell, rows * cell), interpolation=cv2.INTER_NEAREST)
            out = cv2.multiply(colr, cv2.cvtColor(txt, cv2.COLOR_GRAY2BGR), scale=1 / 110.0)
        return cv2.resize(out, (w, h), interpolation=cv2.INTER_NEAREST)

    def fx_ascii(self, img):
        return self._ascii(img, False)

    def fx_matrix(self, img):
        return self._ascii(img, True)

    def fx_pixelate(self, img):
        h, w = img.shape[:2]
        b = max(6, w // 96)
        sm = cv2.resize(img, (w // b, h // b), interpolation=cv2.INTER_AREA)
        sm = cv2.LUT(sm, _posterize_lut(10))
        return cv2.resize(sm, (w, h), interpolation=cv2.INTER_NEAREST)

    def fx_posterize(self, img):
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = cv2.LUT(hsv[..., 1], np.clip(np.arange(256) * 1.8, 0, 255).astype(np.uint8))
        return cv2.LUT(cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR), _posterize_lut(3))

    def fx_duotone(self, img):
        lut = self._get("duo", lambda: np.stack([np.linspace(a, b, 256) for a, b in ((92, 130), (24, 255), (54, 200))], 1)
                        .clip(0, 255).astype(np.uint8)[None])
        # deep indigo → hot pink/peach (BGR)
        g = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        lut2 = self._get("duo2", lambda: np.stack([
            np.interp(np.arange(256), [0, 128, 255], [90, 140, 190]),
            np.interp(np.arange(256), [0, 128, 255], [20, 60, 230]),
            np.interp(np.arange(256), [0, 128, 255], [50, 230, 255])], 1).astype(np.uint8)[None])
        return cv2.LUT(g, lut2)

    def fx_thermal(self, img):
        g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (0, 0), 2)
        return cv2.applyColorMap(cv2.equalizeHist(g), cv2.COLORMAP_INFERNO)

    def fx_night_vision(self, img):
        h, w = img.shape[:2]
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        g = cv2.createCLAHE(3.0, (8, 8)).apply(g)
        n = self._get(("nvn", w, h), lambda: np.random.default_rng(6).integers(0, 40, (h + 32, w + 32), dtype=np.uint8))
        ox, oy = np.random.randint(0, 32, 2)
        g = cv2.add(g, n[oy:oy + h, ox:ox + w])
        out = cv2.merge([g // 5, g, g // 4])
        lines = self._get(("scan", w, h), lambda: np.tile(np.where(np.arange(h) % 3 == 0, 200, 255).astype(np.uint8)[:, None, None], (1, w, 3)))
        vig = self._get(("nvvig", w, h), lambda: cv2.merge([(np.clip(1.25 - np.hypot(*np.mgrid[-1:1:h * 1j, -1:1:w * 1j]) * 0.8, 0, 1) * 255).astype(np.uint8)] * 3))
        return cv2.multiply(cv2.multiply(out, lines, scale=1 / 255.0), vig, scale=1 / 255.0)

    def fx_vhs(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 2, h), interpolation=cv2.INTER_AREA)
        sm = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
        b, g, r = cv2.split(sm)
        s = max(2, w // 220)
        r = np.roll(r, s, axis=1)
        b = np.roll(b, -s, axis=1)
        out = cv2.merge([b, g, r])
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = (hsv[..., 1] * 0.8).astype(np.uint8)
        out = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        t = time.time() - self.t0
        y0 = int((t * 0.25 % 1.0) * h)
        band = slice(y0, min(h, y0 + h // 18))
        out[band] = np.roll(out[band], int(6 + 4 * math.sin(t * 7)), axis=1)
        noise = self._get(("vhsn", w, h), lambda: cv2.merge([np.random.default_rng(5).integers(0, 30, (h + 32, w + 32), dtype=np.uint8)] * 3))
        ox, oy = np.random.randint(0, 32, 2)
        out = cv2.add(out, noise[oy:oy + h, ox:ox + w])
        lines = self._get(("vhsscan", w, h), lambda: np.tile(np.where(np.arange(h) % 2 == 0, 225, 255).astype(np.uint8)[:, None, None], (1, w, 3)))
        return cv2.multiply(out, lines, scale=1 / 255.0)

    def fx_glitch(self, img):
        h, w = img.shape[:2]
        out = img.copy()
        rnd = np.random.default_rng(int(time.time() * 8))
        for _ in range(rnd.integers(3, 9)):
            y = int(rnd.integers(0, h - 10))
            hh = int(rnd.integers(4, max(6, h // 12)))
            out[y:y + hh] = np.roll(out[y:y + hh], int(rnd.integers(-w // 12, w // 12)), axis=1)
        b, g, r = cv2.split(out)
        s = int(rnd.integers(2, max(3, w // 100)))
        out = cv2.merge([np.roll(b, s, axis=1), g, np.roll(r, -s, axis=1)])
        if rnd.random() < 0.25:
            y = int(rnd.integers(0, h - 20))
            out[y:y + 6] = (255, 0, 255) if rnd.random() < .5 else (0, 255, 0)
        return out

    def fx_crt(self, img):
        h, w = img.shape[:2]
        b, g, r = cv2.split(img)
        s = max(1, w // 500)
        out = cv2.merge([np.roll(b, s, 1), g, np.roll(r, -s, 1)])
        bloom = cv2.GaussianBlur(out, (0, 0), 6)
        out = cv2.addWeighted(out, 0.85, bloom, 0.35, 0)
        mask = self._get(("crt", w, h), lambda: self._crt_mask(w, h))
        return cv2.multiply(out, mask, scale=1 / 255.0)

    def _crt_mask(self, w, h):
        yy, xx = np.mgrid[0:h, 0:w]
        scan = np.where(yy % 3 == 2, 150, 255).astype(np.float32)
        tri = np.zeros((h, w, 3), np.float32)
        for c in range(3):
            tri[..., 2 - c] = np.where(xx % 3 == c, 255, 205)
        rr = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
        vig = np.clip(1.25 - rr ** 2.4 * 0.55, 0, 1)
        return np.clip(tri * (scan / 255.0)[..., None] * vig[..., None], 0, 255).astype(np.uint8)

    def fx_neon(self, img):
        g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (0, 0), 1.4)
        gx = cv2.Sobel(g, cv2.CV_16S, 1, 0)
        gy = cv2.Sobel(g, cv2.CV_16S, 0, 1)
        mag = cv2.convertScaleAbs(cv2.addWeighted(cv2.convertScaleAbs(gx), 0.5, cv2.convertScaleAbs(gy), 0.5, 0), alpha=2.2)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = 255
        hsv[..., 2] = mag
        hue_shift = int((time.time() - self.t0) * 20) % 180
        hsv[..., 0] = ((hsv[..., 0].astype(np.int32) + hue_shift) % 180).astype(np.uint8)
        col = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        glow = cv2.GaussianBlur(col, (0, 0), 5)
        return cv2.add(col, cv2.add(glow, glow))

    def fx_emboss(self, img):
        k = np.array([[-2, -1, 0], [-1, 1, 1], [0, 1, 2]], np.float32)
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        e = cv2.filter2D(g, -1, k, delta=0)
        e = cv2.normalize(e, None, 40, 230, cv2.NORM_MINMAX)
        return cv2.cvtColor(e, cv2.COLOR_GRAY2BGR)

    def fx_dreamy(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        bl = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 6), (w, h))
        screen = 255 - cv2.multiply(255 - img, 255 - bl, scale=1 / 255.0)
        return cv2.addWeighted(screen, 0.85, bl, 0.15, 6)

    def fx_tilt_shift(self, img):
        h, w = img.shape[:2]
        sm = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
        bl = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 3), (w, h))
        m = self._get(("tilt", w, h), lambda: np.clip(np.abs(np.linspace(-1, 1, h)) * 2.2 - 0.6, 0, 1).astype(np.float32)[:, None].repeat(w, 1))
        out = cv2.blendLinear(bl, img, m, 1 - m)
        hsv = cv2.cvtColor(out, cv2.COLOR_BGR2HSV)
        hsv[..., 1] = cv2.LUT(hsv[..., 1], np.clip(np.arange(256) * 1.35, 0, 255).astype(np.uint8))
        return cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)

    def fx_mirror(self, img):
        h, w = img.shape[:2]
        out = img.copy()
        out[:, w // 2:] = cv2.flip(img[:, :w - w // 2], 1)
        return out

    def fx_kaleido(self, img):
        h, w = img.shape[:2]
        q = img[: h // 2, : w // 2]
        top = np.hstack([q, cv2.flip(q, 1)])
        full = np.vstack([top, cv2.flip(top, 0)])
        return cv2.resize(full, (w, h)) if full.shape[:2] != (h, w) else full

    def fx_invert(self, img):
        return 255 - img


# ================================================================ face tracking

class FaceTracker:
    """YuNet on a small copy of the frame, on its own thread. Faces are given in
    normalised coordinates of the frame that was fed in."""

    def __init__(self):
        self.lock = threading.Lock()
        self.event = threading.Event()
        self.frame = None
        self.faces = []                 # [{"box":(x,y,w,h), "pts":[(x,y)*5], "score"}] normalised
        self.stamp = 0.0
        self.rate = 15.0
        self.closed = False
        self.ready = False              # True once a frame has been checked for faces
        self.ok = os.path.exists(os.path.join(MODELS, "face_detection_yunet_2023mar.onnx"))
        self.error = None if self.ok else "Face model missing"
        self.det = None
        self.det_size = None
        self.ms = 0.0
        if self.ok:
            threading.Thread(target=self._run, daemon=True, name="faces").start()

    def feed(self, img):
        with self.lock:
            self.frame = img
        self.event.set()

    def _run(self):
        last = 0.0
        while not self.closed:
            self.event.wait(1.0)
            self.event.clear()
            with self.lock:
                img, self.frame = self.frame, None
            if img is None:
                continue
            wait = 1.0 / max(1.0, self.rate) - (time.time() - last)
            if wait > 0:
                time.sleep(wait)
            last = time.time()
            try:
                h, w = img.shape[:2]
                sw = 640
                sh = max(32, int(round(sw * h / w)))
                small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
                if self.det is None or self.det_size != (sw, sh):
                    self.det = cv2.FaceDetectorYN.create(os.path.join(MODELS, "face_detection_yunet_2023mar.onnx"), "",
                                                         (sw, sh), 0.6, 0.3, 20)
                    self.det_size = (sw, sh)
                t = time.perf_counter()
                _, res = self.det.detect(small)
                self.ms = (time.perf_counter() - t) * 1000
                faces = []
                if res is not None:
                    for r in res:
                        box = (r[0] / sw, r[1] / sh, r[2] / sw, r[3] / sh)
                        pts = [(r[4 + 2 * i] / sw, r[5 + 2 * i] / sh) for i in range(5)]
                        faces.append({"box": box, "pts": pts, "score": float(r[14])})
                faces.sort(key=lambda f: -f["box"][2] * f["box"][3])
                self._smooth(faces)
                self.ready = True
            except Exception as e:
                self.error = str(e)

    HOLD = 0.8      # seconds a face is kept after the detector misses it (stops flicker)

    def _smooth(self, faces):
        """Temporal smoothing matched by position, and a short hold for faces the detector
        misses on a pass (a hand, a turned head, motion blur), so masks and privacy blur
        don't flicker on and off."""
        now = time.time()
        prev = list(self.faces)
        used = set()
        out = []
        for f in faces:
            cx, cy = f["box"][0] + f["box"][2] / 2, f["box"][1] + f["box"][3] / 2
            best, bd = None, 1e9
            for i, p in enumerate(prev):
                if i in used:
                    continue
                d = math.hypot(p["box"][0] + p["box"][2] / 2 - cx, p["box"][1] + p["box"][3] / 2 - cy)
                if d < bd:
                    best, bd = i, d
            if best is not None and bd < max(f["box"][2], prev[best]["box"][2]) * 0.9:
                used.add(best)
                o = prev[best]
                a = 0.55
                f = {"box": tuple(a * n + (1 - a) * q for n, q in zip(f["box"], o["box"])),
                     "pts": [(a * n[0] + (1 - a) * q[0], a * n[1] + (1 - a) * q[1]) for n, q in zip(f["pts"], o["pts"])],
                     "score": f["score"]}
            f["seen"] = now
            out.append(f)
        for i, p in enumerate(prev):           # missed this pass: keep it briefly where it was
            if i not in used and now - p.get("seen", now) < self.HOLD:
                out.append(p)
        out.sort(key=lambda f: -f["box"][2] * f["box"][3])
        with self.lock:
            self.faces = out
            self.stamp = now

    def get(self, max_age=1.0):
        with self.lock:
            return list(self.faces) if time.time() - self.stamp < max_age else []

    def close(self):
        self.closed = True
        self.event.set()


class AutoFrame:
    """Smooth digital pan/zoom that keeps faces framed (like a tracking camera)."""

    TIGHT = {"close": 2.6, "head": 3.6, "upper": 5.2, "wide": 7.5}

    def __init__(self):
        self.rect = None                # current crop (x, y, w, h) normalised
        self.target = None
        self.last_seen = 0.0

    def update(self, faces, aspect, opt):
        """Returns the crop as (x, y, s, s) in fractions of the canvas. The canvas already has the
        output's shape, so a crop with equal fractional width and height keeps that shape exactly:
        the picture is only ever scaled, never stretched."""
        now = time.time()
        tight = self.TIGHT.get(opt.get("track_zoom", "head"), 3.6)
        if faces:
            self.last_seen = now
            use = faces if opt.get("track_group", True) else faces[:1]
            x0 = min(f["box"][0] for f in use)
            y0 = min(f["box"][1] for f in use)
            x1 = max(f["box"][0] + f["box"][2] for f in use)
            y1 = max(f["box"][1] + f["box"][3] for f in use)
            fh = max(f["box"][3] for f in use)
            size = max(fh * tight,                                   # zoom level
                       (y1 - y0) + fh * (tight - 1.0),               # everyone fits vertically
                       (x1 - x0) + fh * 1.2 / aspect)                # ...and horizontally
            size = min(1.0, size)
            cx = (x0 + x1) / 2
            cy = (y0 + y1) / 2 + size * 0.12        # headroom: face sits in the upper third
            t = self._clamp(cx - size / 2, cy - size / 2, size)
            if self.target is None:
                self.target = t
            else:
                # dead zone: ignore small movements so the frame doesn't swim
                ts = self.target[2]
                dx = abs((t[0] + t[2] / 2) - (self.target[0] + ts / 2)) / ts
                dy = abs((t[1] + t[2] / 2) - (self.target[1] + ts / 2)) / ts
                dz = abs(t[2] - ts) / ts
                if dx > 0.08 or dy > 0.08 or dz > 0.12:
                    self.target = t
        elif now - self.last_seen > 3.0:
            self.target = (0.0, 0.0, 1.0, 1.0)       # nobody there: ease back out
        if self.target is None:
            return (0.0, 0.0, 1.0, 1.0)
        if self.rect is None:
            self.rect = self.target
        # critically damped easing, frame-rate independent
        dt = min(0.2, max(0.001, now - getattr(self, "_t", now - 1 / 30)))
        self._t = now
        speed = opt.get("track_speed", 50) / 100.0
        k = 1.0 - math.exp(-dt * (1.2 + speed * 5.0))
        x, y, sz = (r + (t - r) * k for r, t in zip(self.rect[:3], self.target[:3]))
        self.rect = self._clamp(x, y, sz)
        return self.rect

    @staticmethod
    def _clamp(x, y, s):
        s = min(max(s, 0.05), 1.0)
        x = min(max(0.0, x), 1.0 - s)
        y = min(max(0.0, y), 1.0 - s)
        return (x, y, s, s)


# ================================================================ person matting (virtual green screen)

class Matting:
    """MODNet person matting on its own thread (DirectML GPU when available, CPU otherwise)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.event = threading.Event()
        self.frame = None
        self.matte = None
        self.stamp = 0.0
        self.closed = False
        self.ms = 0.0
        self.device = "starting"
        self.error = None
        self.sess = None
        threading.Thread(target=self._run, daemon=True, name="matting").start()

    def _load(self):
        import onnxruntime as ort
        path = os.path.join(MODELS, "modnet.onnx")
        so = ort.SessionOptions()
        so.log_severity_level = 3
        so.intra_op_num_threads = 2
        provs = ort.get_available_providers()
        if "DmlExecutionProvider" in provs:
            try:
                so.enable_mem_pattern = False
                so.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                self.sess = ort.InferenceSession(path, so, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
                self.device = "GPU"
            except Exception:
                self.sess = None
        if self.sess is None:
            so = ort.SessionOptions()
            so.log_severity_level = 3
            so.intra_op_num_threads = 3
            self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
            self.device = "CPU"
        self.inp = self.sess.get_inputs()[0].name

    def feed(self, img):
        with self.lock:
            self.frame = img
        self.event.set()

    def _run(self):
        try:
            self._load()
        except Exception as e:
            self.error = f"Background removal unavailable: {e}"
            self.device = "unavailable"
            return
        prev = None
        while not self.closed:
            self.event.wait(1.0)
            self.event.clear()
            with self.lock:
                img, self.frame = self.frame, None
            if img is None:
                continue
            try:
                h, w = img.shape[:2]
                ih = 256 if self.device == "GPU" else 192
                iw = max(32, int(round(ih * w / h / 32)) * 32)
                x = cv2.resize(img, (iw, ih), interpolation=cv2.INTER_AREA)
                x = cv2.cvtColor(x, cv2.COLOR_BGR2RGB).astype(np.float32) / 127.5 - 1.0
                x = np.ascontiguousarray(x.transpose(2, 0, 1)[None])
                t = time.perf_counter()
                m = self.sess.run(None, {self.inp: x})[0][0, 0]
                self.ms = (time.perf_counter() - t) * 1000
                if prev is not None and prev.shape == m.shape:
                    m = cv2.addWeighted(m, 0.65, prev, 0.35, 0)      # temporal smoothing
                prev = m
                with self.lock:
                    self.matte = m
                    self.stamp = time.time()
            except Exception as e:
                self.error = str(e)
                time.sleep(0.5)

    def get(self):
        with self.lock:
            return self.matte if time.time() - self.stamp < 2.0 else None

    def close(self):
        self.closed = True
        self.event.set()


def _hex(c, default=(0, 177, 64)):
    try:
        c = c.lstrip("#")
        return (int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16))     # → BGR
    except Exception:
        return default[::-1]


def chroma_matte(img, key_hex, similarity, smoothness):
    """Alpha for a physical green/blue screen. 1 = keep (person), 0 = screen."""
    h, w = img.shape[:2]
    sm = cv2.resize(img, (w // 2, h // 2), interpolation=cv2.INTER_AREA)
    ycc = cv2.cvtColor(sm, cv2.COLOR_BGR2YCrCb).astype(np.float32)
    key = cv2.cvtColor(np.uint8([[list(_hex(key_hex))]]), cv2.COLOR_BGR2YCrCb)[0, 0].astype(np.float32)
    d = np.sqrt((ycc[..., 1] - key[1]) ** 2 + (ycc[..., 2] - key[2]) ** 2)
    sim = 8 + similarity * 0.9
    soft = 2 + smoothness * 0.8
    a = np.clip((d - sim) / soft, 0, 1)
    return cv2.resize(a, (w, h), interpolation=cv2.INTER_LINEAR)


def despill(img, alpha, key_hex, amount):
    """Remove green/blue light reflected onto the person from the screen."""
    if amount <= 0:
        return img
    b, g, r = cv2.split(img)
    kb, kg, kr = _hex(key_hex)
    if kg >= kb:
        lim = cv2.max(r, b)
        g2 = cv2.min(g, cv2.addWeighted(lim, 1.0, g, 0, 0))
        g = cv2.addWeighted(g, 1 - amount, g2, amount, 0)
    else:
        lim = cv2.max(r, g)
        b2 = cv2.min(b, lim)
        b = cv2.addWeighted(b, 1 - amount, b2, amount, 0)
    return cv2.merge([b, g, r])


class Background:
    """Replace / blur / recolour what's behind you."""

    MODES = ["off", "blur", "image", "video", "color", "green", "blue", "colorpop", "dim", "pixel"]

    def __init__(self):
        self.cache = {}
        self.video = None
        self.video_path = None
        self.prev_alpha = None

    def _image(self, path, w, h):
        key = ("img", path, w, h)
        img = self.cache.get(key)
        if img is None:
            src = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR) if path and os.path.exists(path) else None
            if src is None:
                src = np.full((h, w, 3), (40, 34, 30), np.uint8)
            sh, sw = src.shape[:2]
            s = max(w / sw, h / sh)                                     # cover
            src = cv2.resize(src, (max(w, int(sw * s + 0.5)), max(h, int(sh * s + 0.5))), interpolation=cv2.INTER_AREA)
            y0, x0 = (src.shape[0] - h) // 2, (src.shape[1] - w) // 2
            img = np.ascontiguousarray(src[y0:y0 + h, x0:x0 + w])
            if len(self.cache) > 8:
                self.cache.clear()
            self.cache[key] = img
        return img

    def _video_frame(self, path, w, h):
        if self.video_path != path:
            if self.video is not None:
                self.video.release()
            self.video = cv2.VideoCapture(path) if path and os.path.exists(path) else None
            self.video_path = path
            self.vfps = (self.video.get(cv2.CAP_PROP_FPS) or 30) if self.video is not None else 30
            self.vt = time.time()
            self.vlast = None
        if self.video is None:
            return self._image(None, w, h)
        due = (time.time() - self.vt) * self.vfps
        n = 0
        while due >= 1 and n < 4 or self.vlast is None:
            ok, f = self.video.read()
            if not ok:
                self.video.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, f = self.video.read()
                if not ok:
                    break
            self.vlast = f
            self.vt += 1.0 / self.vfps
            due -= 1
            n += 1
        if due > 4:
            self.vt = time.time()
        f = self.vlast
        if f is None:
            return self._image(None, w, h)
        sh, sw = f.shape[:2]
        s = max(w / sw, h / sh)
        f = cv2.resize(f, (max(w, int(sw * s + 0.5)), max(h, int(sh * s + 0.5))))
        y0, x0 = (f.shape[0] - h) // 2, (f.shape[1] - w) // 2
        return f[y0:y0 + h, x0:x0 + w]

    def resolve_image(self, opt):
        src = opt.get("image") or "studio"
        if os.path.isabs(src):
            return src
        return os.path.join(ASSETS, "backgrounds", src + ".jpg")

    def compose(self, img, alpha, opt):
        """img: frame; alpha: float32 0..1 person matte at frame size."""
        mode = opt.get("mode", "off")
        h, w = img.shape[:2]
        feather = opt.get("feather", 40) / 100.0
        edge = int(opt.get("edge", 0))
        if edge:
            k = np.ones((abs(edge) * 2 + 1, abs(edge) * 2 + 1), np.uint8)
            alpha = cv2.erode(alpha, k) if edge < 0 else cv2.dilate(alpha, k)
        if feather > 0:
            alpha = cv2.GaussianBlur(alpha, (0, 0), 0.5 + feather * max(w, h) / 400.0)
        if mode == "blur":
            amt = opt.get("blur", 60) / 100.0
            sm = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
            bg = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 1 + amt * 9), (w, h), interpolation=cv2.INTER_LINEAR)
        elif mode == "image":
            bg = self._image(self.resolve_image(opt), w, h)
        elif mode == "video":
            bg = self._video_frame(opt.get("video"), w, h)
        elif mode == "color":
            bg = np.empty_like(img)
            bg[:] = _hex(opt.get("color", "#1f2a30"))
        elif mode in ("green", "blue"):
            bg = np.empty_like(img)
            bg[:] = (64, 177, 0) if mode == "green" else (187, 71, 0)
        elif mode == "colorpop":
            bg = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        elif mode == "dim":
            bg = cv2.convertScaleAbs(img, alpha=0.35 - opt.get("blur", 60) / 400.0)
        elif mode == "pixel":
            b = max(8, w // 48)
            bg = cv2.resize(cv2.resize(img, (w // b, h // b), interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_NEAREST)
        else:
            return img
        if opt.get("source") == "chroma":
            img = despill(img, alpha, opt.get("key_color", "#00b140"), opt.get("spill", 50) / 100.0)
        a = np.ascontiguousarray(alpha, np.float32)
        return cv2.blendLinear(img, bg, a, 1.0 - a)


# ================================================================ face masks & face effects

def load_mask_library():
    try:
        with open(os.path.join(ASSETS, "masks", "masks.json"), encoding="utf-8") as f:
            lib = json.load(f)
    except (OSError, ValueError):
        lib = []
    for m in lib:
        for p in m["parts"]:
            p["path"] = os.path.join(ASSETS, "masks", p["file"])
    return lib


class FaceFX:
    """Masks drawn onto tracked faces, plus beauty, face light, spotlight and anonymise."""

    def __init__(self):
        self.images = {}

    def _rgba(self, path):
        img = self.images.get(path)
        if img is None:
            img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED) if os.path.exists(path) else None
            if img is not None and img.ndim == 3 and img.shape[2] == 3:
                img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
            self.images[path] = img
        return img

    @staticmethod
    def geometry(face, w, h):
        p = [(x * w, y * h) for x, y in face["pts"]]
        re, le, nose, rm, lm = [np.array(q, np.float32) for q in p]
        eyes = (re + le) / 2
        # eye distance shrinks when the head turns; the face box doesn't, so use whichever is larger
        ed = max(float(np.linalg.norm(le - re)), face["box"][2] * w * 0.40)
        ang = math.atan2(float(le[1] - re[1]), float(le[0] - re[0]))
        right = np.array([math.cos(ang), math.sin(ang)], np.float32)
        down = np.array([-math.sin(ang), math.cos(ang)], np.float32)
        mouth = (rm + lm) / 2
        anchors = {"eyes": eyes, "nose": nose, "mouth": mouth, "top": eyes - down * ed * 1.0, "chin": mouth + down * ed * 0.9,
                   "face": (eyes + mouth) / 2}
        return anchors, ed, ang, right, down

    def draw_mask(self, img, faces, mask, every_face=True):
        h, w = img.shape[:2]
        for face in (faces if every_face else faces[:1]):
            anchors, ed, ang, right, down = self.geometry(face, w, h)
            for part in mask["parts"]:
                src = self._rgba(part["path"])
                if src is None:
                    continue
                a = anchors.get(part.get("anchor", "eyes"), anchors["eyes"])
                c = a + right * float(part.get("dx", 0)) * ed + down * float(part.get("dy", 0)) * ed
                sw, sh = src.shape[1], src.shape[0]
                s = float(part.get("width", 2.0)) * ed / sw
                rot = ang + math.radians(float(part.get("rotate", 0)))
                self._paste(img, src, c, s, rot)
        return img

    @staticmethod
    def _paste(img, src, center, scale, rot):
        h, w = img.shape[:2]
        sh, sw = src.shape[:2]
        ca, sa = math.cos(rot) * scale, math.sin(rot) * scale
        M = np.array([[ca, -sa, 0], [sa, ca, 0]], np.float32)
        M[:, 2] = center - M[:, :2] @ np.array([sw / 2, sh / 2], np.float32)
        corners = np.array([[0, 0], [sw, 0], [0, sh], [sw, sh]], np.float32) @ M[:, :2].T + M[:, 2]
        x0, y0 = np.floor(corners.min(0)).astype(int)
        x1, y1 = np.ceil(corners.max(0)).astype(int)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return
        M2 = M.copy()
        M2[:, 2] -= (x0, y0)
        warped = cv2.warpAffine(src, M2, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        a = warped[..., 3:4].astype(np.float32) / 255.0
        roi = img[y0:y1, x0:x1]
        roi[:] = (roi.astype(np.float32) * (1 - a) + warped[..., :3].astype(np.float32) * a).astype(np.uint8)

    @staticmethod
    def _ellipse_mask(w, h, face, grow=1.0, soft=0.25):
        x, y, fw, fh = face["box"]
        cx, cy = (x + fw / 2) * w, (y + fh / 2) * h
        ax, ay = fw * w * 0.5 * grow, fh * h * 0.62 * grow
        x0, y0 = int(max(0, cx - ax * 1.4)), int(max(0, cy - ay * 1.4))
        x1, y1 = int(min(w, cx + ax * 1.4)), int(min(h, cy + ay * 1.4))
        if x1 - x0 < 4 or y1 - y0 < 4:
            return None
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        r = np.sqrt(((xx - cx) / ax) ** 2 + ((yy - cy) / ay) ** 2)
        m = np.clip((1 + soft - r) / soft, 0, 1).astype(np.float32)
        return (x0, y0, x1, y1), m

    def beauty(self, img, faces, smooth, light):
        h, w = img.shape[:2]
        for face in faces:
            em = self._ellipse_mask(w, h, face, 1.15)
            if em is None:
                continue
            (x0, y0, x1, y1), m = em
            roi = img[y0:y1, x0:x1]
            out = roi
            if smooth > 0:
                rw, rh = roi.shape[1], roi.shape[0]
                sm = cv2.resize(roi, (max(8, rw // 2), max(8, rh // 2)), interpolation=cv2.INTER_AREA)
                d = max(5, int(min(rw, rh) / 22) | 1)
                sm = cv2.bilateralFilter(sm, d, 25 + smooth * 35, d)
                sm = cv2.resize(sm, (rw, rh), interpolation=cv2.INTER_LINEAR)
                k = m * (smooth * 0.85)
                out = cv2.blendLinear(sm, out, k, 1 - k)
            if light > 0:
                lit = cv2.convertScaleAbs(out, alpha=1.0 + light * 0.35, beta=light * 14)
                k = m * light * 0.8
                out = cv2.blendLinear(lit, out, k, 1 - k)
            img[y0:y1, x0:x1] = out
        return img

    def spotlight(self, img, faces, amount):
        h, w = img.shape[:2]
        if not faces:
            return img
        key = ("spot", w, h)
        yy, xx = self.images.get(key) or (None, None)
        if yy is None:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            self.images[key] = (yy, xx)
        m = np.zeros((h, w), np.float32)
        for f in faces:
            x, y, fw, fh = f["box"]
            cx, cy = (x + fw / 2) * w, (y + fh * 0.75) * h
            r = np.sqrt(((xx - cx) / (fw * w * 1.7)) ** 2 + ((yy - cy) / (fh * h * 2.4)) ** 2)
            m = np.maximum(m, np.clip(1.6 - r, 0, 1))
        dim = cv2.convertScaleAbs(img, alpha=1 - amount * 0.75)
        return cv2.blendLinear(img, dim, m, 1 - m)

    def anonymize(self, img, faces, style):
        h, w = img.shape[:2]
        for face in faces:
            em = self._ellipse_mask(w, h, face, 1.35, 0.15)
            if em is None:
                continue
            (x0, y0, x1, y1), m = em
            roi = img[y0:y1, x0:x1]
            rw, rh = roi.shape[1], roi.shape[0]
            if style == "pixelate":
                b = max(6, rw // 9)
                fx = cv2.resize(cv2.resize(roi, (max(1, rw // b), max(1, rh // b)), interpolation=cv2.INTER_AREA), (rw, rh), interpolation=cv2.INTER_NEAREST)
            else:
                fx = cv2.GaussianBlur(cv2.resize(roi, (max(2, rw // 6), max(2, rh // 6))), (0, 0), 3)
                fx = cv2.resize(fx, (rw, rh))
            img[y0:y1, x0:x1] = cv2.blendLinear(fx, roi, m, 1 - m)
        return img


# ================================================================ overlays

def _font(name, size):
    from PIL import ImageFont
    for f in (name, "segoeuib.ttf", "arialbd.ttf"):
        try:
            return ImageFont.truetype(os.path.join(FONTS, f), size)
        except OSError:
            continue
    return ImageFont.load_default()


class Overlays:
    """Lower third, clock, logo/watermark and frame borders: drawn once into an RGBA layer
    (redrawn when settings change or the clock ticks) and alpha-blended each frame."""

    def __init__(self):
        self.key = None
        self.layer = None       # (x0, y0, rgb float, alpha float) patches
        self.logo_cache = {}

    def apply(self, img, opt):
        if not opt or not self._any(opt):
            return img
        h, w = img.shape[:2]
        clock = opt.get("clock", {})
        tick = time.strftime("%H:%M" if clock.get("h24", True) else "%I:%M %p") if clock.get("enabled") else ""
        key = (w, h, json.dumps(opt, sort_keys=True), tick)
        if key != self.key:
            self.layer = self._render(w, h, opt, tick)
            self.key = key
        for (x0, y0, rgb, a) in self.layer:
            ph, pw = a.shape[:2]
            roi = img[y0:y0 + ph, x0:x0 + pw]
            if roi.shape[:2] != a.shape[:2]:
                continue
            roi[:] = cv2.blendLinear(rgb, roi, a, 1.0 - a)
        return img

    @staticmethod
    def _any(opt):
        return (opt.get("lower_third", {}).get("enabled") or opt.get("clock", {}).get("enabled")
                or (opt.get("logo", {}).get("enabled") and opt.get("logo", {}).get("path"))
                or opt.get("border", {}).get("style", "none") != "none")

    def _render(self, w, h, opt, tick):
        from PIL import Image, ImageDraw, ImageFilter
        S = 2
        base = Image.new("RGBA", (w * S // 2 * 2 // 2 * 1, h), (0, 0, 0, 0)) if False else Image.new("RGBA", (w, h), (0, 0, 0, 0))
        u = h / 720.0                       # unit: scales with output height
        acc = opt.get("accent", "#2ee59d")
        acc_rgb = tuple(int(acc.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) if len(acc.lstrip("#")) == 6 else (46, 229, 157)
        # border
        b = opt.get("border", {})
        style = b.get("style", "none")
        if style != "none":
            lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(lay)
            if style == "rounded":
                r = int(28 * u)
                m = Image.new("L", (w, h), 255)
                ImageDraw.Draw(m).rounded_rectangle([int(10 * u), int(10 * u), w - int(10 * u), h - int(10 * u)], r, fill=0)
                lay.paste(Image.new("RGBA", (w, h), (8, 9, 11, 255)), (0, 0), m)
            elif style == "neon":
                ring = Image.new("L", (w, h), 0)
                ImageDraw.Draw(ring).rounded_rectangle([int(14 * u), int(14 * u), w - int(14 * u), h - int(14 * u)], int(24 * u), outline=255, width=max(2, int(4 * u)))
                glow = Image.new("RGBA", (w, h), acc_rgb + (255,))
                glow.putalpha(ring.filter(ImageFilter.GaussianBlur(10 * u)))
                lay = Image.alpha_composite(lay, glow)
                core = Image.new("RGBA", (w, h), (255, 255, 255, 255))
                core.putalpha(ring)
                lay = Image.alpha_composite(lay, core)
            elif style == "film":
                bar = int((h - w / 2.39) / 2)
                d.rectangle([0, 0, w, bar], fill=(0, 0, 0, 255))
                d.rectangle([0, h - bar, w, h], fill=(0, 0, 0, 255))
            elif style == "vignette":
                yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
                r = np.hypot((xx - w / 2) / (w / 2), (yy - h / 2) / (h / 2))
                a = (np.clip((r - 0.65) / 0.75, 0, 1) ** 1.4 * 235).astype(np.uint8)
                lay = Image.new("RGBA", (w, h), (0, 0, 0, 255))
                lay.putalpha(Image.fromarray(a, "L"))
            elif style == "polaroid":
                pad, bot = int(22 * u), int(90 * u)
                m = Image.new("L", (w, h), 255)
                ImageDraw.Draw(m).rectangle([pad, pad, w - pad, h - bot], fill=0)
                lay.paste(Image.new("RGBA", (w, h), (246, 244, 238, 255)), (0, 0), m)
                cap = b.get("caption", "")
                if cap:
                    f = _font("segoepr.ttf", int(36 * u))
                    tw = d.textlength(cap, font=f)
                    d.text(((w - tw) / 2, h - bot + 16 * u), cap, font=f, fill=(40, 40, 46, 255))
            base = Image.alpha_composite(base, lay)
        # lower third
        lt = opt.get("lower_third", {})
        if lt.get("enabled") and (lt.get("name") or lt.get("title")):
            base = Image.alpha_composite(base, self._lower_third(w, h, u, lt, acc_rgb))
        # clock
        if tick:
            c = opt.get("clock", {})
            f = _font("bahnschrift.ttf", int(30 * u))
            d = ImageDraw.Draw(base)
            txt = tick + (("  " + time.strftime("%a %d %b")) if c.get("date") else "")
            tw = d.textlength(txt, font=f)
            pad = 14 * u
            pos = c.get("position", "top-right")
            x = w - tw - 40 * u if "right" in pos else 40 * u
            y = 30 * u if "top" in pos else h - 30 * u - 50 * u
            d.rounded_rectangle([x - pad, y - pad * 0.6, x + tw + pad, y + 36 * u + pad * 0.6], 12 * u, fill=(10, 12, 14, 165))
            d.text((x, y), txt, font=f, fill=(255, 255, 255, 240))
        # logo / watermark
        lg = opt.get("logo", {})
        if lg.get("enabled") and lg.get("path") and os.path.exists(lg["path"]):
            try:
                logo = Image.open(lg["path"]).convert("RGBA")
                m = int(28 * u)
                lw = w * lg.get("size", 14) / 100.0
                k = min(lw / logo.width, (h - 2 * m) / logo.height)       # tall logos stay inside the picture
                logo = logo.resize((max(1, int(logo.width * k)), max(1, int(logo.height * k))), Image.LANCZOS)
                op = lg.get("opacity", 85) / 100.0
                logo.putalpha(logo.getchannel("A").point(lambda v: int(v * op)))
                pos = lg.get("position", "top-left")
                x = w - logo.width - m if "right" in pos else m
                y = h - logo.height - m if "bottom" in pos else m
                base.alpha_composite(logo, (x, y))
            except Exception:
                pass
        return self._patches(base)

    def _lower_third(self, w, h, u, lt, acc):
        from PIL import Image, ImageDraw, ImageFilter
        lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        name, title = lt.get("name", ""), lt.get("title", "")
        style = lt.get("style", "modern")
        def fit(text, font, size):               # long names shrink until they fit the picture
            f = _font(font, int(size))
            n = d.textlength(text, font=f) if text else 0
            room = w - 170 * u
            if n > room:
                f = _font(font, max(6, int(size * room / n)))
                n = d.textlength(text, font=f)
            return f, n
        fn, nw = fit(name, "segoeuib.ttf", 40 * u)
        ft, tw = fit(title, "segoeui.ttf", 25 * u)
        bw = max(nw, tw) + 70 * u
        bh = (60 if name else 0) * u + (38 if title else 0) * u + 26 * u
        center = lt.get("position", "left") == "center"
        x = (w - bw) / 2 if center else 46 * u
        y = h - bh - 54 * u
        if style == "modern":
            sh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([x, y + 8 * u, x + bw, y + bh + 8 * u], 16 * u, fill=(0, 0, 0, 120))
            lay = Image.alpha_composite(lay, sh.filter(ImageFilter.GaussianBlur(12 * u)))
            d = ImageDraw.Draw(lay)
            d.rounded_rectangle([x, y, x + bw, y + bh], 16 * u, fill=(14, 16, 19, 215))
            d.rounded_rectangle([x, y, x + 8 * u, y + bh], 4 * u, fill=acc + (255,))
            tx = x + 30 * u
        elif style == "bold":
            d.rectangle([x, y, x + bw, y + bh * 0.62], fill=acc + (255,))
            d.rectangle([x, y + bh * 0.62, x + bw * 0.85, y + bh], fill=(255, 255, 255, 240))
            tx = x + 24 * u
        elif style == "neon":
            ring = Image.new("L", (w, h), 0)
            ImageDraw.Draw(ring).rounded_rectangle([x, y, x + bw, y + bh], 14 * u, outline=255, width=max(2, int(3 * u)))
            g = Image.new("RGBA", (w, h), acc + (255,))
            g.putalpha(ring.filter(ImageFilter.GaussianBlur(8 * u)))
            d.rounded_rectangle([x, y, x + bw, y + bh], 14 * u, fill=(8, 6, 16, 190))
            lay = Image.alpha_composite(lay, g)
            core = Image.new("RGBA", (w, h), (255, 255, 255, 255))
            core.putalpha(ring)
            lay = Image.alpha_composite(lay, core)
            d = ImageDraw.Draw(lay)
            tx = x + 30 * u
        else:   # minimal
            tx = x
            d.line([x, y + bh, x + bw * 0.6, y + bh], fill=acc + (255,), width=max(2, int(3 * u)))
        if center and style != "minimal":
            tx = x + (bw - max(nw, tw)) / 2
        ty = y + 14 * u
        dark = style == "bold"
        if name:
            if style == "minimal":
                d.text((tx + 2 * u, ty + 2 * u), name, font=fn, fill=(0, 0, 0, 150))
            d.text((tx, ty), name, font=fn, fill=(255, 255, 255, 255) if not dark else (10, 10, 12, 255))
            ty += 56 * u
        if title:
            col = (205, 214, 220, 255) if not dark else (20, 20, 24, 255)
            if style == "minimal":
                d.text((tx + 2 * u, ty + 2 * u), title, font=ft, fill=(0, 0, 0, 150))
            d.text((tx, ty), title, font=ft, fill=col)
        return lay

    @staticmethod
    def _patches(layer):
        """Split the RGBA layer into tight patches so per-frame blending only touches drawn pixels."""
        a = np.array(layer.getchannel("A"))
        if not a.any():
            return []
        rgba = np.array(layer)
        rgb = cv2.cvtColor(rgba[..., :3], cv2.COLOR_RGB2BGR)
        n, labels, stats, _ = cv2.connectedComponentsWithStats((a > 0).astype(np.uint8), connectivity=8)
        boxes = []
        for i in range(1, n):
            x, y, bw, bh, area = stats[i]
            boxes.append([x, y, x + bw, y + bh])
        # merge overlapping boxes so there are only a few patches
        boxes.sort()
        merged = []
        for b in boxes:
            for m in merged:
                if b[0] <= m[2] + 8 and b[2] >= m[0] - 8 and b[1] <= m[3] + 8 and b[3] >= m[1] - 8:
                    m[0], m[1], m[2], m[3] = min(m[0], b[0]), min(m[1], b[1]), max(m[2], b[2]), max(m[3], b[3])
                    break
            else:
                merged.append(list(b))
        out = []
        for x0, y0, x1, y1 in merged:
            out.append((x0, y0, np.ascontiguousarray(rgb[y0:y1, x0:x1]), np.ascontiguousarray(a[y0:y1, x0:x1].astype(np.float32) / 255.0)))
        return out


def pause_card(last, w, h, text):
    """'Be right back' card: blurred last frame with a message."""
    from PIL import Image, ImageDraw
    if last is None or last.shape[:2] != (h, w):
        bg = np.full((h, w, 3), (24, 20, 18), np.uint8)
    else:
        sm = cv2.resize(last, (w // 8, h // 8), interpolation=cv2.INTER_AREA)
        bg = cv2.resize(cv2.GaussianBlur(sm, (0, 0), 4), (w, h))
        bg = cv2.convertScaleAbs(bg, alpha=0.45)
    im = Image.fromarray(cv2.cvtColor(bg, cv2.COLOR_BGR2RGB)).convert("RGBA")
    d = ImageDraw.Draw(im)
    u = h / 720.0
    f = _font("segoeuib.ttf", int(54 * u))
    f2 = _font("segoeui.ttf", int(24 * u))
    t = text or "Be right back"
    tw = d.textlength(t, font=f)
    cx, cy = w / 2, h / 2
    d.ellipse([cx - 34 * u, cy - 110 * u, cx + 34 * u, cy - 42 * u], fill=(46, 229, 157, 255))
    d.rectangle([cx - 11 * u, cy - 90 * u, cx - 3 * u, cy - 62 * u], fill=(6, 18, 13, 255))
    d.rectangle([cx + 3 * u, cy - 90 * u, cx + 11 * u, cy - 62 * u], fill=(6, 18, 13, 255))
    d.text((cx - tw / 2, cy - 20 * u), t, font=f, fill=(255, 255, 255, 255))
    sub = "Camera paused"
    sw_ = d.textlength(sub, font=f2)
    d.text((cx - sw_ / 2, cy + 50 * u), sub, font=f2, fill=(190, 200, 205, 255))
    return cv2.cvtColor(np.array(im.convert("RGB")), cv2.COLOR_RGB2BGR)


# ================================================================ the creative chain

class Creative:
    """Runs on the framed frame: background → beauty → grade → stylise → face masks → overlays.
    Holds the threads (face tracker, matting) and starts them only when a feature needs them."""

    def __init__(self):
        self.faces = None
        self.matting = None
        self.autoframe = AutoFrame()
        self.bg = Background()
        self.facefx = FaceFX()
        self.style = Stylize()
        self.overlays = Overlays()
        self.masks = {m["id"]: m for m in load_mask_library()}
        self.grades = {}
        self.last_out = None
        self.pause = None

    # -- which helpers are needed
    @staticmethod
    def needs_faces(p):
        f = p.get("face", {})
        return bool(f.get("track") or f.get("mask") or f.get("beauty", 0) or f.get("light", 0)
                    or f.get("spotlight", 0) or f.get("anonymize", "off") != "off")

    @staticmethod
    def needs_matte(p):
        b = p.get("background", {})
        return b.get("mode", "off") != "off" and b.get("source", "ai") == "ai"

    def ensure(self, p):
        if self.needs_faces(p) and self.faces is None:
            self.faces = FaceTracker()
        if self.needs_matte(p) and self.matting is None:
            self.matting = Matting()

    def set_masks(self, custom):
        lib = {m["id"]: m for m in load_mask_library()}
        for m in custom or []:
            lib[m["id"]] = m
        self.masks = lib

    def grade(self, tone, w, h):
        key = (json.dumps(tone, sort_keys=True), w, h)
        g = self.grades.get(key)
        if g is None:
            if len(self.grades) > 6:
                self.grades.clear()
            g = self.grades[key] = Grade(tone, w, h)
        return g

    def crop(self, canvas, p, out_w, out_h):
        """Auto-framing: crop the canvas around the tracked faces and scale to the output size."""
        f = p.get("face", {})
        if not f.get("track") or self.faces is None:
            return cv2.resize(canvas, (out_w, out_h), interpolation=cv2.INTER_AREA) if canvas.shape[1] != out_w else canvas, None
        self.faces.rate = 30 if (f.get("mask") or f.get("anonymize", "off") != "off") else 12
        self.faces.feed(canvas)
        faces = self.faces.get(1.5)
        x, y, w, h = self.autoframe.update(faces, out_w / out_h, f)
        H, W = canvas.shape[:2]
        # one uniform scale for both axes, sub-pixel position: smooth glides, no stretching
        sc = out_w / (w * W)
        M = np.array([[sc, 0, -x * W * sc], [0, sc, -y * H * sc]], np.float32)
        interp = cv2.INTER_AREA if sc < 0.7 else cv2.INTER_LINEAR
        if interp == cv2.INTER_AREA:      # warpAffine has no area filter: pre-shrink, then place
            pre = cv2.resize(canvas, None, fx=sc * 1.25, fy=sc * 1.25, interpolation=cv2.INTER_AREA)
            M[:, :2] /= sc * 1.25
            canvas = pre
        out = cv2.warpAffine(canvas, M, (out_w, out_h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return out, (x, y, w, h)

    @staticmethod
    def _map_faces(faces, rect):
        if not rect:
            return faces
        x, y, w, h = rect
        out = []
        for f in faces:
            bx, by, bw, bh = f["box"]
            out.append({"box": ((bx - x) / w, (by - y) / h, bw / w, bh / h),
                        "pts": [((px - x) / w, (py - y) / h) for px, py in f["pts"]], "score": f["score"]})
        return out

    @staticmethod
    def _hide(img):
        """The whole picture blurred beyond recognition."""
        h, w = img.shape[:2]
        sm = cv2.resize(img, (max(2, w // 32), max(2, h // 32)), interpolation=cv2.INTER_AREA)
        return cv2.resize(cv2.GaussianBlur(sm, (0, 0), 1.5), (w, h), interpolation=cv2.INTER_LINEAR)

    def run(self, img, p, rect=None, paused=False, pause_text="", fresh=True):
        """img: framed frame at output size. p: profile. rect: the auto-frame crop in use."""
        h, w = img.shape[:2]
        if paused:
            if self.pause is None or self.pause[0] != (w, h, pause_text):
                self.pause = ((w, h, pause_text), pause_card(self.last_out, w, h, pause_text))
            return self.pause[1]
        self.pause = None
        f = p.get("face", {})
        b = p.get("background", {})
        faces = []
        if self.needs_faces(p) and self.faces is not None:
            if not f.get("track"):
                self.faces.rate = 30 if (f.get("mask") or f.get("anonymize", "off") != "off") else 12
                if fresh:
                    self.faces.feed(img)
                faces = self.faces.get(1.0)
            else:
                faces = self._map_faces(self.faces.get(1.0), rect)
        # 1. background
        mode = b.get("mode", "off")
        if mode != "off":
            alpha = None
            if b.get("source", "ai") == "chroma":
                alpha = chroma_matte(img, b.get("key_color", "#00b140"), b.get("similarity", 40), b.get("smoothness", 25))
            elif self.matting is not None:
                if fresh:
                    self.matting.feed(img)
                m = self.matting.get()
                if m is not None:
                    alpha = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
            if alpha is not None:
                img = self.bg.compose(img, alpha, b)
            elif mode not in ("dim", "colorpop"):
                img = self._hide(img)            # no cut-out yet: never show the real room meanwhile
        # 2. beauty & face light
        if faces and (f.get("beauty", 0) or f.get("light", 0)):
            img = self.facefx.beauty(img if img.flags.writeable else img.copy(), faces, f.get("beauty", 0) / 100.0, f.get("light", 0) / 100.0)
        # 3. colour grade
        img = self.grade(p.get("tone", {}), w, h).apply(img)
        # 4. stylise
        e = p.get("effect", {})
        if e.get("name", "none") != "none":
            img = self.style.apply(img, e["name"], e.get("amount", 100) / 100.0)
        # 5. spotlight, anonymise, masks
        if f.get("anonymize", "off") != "off" and self.faces is not None and not self.faces.ready:
            img = self._hide(img)                # faces haven't been looked for yet
        if faces:
            if f.get("spotlight", 0):
                img = self.facefx.spotlight(img, faces, f["spotlight"] / 100.0)
            if f.get("anonymize", "off") != "off":
                img = self.facefx.anonymize(np.ascontiguousarray(img), faces, f["anonymize"])
            mk = self.masks.get(f.get("mask") or "")
            if mk:
                img = np.ascontiguousarray(img)
                self.facefx.draw_mask(img, faces, mk, f.get("mask_all", True))
        # 6. overlays
        ov = p.get("overlay", {})
        if ov:
            img = self.overlays.apply(np.ascontiguousarray(img), ov)
        self.last_out = img
        return img

    def stats(self):
        return {"face_ms": round(self.faces.ms, 1) if self.faces else None,
                "faces": len(self.faces.get(1.0)) if self.faces else 0,
                "matte_ms": round(self.matting.ms, 1) if self.matting else None,
                "matte_device": self.matting.device if self.matting else None,
                "matte_error": self.matting.error if self.matting else None,
                "face_error": self.faces.error if self.faces else None}

    def close(self):
        for t in (self.faces, self.matting):
            if t is not None:
                t.close()
