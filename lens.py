"""Fisheye / barrel correction, digital framing and the software look.

Everything geometric (lens correction, crop-to-fill, digital zoom, pan, tilt, straighten,
mirror, flip and the output scale) is folded into ONE remap table, so a corrected 1080p
frame costs a single cv2.remap (~3 ms) no matter how many of those are switched on.
"""
import math

import cv2
import numpy as np


# ---------------------------------------------------------------- lens model

class LensModel:
    """Maps undistorted normalized coords -> distorted normalized coords (r_u -> r_d)."""

    def __init__(self, lens, src_w, src_h):
        self.w, self.h = src_w, src_h
        cal = lens.get("calibrated")
        s = max(0.0, lens.get("strength", 0)) / 100.0 if lens.get("enabled", True) else 0.0
        if cal and lens.get("enabled", True):
            sx, sy = src_w / cal["w"], src_h / cal["h"]
            K = np.array(cal["K"], dtype=np.float64).reshape(3, 3)
            self.fx, self.fy = K[0, 0] * sx, K[1, 1] * sy
            self.cx, self.cy = K[0, 2] * sx, K[1, 2] * sy
            d = list(cal["D"]) + [0.0] * 5
            # strength scales the calibrated profile: 100 % = exactly as measured
            scale = s                                # 100 % = exactly as measured
            self.k = [d[0] * scale, d[1] * scale, d[4] * scale]
            self.p = [d[2] * scale, d[3] * scale]
            self.mode = "calibrated"
        else:
            # Fisheye model: the AC310 lens is close to equidistant (r = f*theta). The correction
            # blends from the raw image (k=0) to a fully rectilinear picture (k=1):
            #     r_distorted = atan(k * r_undistorted) / k
            # centre scale is untouched (slope 1), it is monotonic everywhere and it inverts in
            # closed form, so it never folds over at the corners like a polynomial can.
            diag = math.hypot(src_w, src_h)
            fov = math.radians(max(70.0, min(170.0, lens.get("fov", 120))))
            f = (diag / 2.0) / (fov / 2.0)
            self.fx = self.fy = f
            self.cx = src_w / 2.0 + lens.get("center_x", 0) / 1000.0 * src_w
            self.cy = src_h / 2.0 + lens.get("center_y", 0) / 1000.0 * src_h
            self.kk = s
            self.mode = "fisheye"

    def distort(self, x, y):
        if self.mode == "calibrated":
            r2 = x * x + y * y
            k1, k2, k3 = self.k
            p1, p2 = self.p
            radial = 1 + r2 * (k1 + r2 * (k2 + r2 * k3))
            xd = x * radial + 2 * p1 * x * y + p2 * (r2 + 2 * x * x)
            yd = y * radial + p1 * (r2 + 2 * y * y) + 2 * p2 * x * y
            return xd, yd
        k = self.kk
        if k <= 1e-4:
            return x, y
        r = np.sqrt(x * x + y * y) + 1e-12
        g = np.arctan(k * r) / (k * r)
        return x * g, y * g

    def undistort_points(self, px, py, iters=30):
        """Pixel coords of the source -> undistorted normalized coords (fixed-point iteration)."""
        xd = (px - self.cx) / self.fx
        yd = (py - self.cy) / self.fy
        if self.mode == "fisheye":
            k = self.kk
            if k <= 1e-4:
                return xd, yd
            r = np.sqrt(xd * xd + yd * yd) + 1e-12
            g = np.tan(np.minimum(k * r, 1.45)) / (k * r)
            return xd * g, yd * g
        x, y = xd.copy(), yd.copy()
        for _ in range(iters):
            ex, ey = self.distort(x, y)
            x = x + (xd - ex) * 0.9
            y = y + (yd - ey) * 0.9
        return x, y


def _border(w, h, n=120):
    t = np.linspace(0, 1, n, endpoint=False)
    xs = np.concatenate([t * w, np.full(n, w - 1.0), (1 - t) * w, np.zeros(n)])
    ys = np.concatenate([np.zeros(n), t * h, np.full(n, h - 1.0), (1 - t) * h])
    return xs, ys


def build_maps(lens, framing, src_w, src_h, out_w, out_h):
    """Remap tables (fixed-point, fast) for the whole geometric chain."""
    model = LensModel(lens, src_w, src_h)
    ar = out_w / out_h

    # the source frame's outline, in undistorted space
    bx, by = _border(src_w, src_h)
    ux, uy = model.undistort_points(bx, by)
    box = np.maximum(np.abs(ux) / ar, np.abs(uy))
    t_all = float(box.max())         # half-height showing every captured pixel
    t_fill = float(box.min())        # half-height of the largest rectangle with no empty corners
    fill = lens.get("fill", 100) / 100.0
    t0 = t_all * (t_fill / t_all) ** fill
    ang = math.radians(framing.get("rotate", 0.0))
    if ang:                          # a tilted frame needs a little extra zoom to stay inside the picture
        c, s = abs(math.cos(ang)), abs(math.sin(ang))
        t0 *= min(ar / (ar * c + s), 1 / (ar * s + c)) ** fill

    zoom = max(1.0, framing.get("zoom", 100) / 100.0)
    t = t0 / zoom
    room = t0 - t
    ox = framing.get("pan", 0) / 100.0 * room * ar
    oy = framing.get("tilt", 0) / 100.0 * room

    xs = (np.arange(out_w, dtype=np.float32) + 0.5) / out_w * 2 - 1
    ys = (np.arange(out_h, dtype=np.float32) + 0.5) / out_h * 2 - 1
    if framing.get("mirror"):
        xs = -xs
    if framing.get("flip"):
        ys = -ys
    X, Y = np.meshgrid(xs * (t * ar), ys * t)
    if ang:
        c, s = math.cos(ang), math.sin(ang)
        X, Y = X * c - Y * s, X * s + Y * c
    X = X + ox
    Y = Y + oy
    xd, yd = model.distort(X, Y)
    mx = (xd * model.fx + model.cx).astype(np.float32)
    my = (yd * model.fy + model.cy).astype(np.float32)
    m1, m2 = cv2.convertMaps(mx, my, cv2.CV_16SC2)
    return m1, m2


def guide_overlay_points(lens, src_w, src_h):
    """For the 'before' view: where straight lines would bend (not used by the pipeline)."""
    return LensModel(lens, src_w, src_h)


# ---------------------------------------------------------------- software look

class Tone:
    def __init__(self, tone, w, h):
        self.identity = not any(tone.get(k, 0) for k in ("exposure", "gamma", "warmth", "tint", "vibrance", "vignette"))
        x = np.arange(256, dtype=np.float32) / 255.0
        ev = 2.0 ** (tone.get("exposure", 0) / 100.0 * 1.5)
        g = 1.0 / (1.0 + tone.get("gamma", 0) / 100.0 * 0.6) if tone.get("gamma", 0) >= 0 else 1.0 - tone["gamma"] / 100.0 * 0.6
        base = np.clip(x * ev, 0, 1) ** g
        warm = tone.get("warmth", 0) / 100.0
        tint = tone.get("tint", 0) / 100.0
        mul_b = 1.0 - 0.18 * warm + 0.06 * tint
        mul_g = 1.0 - 0.10 * tint
        mul_r = 1.0 + 0.14 * warm + 0.06 * tint
        self.lut = np.dstack([np.clip(base * m, 0, 1) for m in (mul_b, mul_g, mul_r)])
        self.lut = (self.lut * 255 + 0.5).astype(np.uint8).reshape(1, 256, 3)
        self.vib = tone.get("vibrance", 0) / 100.0
        v = tone.get("vignette", 0) / 100.0
        self.vig = None
        if v > 0:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            r2 = ((xx - w / 2) / (w / 2)) ** 2 * (w / h) + ((yy - h / 2) / (h / 2)) ** 2
            r2 /= r2.max()
            gain = 1.0 + 0.55 * v * r2 ** 1.5
            self.vig = cv2.merge([gain, gain, gain])

    def apply(self, img):
        if self.identity:
            return img
        img = cv2.LUT(img, self.lut)
        if self.vib:
            gray = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            img = cv2.addWeighted(img, 1.0 + self.vib, gray, -self.vib, 0)
        if self.vig is not None and self.vig.shape[:2] == img.shape[:2]:
            img = cv2.multiply(img, self.vig, dtype=cv2.CV_8U)
        return img


# ---------------------------------------------------------------- calibration

PATTERN = (9, 6)          # inner corners of the checkerboard


def checkerboard_png(path, square=120):
    cols, rows = PATTERN[0] + 1, PATTERN[1] + 1
    margin = square
    img = np.full((rows * square + 2 * margin, cols * square + 2 * margin), 255, np.uint8)
    for r in range(rows):
        for c in range(cols):
            if (r + c) % 2 == 0:
                y, x = margin + r * square, margin + c * square
                img[y:y + square, x:x + square] = 0
    cv2.imwrite(path, img)
    return path


def find_board(frame):
    """Returns (found, corners in full-res pixels, coverage box) quickly (works on a downscaled copy)."""
    h, w = frame.shape[:2]
    scale = 960.0 / w if w > 960 else 1.0
    small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else frame
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    flags = cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE | cv2.CALIB_CB_FAST_CHECK
    ok, corners = cv2.findChessboardCorners(gray, PATTERN, flags)
    if not ok:
        return False, None
    corners = corners / scale
    full_gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    corners = cv2.cornerSubPix(full_gray, corners.astype(np.float32), (11, 11), (-1, -1),
                               (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.01))
    return True, corners


def calibrate(views, w, h):
    obj = np.zeros((PATTERN[0] * PATTERN[1], 3), np.float32)
    obj[:, :2] = np.mgrid[0:PATTERN[0], 0:PATTERN[1]].T.reshape(-1, 2)
    objs = [obj] * len(views)
    rms, K, D, _, _ = cv2.calibrateCamera(objs, views, (w, h), None, None,
                                          flags=cv2.CALIB_FIX_ASPECT_RATIO)
    D = D.ravel().tolist() + [0.0] * 5
    return {"w": w, "h": h, "K": K.ravel().tolist(), "D": D[:5], "rms": float(rms)}
