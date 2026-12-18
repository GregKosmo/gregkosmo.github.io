#!/usr/bin/env python3
"""
vintage_scan.py — make photos look printed in an old magazine and scanned back in.

Needs only Pillow and NumPy:
    pip install pillow numpy

Examples
    python vintage_scan.py photo.jpg                      # -> photo_scan.webp next to it
    python vintage_scan.py photos/ -o out/                # every image in a folder
    python vintage_scan.py photos/ -o out/ --style mono --ink "#2b2440" --paper "#e9dfcb"
    python vintage_scan.py header.jpg --preset hero        # big header photo
    python vintage_scan.py gallery/ -o out/ --preset thumb # small gallery tiles
    python vintage_scan.py photo.jpg --cell 6 --misprint 3  # coarser dots, worse registration

Styles
    magazine  Four-colour (CMYK) halftone: rotated dot screens, slight dot gain,
              plates a touch out of register, on warm coated paper.        (default)
    mono      A single ink halftone on coloured stock, like old one-colour
              reproductions. Pick the ink and paper colours.

The look, step by step
    0. Auto film  measure the photo (tonal range, key, clipping, shadow area,
                  phone sharpening, colour cast, colourfulness, faces if OpenCV
                  is installed) and pick exposure, contrast, black crush,
                  local contrast and vibrance to suit it. --explain shows why.

Optional: pip install opencv-python  -> photos with people are exposed for skin.
    1. Tone       compress the range (print never reaches pure black or white),
                  soften and warm the colour.
    2. Separate   split into cyan, magenta, yellow and black ink plates.
    3. Screen     redraw each plate as dots on its own angled grid
                  (C 15°, M 75°, Y 0°, K 45°) -> the classic rosette.
    4. Press      dots spread a little and get ragged edges; plates shift
                  a pixel or two out of register.
    5. Paper      inks are multiplied onto paper with fibre texture.
    6. Scan       uneven scanner light, faint dust, fine grain, a light
                  softening so dots don't shimmer when the browser scales.

Tip: the dots should land at roughly 2 screen pixels where the photo is shown.
Export at about twice the width it's displayed at; the presets do this for you.
Everything is random-seeded from the file name, so re-running gives the same result.
"""
import argparse
import math
import os
import sys
import zlib

import numpy as np
from PIL import Image, ImageOps

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".tif", ".tiff", ".bmp", ".heic"}

# Process ink colours (as printed on white), sRGB 0–1
INKS = {
    "c": (0.00, 0.62, 0.88),
    "m": (0.88, 0.05, 0.50),
    "y": (1.00, 0.92, 0.05),
    "k": (0.13, 0.12, 0.13),
}
ANGLES = {"c": 15, "m": 75, "y": 0, "k": 45}


# ----------------------------------------------------------------- helpers
def hex_rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) / 255 for i in (0, 2, 4))


def box_blur(a, r):
    """Fast box blur along both axes (r = radius in px). Works on 2D or 3D arrays."""
    if r < 1:
        return a
    r = int(r)
    out = a
    for axis in (0, 1):
        pad = [(0, 0)] * out.ndim
        pad[axis] = (r + 1, r)
        p = np.pad(out, pad, mode="edge")
        c = np.cumsum(p, axis=axis, dtype=np.float64)
        n = out.shape[axis]
        hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
        lo = np.take(c, np.arange(0, n), axis=axis)
        out = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return out


def blur(a, sigma):
    """Approximate Gaussian blur with three box passes."""
    if sigma <= 0.2:
        return a
    # box radius for 3 passes approximating sigma
    r = max(1, int(round(math.sqrt(12 * sigma * sigma / 3 + 1) / 2)))
    for _ in range(3):
        a = box_blur(a, r)
    return a


def soften(a, amount):
    """Sub-pixel softening: mix with a 3x3 average (amount 0..1)."""
    if amount <= 0:
        return a
    return a * (1 - amount) + box_blur(a, 1) * amount


def fractal_noise(h, w, rng, octaves=5, base=4, persistence=0.55, aspect=1.0):
    """Smooth value noise in 0..1 built from upscaled random grids."""
    total = np.zeros((h, w), np.float32)
    amp, norm = 1.0, 0.0
    for o in range(octaves):
        gh = max(2, int(base * (2 ** o)))
        gw = max(2, int(base * (2 ** o) * aspect))
        g = rng.random((gh, gw)).astype(np.float32)
        img = Image.fromarray(g, mode="F").resize((w, h), Image.BICUBIC)
        total += np.asarray(img, np.float32) * amp
        norm += amp
        amp *= persistence
    total /= norm
    total -= total.min()
    return total / max(total.max(), 1e-6)


def shift(a, dx, dy):
    """Shift a plate by whole pixels, repeating the edge."""
    if dx == 0 and dy == 0:
        return a
    a = np.roll(a, (dy, dx), axis=(0, 1))
    if dy > 0: a[:dy] = a[dy:dy + 1]
    if dy < 0: a[dy:] = a[dy - 1:dy]
    if dx > 0: a[:, :dx] = a[:, dx:dx + 1]
    if dx < 0: a[:, dx:] = a[:, dx - 1:dx]
    return a


# ----------------------------------------------------------------- stages
def luminance(rgb):
    return rgb @ np.array([0.2126, 0.7152, 0.0722], np.float32)


# ---- colour space: sRGB <-> CIE Lab (L 0..100), all in NumPy --------------
_M = np.array([[0.4124564, 0.3575761, 0.1804375],
               [0.2126729, 0.7151522, 0.0721750],
               [0.0193339, 0.1191920, 0.9503041]], np.float32)
_MI = np.linalg.inv(_M).astype(np.float32)
_WHITE = np.array([0.95047, 1.0, 1.08883], np.float32)


def srgb_to_lab(rgb):
    lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = (lin @ _M.T) / _WHITE
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    L = 116 * f[..., 1] - 16
    A = 500 * (f[..., 0] - f[..., 1])
    B = 200 * (f[..., 1] - f[..., 2])
    return L.astype(np.float32), A.astype(np.float32), B.astype(np.float32)


def lab_to_srgb(L, A, B):
    fy = (L + 16) / 116
    fx, fz = fy + A / 500, fy - B / 200
    f = np.stack([fx, fy, fz], axis=-1)
    xyz = np.where(f ** 3 > 216 / 24389, f ** 3, (116 * f - 16) / (24389 / 27)) * _WHITE
    lin = np.clip(xyz @ _MI.T, 0, 1)
    rgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(rgb, 0, 1).astype(np.float32)


# ---- optional face finder (uses OpenCV if it's installed) ------------------
def find_faces(rgb):
    """Return face boxes (x, y, w, h) using OpenCV's built-in detector, or [] if unavailable."""
    try:
        import cv2
        path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        if not os.path.exists(path):
            return []
        det = cv2.CascadeClassifier(path)
        grey = (luminance(rgb) * 255).astype(np.uint8)
        min_side = max(24, int(min(grey.shape) * 0.06))
        faces = det.detectMultiScale(grey, scaleFactor=1.1, minNeighbors=6, minSize=(min_side, min_side))
        return [tuple(int(v) for v in f) for f in faces]
    except Exception:
        return []


# ---- measure the photo ------------------------------------------------------
def analyse(rgb):
    """Look at a small copy of the photo and describe it in numbers."""
    h, w, _ = rgb.shape
    scale = 640 / max(h, w)
    small = np.asarray(Image.fromarray((rgb * 255).astype(np.uint8)).resize(
        (max(1, int(w * scale)), max(1, int(h * scale))), Image.BILINEAR), np.float32) / 255
    L, A, B = srgb_to_lab(small)
    Ln = L / 100
    C = np.hypot(A, B)
    m = {}
    m["p"] = dict(zip((0.5, 2, 5, 50, 95, 98, 99.5), np.percentile(Ln, [0.5, 2, 5, 50, 95, 98, 99.5])))
    m["mean"] = float(Ln.mean())
    m["clip_hi"] = float((Ln > 0.97).mean())          # blown highlights
    m["clip_lo"] = float((Ln < 0.03).mean())          # blocked shadows
    m["shadow_area"] = float((Ln < 0.25).mean())
    # contrast: spread of the middle 90% of tones
    m["spread"] = float(m["p"][95] - m["p"][5])
    # 'phone look': fine local contrast relative to the overall picture
    base = blur(Ln, 6)
    m["detail"] = float(np.abs(Ln - base).mean())
    # colour: typical and strong chroma, ignoring near-greys
    m["chroma_mean"] = float(C.mean())
    m["chroma_p90"] = float(np.percentile(C, 90))
    # cast: average a/b of things that are probably meant to be grey
    neutral = (C < 18) & (Ln > 0.25) & (Ln < 0.92)
    if neutral.mean() > 0.03:
        m["cast"] = (float(A[neutral].mean()), float(B[neutral].mean()))
    else:
        m["cast"] = (0.0, 0.0)
    # faces: expose for skin when there are people
    faces = find_faces(small)
    m["faces"] = len(faces)
    if faces:
        vals = np.concatenate([Ln[y + hh // 4:y + 3 * hh // 4, x + ww // 4:x + 3 * ww // 4].ravel()
                               for x, y, ww, hh in faces])
        m["face_L"] = float(np.median(vals))
    return m


def choose(m, a):
    """Turn the measurements into settings. Anything set on the command line wins."""
    s = {}
    notes = []
    # levels: stretch, but don't stretch into big blown or blocked areas
    lo = m["p"][0.5] if m["clip_lo"] < 0.02 else 0.0
    hi = m["p"][99.5] if m["clip_hi"] < 0.02 else 1.0
    s["levels"] = (float(lo), float(hi))
    if m["clip_hi"] >= 0.02:
        notes.append(f"{m['clip_hi']:.0%} blown highlights: kept as paper white")

    # exposure: faces first, otherwise keep some of the photo's own mood (its 'key')
    def norm(v):
        return min(max((v - lo) / max(hi - lo, 1e-3), 0.02), 0.98)
    if m.get("faces"):
        src, tgt = norm(m["face_L"]), 0.60
        notes.append(f"{m['faces']} face(s): exposing for skin")
    else:
        src = norm(m["p"][50])
        # (Lab lightness: 0.5 is a photographic mid grey, most daylight photos sit 0.55–0.7)
        if src < 0.42:            # night / low-key: stay dark, just open up a little
            tgt = src + (0.42 - src) * 0.3
        elif src > 0.74:          # very bright: come down a little
            tgt = src - (src - 0.74) * 0.5 - 0.06
        else:
            tgt = 0.56 + 0.4 * (src - 0.60)
        tgt = min(max(tgt, 0.2), 0.7)
        key = "low-key (dark)" if src < 0.42 else "high-key (bright)" if src > 0.74 else "normal"
        notes.append(f"{key} scene: middle grey {src:.2f} -> {tgt:.2f}")
    s["gamma"] = min(max(math.log(tgt) / math.log(src), 0.5), 2.0) if a.target_mid is None else \
        min(max(math.log(a.target_mid) / math.log(src), 0.5), 2.0)

    # film contrast: flat photos get a stronger curve, contrasty ones a gentler one
    spread = m["spread"] / max(hi - lo, 1e-3)
    k = 3.6 * (0.62 / max(spread, 0.2)) ** 0.8
    s["film_contrast"] = a.film_contrast if a.film_contrast is not None else min(max(k, 2.4), 5.5)
    notes.append(f"tonal spread {spread:.2f}: film curve {s['film_contrast']:.1f}")

    # crushed blacks: less crushing when lots of the picture lives in shadow
    if m["p"][50] < 0.42:         # night/low-key: shadows *are* the picture, keep them deep
        crush = 0.03
    else:
        crush = 0.045 * (1 - min(m["shadow_area"] * 2.2, 1)) + 0.008
    s["crush"] = a.crush if a.crush is not None else crush
    notes.append(f"{m['shadow_area']:.0%} in shadow: crush {s['crush']:.3f}")

    # phone sharpening/HDR: flatten local contrast in proportion to how 'crunchy' it is
    lc = 1.0 - (m["detail"] - 0.03) * 8
    s["local_contrast"] = a.local_contrast if a.local_contrast is not None else min(max(lc, 0.7), 1.0)
    s["unhdr"] = a.unhdr if a.unhdr is not None else min(max((m["detail"] - 0.04) * 10, 0.0), 0.4)
    notes.append(f"fine detail {m['detail']:.3f}: local contrast x{s['local_contrast']:.2f}")

    # colour cast: undo most of a measured cast
    s["cast"] = tuple(-v * a.auto_balance for v in m["cast"])
    if abs(m["cast"][0]) + abs(m["cast"][1]) > 4:
        notes.append(f"colour cast a{m['cast'][0]:+.0f} b{m['cast'][1]:+.0f}: corrected")

    # vibrance: aim the strong colours (90th percentile chroma) at a target
    tgt_c = a.target_chroma if a.target_chroma is not None else 46.0
    v = (tgt_c / max(m["chroma_p90"], 1.0)) ** 0.6       # move only part-way toward the target
    s["vibrance"] = min(max(v, 0.78), 1.3)
    notes.append(f"colour p90 {m['chroma_p90']:.0f}: vibrance x{s['vibrance']:.2f}")
    return s, notes


def apply_vibrance(L, A, B, amount):
    """
    Vibrance, not saturation: when boosting, muted colours gain the most and
    already-strong colours barely move; when reducing, the loudest colours are
    pulled in hardest. Skin and wood tones (warm hues) move only half as much.
    """
    C = np.hypot(A, B)
    hue = np.degrees(np.arctan2(B, A)) % 360
    skin = np.clip(1 - np.abs(hue - 50) / 35, 0, 1) * np.clip(C / 15, 0, 1)
    if amount >= 1:
        f = 1 + (amount - 1) * np.clip(1 - C / 70, 0, 1)
    else:
        f = 1 - (1 - amount) * np.clip(C / 45, 0.25, 1)
    f = 1 + (f - 1) * (1 - 0.5 * skin)
    return A * f, B * f


def auto_film(rgb, a, name=""):
    """
    Measure the photo, choose settings from what it finds, then rebuild its
    tones like an analog print: levels, cast, exposure, un-HDR, film curve
    with crushed blacks and soft highlights, vibrance. Works in CIE Lab so
    brightness and colour are adjusted separately.
    """
    m = analyse(rgb)
    s, notes = choose(m, a)
    if a.explain:
        print(f"  {name}")
        for n in notes:
            print(f"    - {n}")

    L, A, B = srgb_to_lab(rgb)
    Ln = L / 100
    # colour cast
    A, B = A + s["cast"][0], B + s["cast"][1]
    # levels + exposure
    lo, hi = s["levels"]
    Ln = np.clip((Ln - lo) / max(hi - lo, 1e-3), 0, 1) ** s["gamma"]
    # un-HDR: flatten fine local contrast, re-darken lifted shadow regions
    base = blur(Ln, max(Ln.shape) / 60)
    Ln = base + (Ln - base) * s["local_contrast"] - s["unhdr"] * (1 - base) ** 3 * 0.25
    Ln = np.clip(Ln, 0, 1)
    # film curve: crushed toe, S-curve, soft shoulder
    x = np.clip((Ln - s["crush"]) / (1 - s["crush"]), 0, 1)
    k = s["film_contrast"]
    sc = 1 / (1 + np.exp(-k * (x - 0.5)))
    s0, s1 = 1 / (1 + math.exp(k * 0.5)), 1 / (1 + math.exp(-k * 0.5))
    x = (sc - s0) / (s1 - s0)
    x = x * (1 - 0.06 * x * x) + 0.06 * x ** 3 * 0.5            # soft shoulder
    Lout = np.clip(x, 0, 1) * 100
    # keep colour in step with the new brightness (darker = slightly less chroma)
    ratio = np.clip((Lout + 5) / (L + 5), 0.5, 1.3)
    A, B = A * ratio ** 0.5, B * ratio ** 0.5
    A, B = apply_vibrance(Lout, A, B, s["vibrance"])
    return lab_to_srgb(Lout, A, B)


def tone(rgb, sat=0.82, warm=0.06, black=0.06, white=0.96, contrast=1.0):
    lum = (rgb @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    rgb = lum + (rgb - lum) * sat
    rgb = rgb + np.array([warm, warm * 0.45, -warm * 0.6], np.float32)
    rgb = (rgb - 0.5) * contrast + 0.5
    rgb = black + np.clip(rgb, 0, 1) * (white - black)
    return np.clip(rgb, 0, 1)


def _mix(cov, paper):
    """Average colour of a halftoned patch: paper times each ink's filtered light."""
    out = np.broadcast_to(paper, cov.shape[:-1] + (3,)).astype(np.float64).copy()
    for i, name in enumerate("cmyk"):
        a_ = 1 - np.array(INKS[name], np.float64)
        out = out * (1 - cov[..., i:i + 1] * a_)
    return out


_LUT_CACHE = {}


def separation_lut(paper, gcr, n=25):
    """
    Solve, for a grid of target colours, how much C, M, Y (and K) ink reproduces
    that colour on this paper with these inks. Newton's method on the actual
    ink model, so purples stay purple and blues stay blue.
    """
    key = (tuple(np.round(paper, 3)), round(gcr, 3), n)
    if key in _LUT_CACHE:
        return _LUT_CACHE[key]
    g = np.linspace(0, 1, n)
    R, G, B = np.meshgrid(g, g, g, indexing="ij")
    tgt = np.stack([R, G, B], -1).reshape(-1, 3) * paper           # can't be brighter than paper
    tgt = np.clip(tgt, 0.02, None)
    # black: replace part of the grey component
    rel = tgt / paper
    mx, mn = rel.max(axis=1), rel.min(axis=1)
    sat = (mx - mn) / np.maximum(mx, 1e-3)
    k = gcr * np.clip(1 - mx, 0, 1) * (1 - sat) ** 2         # black only replaces greys, not vivid colours
    cov = np.zeros((len(tgt), 4))
    cov[:, 3] = k
    cov[:, :3] = np.clip(1 - tgt / paper, 0, 1)[:, :3] * (1 - k[:, None])
    a_ = np.stack([1 - np.array(INKS[c]) for c in "cmy"])         # 3 inks x 3 channels
    for _ in range(25):
        out = _mix(cov, paper)
        err = out - tgt
        # Jacobian d out_ch / d cov_j = -a_j,ch * out_ch / (1 - cov_j a_j,ch)
        denom = 1 - cov[:, :3, None] * a_[None]                     # (N,3 inks,3 ch)
        J = -(a_[None] * out[:, None, :]) / np.maximum(denom, 1e-3)   # (N,3,3) [ink, ch]
        J = np.transpose(J, (0, 2, 1))                               # (N, ch, ink)
        JtJ = J.transpose(0, 2, 1) @ J + 1e-4 * np.eye(3)
        step = np.linalg.solve(JtJ, (J.transpose(0, 2, 1) @ err[..., None]))[..., 0]
        cov[:, :3] = np.clip(cov[:, :3] - step, 0, 1)
    lut = cov.reshape(n, n, n, 4).astype(np.float32)
    _LUT_CACHE[key] = lut
    return lut


def apply_lut(rgb, lut):
    """Trilinear lookup of ink coverages for every pixel."""
    n = lut.shape[0]
    x = np.clip(rgb, 0, 1) * (n - 1)
    i0 = np.minimum(np.floor(x).astype(np.int32), n - 2)
    f = x - i0
    out = np.zeros(rgb.shape[:2] + (4,), np.float32)
    for dr in (0, 1):
        wr = f[..., 0] if dr else 1 - f[..., 0]
        for dg in (0, 1):
            wg = f[..., 1] if dg else 1 - f[..., 1]
            for db in (0, 1):
                wb = f[..., 2] if db else 1 - f[..., 2]
                out += (wr * wg * wb)[..., None] * lut[i0[..., 0] + dr, i0[..., 1] + dg, i0[..., 2] + db]
    return out


def to_cmyk(rgb, gcr=0.55):
    """Naive separation with partial grey-component replacement."""
    cmy = 1 - rgb
    k = cmy.min(axis=2) * gcr
    denom = np.maximum(1 - k, 1e-4)[..., None]
    cmy = (cmy - k[..., None]) / denom
    return np.clip(cmy[..., 0], 0, 1), np.clip(cmy[..., 1], 0, 1), np.clip(cmy[..., 2], 0, 1), k


def screen(cov, cell, angle_deg, edge_noise, aa=0.9):
    """
    Amplitude-modulated halftone of a coverage map (0..1 -> ink 0..1).
    Uses the 'Euclidean' spot function so dots grow round, touch at 50%,
    and invert into holes in the shadows, like a real screen.
    """
    h, w = cov.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = math.radians(angle_deg)
    u = (xx * math.cos(t) + yy * math.sin(t)) * (2 * math.pi / cell)
    v = (-xx * math.sin(t) + yy * math.cos(t)) * (2 * math.pi / cell)
    spot = 0.5 + 0.25 * (np.cos(u) + np.cos(v))          # 1 at dot centres, 0 between
    # Map coverage to a threshold so the inked area ≈ coverage
    thr = 1 - cov
    thr = thr + edge_noise                                 # ragged dot edges
    # anti-aliased step; width in spot units ≈ one pixel
    width = aa * (2 * math.pi / cell) * 0.35
    return np.clip((spot - thr) / width + 0.5, 0, 1)


def paper_texture(h, w, rng, strength=0.06):
    fibre = fractal_noise(h, w, rng, octaves=5, base=6, aspect=6.0)      # long fibres
    blotch = fractal_noise(h, w, rng, octaves=3, base=2)                  # uneven stock
    fine = rng.random((h, w)).astype(np.float32)
    t = 0.55 * fibre + 0.25 * blotch + 0.20 * fine
    return 1 - strength * (t - t.mean()) * 2


def scanner(img, rng, light=0.10, dust=0.00004, grain=0.035):
    h, w, _ = img.shape
    # uneven light: brighter in the middle, falls off to one side
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * (0.45 + rng.random() * 0.1), h * (0.45 + rng.random() * 0.1)
    d = np.sqrt(((xx - cx) / w) ** 2 + ((yy - cy) / h) ** 2)
    light_map = 1 - light * (d / d.max()) ** 1.6
    light_map *= 1 - light * 0.4 * fractal_noise(h, w, rng, octaves=2, base=2)
    img = img * light_map[..., None]
    # film-like grain, slightly stronger in mid-tones
    g = (rng.standard_normal((h, w)).astype(np.float32)) * grain
    lum = img.mean(axis=2, keepdims=True)
    img = img + g[..., None] * (0.4 + 0.6 * (1 - np.abs(lum - 0.5) * 2))
    # dust: a few tiny dark specks and light fibres
    n = int(h * w * dust)
    for _ in range(n):
        x, y = int(rng.random() * w), int(rng.random() * h)
        r = 1 + int(rng.random() * 2)
        dark = rng.random() < 0.7
        val = 0.25 if dark else 1.0
        img[max(0, y - r):y + r, max(0, x - r):x + r] = (
            img[max(0, y - r):y + r, max(0, x - r):x + r] * 0.5 + val * 0.5)
    return np.clip(img, 0, 1)


# ----------------------------------------------------------------- styles
def magazine(rgb, a, rng):
    h, w, _ = rgb.shape
    graphic = getattr(a, "graphic", False)
    if graphic:
        rgb = tone(rgb, sat=1.0, warm=0.0, black=a.black, white=1.0)
    else:
        rgb = tone(rgb, sat=a.saturation, warm=a.warmth, black=a.black, white=a.white)
        # tiny pre-blur so detail inside a dot doesn't break it up
        rgb = blur(rgb, a.cell * 0.18)
    paper = np.array(hex_rgb(a.paper), np.float32)
    cov = apply_lut(rgb, separation_lut(paper, gcr=0.5))
    c, m, y, k = cov[..., 0], cov[..., 1], cov[..., 2], cov[..., 3]
    out = np.ones((h, w, 3), np.float32) * paper
    # registration offsets (px); black is the key plate and stays put
    mis = a.misprint
    offsets = {"c": (round(mis * 1.0), 0), "m": (0, round(mis * 0.8)),
               "y": (-round(mis * 0.7), -round(mis * 0.6)), "k": (0, 0)}
    for name, cov in (("y", y), ("c", c), ("m", m), ("k", k)):
        cov = np.clip(cov * (1 + a.dot_gain) , 0, 1)           # dot gain
        rag = (fractal_noise(h, w, rng, octaves=3, base=w / 18) - 0.5) * a.rag
        if graphic and (name == "k" or True):
            # line art and solid areas print as solid ink; only tints get dots
            solid = np.clip((cov - 0.88) / 0.08, 0, 1)
            if name == "k":
                ink = np.clip(cov * 1.15 + rag * 0.5, 0, 1)
            else:
                ink = screen(cov, a.cell, ANGLES[name] + a.angle, rag) * (1 - solid) + solid
        else:
            ink = screen(cov, a.cell, ANGLES[name] + a.angle, rag)
            # --dots: 1 = pure halftone, 0 = smooth ink; in between the dots read as texture
            ink = cov * (1 - a.dots) + ink * a.dots
        ink = soften(ink, 0.35)                                 # ink spreads into paper
        ink = shift(ink, *offsets[name])
        col = np.array(INKS[name], np.float32)
        # multiply ink onto paper (transparent process inks)
        out *= 1 - ink[..., None] * (1 - col) * a.density
    return out


def mono(rgb, a, rng):
    h, w, _ = rgb.shape
    lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    lum = (lum - 0.5) * a.contrast + 0.5
    lum = blur(lum, a.cell * 0.18)
    cov = np.clip(1 - lum, 0, 1) ** 0.9
    cov = np.clip(cov * (1 + a.dot_gain), 0, 1)
    rag = (fractal_noise(h, w, rng, octaves=3, base=w / 18) - 0.5) * a.rag
    ink = screen(cov, a.cell, 45 + a.angle, rag)
    ink = soften(cov * (1 - a.dots) + ink * a.dots, 0.35)
    paper = np.array(hex_rgb(a.paper), np.float32)
    col = np.array(hex_rgb(a.ink), np.float32)
    # multiply the ink onto the paper
    return paper * (1 - ink[..., None] * (1 - col) * a.density)


STYLES = {"magazine": magazine, "mono": mono}

# Size presets. Dots should land around 2 screen px where the photo is shown.
#   hero   full-width header photo        ~1.2–1.5 MB
#   web    large photos in the page       ~600–800 KB
#   thumb  gallery tiles / small photos   ~300–400 KB
PRESETS = {
    "hero":  {"width": 2000, "cell": 4.5, "quality": 80},
    "web":   {"width": 1600, "cell": 4.0, "quality": 78},
    "thumb": {"width": 1100, "cell": 3.2, "quality": 78},
    "full":  {"width": 0, "cell": None, "quality": 84, "min_width": 2000},  # original size (small photos scaled up to 2000px)
}


# ----------------------------------------------------------------- driver
def is_graphic(im):
    """Logos and flat artwork: transparency, or very few distinct colours."""
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        return True
    small = im.convert("RGB").resize((96, 96), Image.NEAREST)
    return len(set(small.get_flattened_data())) < 80


def process(path, out_path, a):
    rng = np.random.default_rng(a.seed if a.seed is not None else zlib.crc32(os.path.basename(path).encode()))
    im = ImageOps.exif_transpose(Image.open(path))
    graphic = a.mode == "graphic" or (a.mode == "auto" and is_graphic(im))
    alpha = None
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        alpha = im.getchannel("A")
        flat = Image.new("RGB", im.size, (255, 255, 255))
        flat.paste(im, mask=alpha)
        im = flat
    else:
        im = im.convert("RGB")

    width = a.width
    if not width and getattr(a, "min_width", 0) and im.width < a.min_width:
        width = a.min_width          # room for dots *and* detail
    if width and im.width != width:
        # small photos are scaled up too, so there's room for a fine dot screen
        size = (width, round(im.height * width / im.width))
        im = im.resize(size, Image.LANCZOS)
        if alpha is not None:
            alpha = alpha.resize(size, Image.LANCZOS)
    cell = a.cell if a.cell is not None else min(max(im.width / 640, 2.8), 6.0)
    a = argparse.Namespace(**{**vars(a), "cell": cell, "graphic": graphic})

    rgb = np.asarray(im, np.float32) / 255
    h, w, _ = rgb.shape
    if a.auto and not graphic:
        rgb = auto_film(rgb, a, os.path.basename(path))
    elif a.explain:
        print(f"  {os.path.basename(path)}\n    - flat artwork: colours kept as drawn")

    out = STYLES[a.style](rgb, a, rng)
    out *= paper_texture(h, w, rng, a.paper_texture)[..., None]
    out = scanner(out, rng, light=a.light * (0.4 if graphic else 1), dust=a.dust, grain=a.grain)
    out = soften(out, a.soft)
    if a.explain:
        print(f"    - dot size {cell:.1f}px at {w}x{h}")

    rgb8 = (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
    fmt = os.path.splitext(out_path)[1].lower()
    if alpha is not None and fmt != ".jpg" and fmt != ".jpeg":
        # keep the transparent background; ink edges get a slightly ragged, printed edge
        al = np.asarray(alpha, np.float32) / 255
        al = blur(al, 0.8)
        al = np.clip((al - 0.5) * 2.2 + 0.5 + (fractal_noise(h, w, rng, 3, w / 30) - 0.5) * 0.35, 0, 1)
        img = Image.fromarray(np.dstack([rgb8, (al * 255).astype(np.uint8)]), "RGBA")
    else:
        img = Image.fromarray(rgb8)
    if fmt == ".webp":
        img.save(out_path, quality=a.quality, method=6)
    elif fmt in (".jpg", ".jpeg"):
        img.save(out_path, quality=a.quality, optimize=True, progressive=True)
    else:
        img.save(out_path)
    return out_path


def main():
    p = argparse.ArgumentParser(description="Make photos look printed in an old magazine and scanned back in.")
    p.add_argument("inputs", nargs="+", help="image files and/or folders")
    p.add_argument("-o", "--out", help="output folder (default: next to each input)")
    p.add_argument("--style", choices=STYLES, default="magazine")
    p.add_argument("--format", choices=["webp", "jpg", "png"], default="webp")
    p.add_argument("--quality", type=int, help="export quality (preset sets it)")
    p.add_argument("--preset", choices=PRESETS, default="web",
                   help="size presets: hero (big header photo), web (default), thumb (gallery tiles), full (original size)")
    p.add_argument("--width", type=int, help="work and export at this width (0 = keep original)")
    p.add_argument("--suffix", default="_scan")
    p.add_argument("--mode", choices=["auto", "photo", "graphic"], default="auto",
                   help="graphic = logos/flat art: no photo correction, transparency kept (auto-detected)")
    p.add_argument("--seed", type=int, help="fix the randomness (dust, noise) for repeatable output")

    g = p.add_argument_group("print")
    g.add_argument("--cell", type=float, help="halftone cell size in px (dot spacing)")
    g.add_argument("--dots", type=float, default=0.55, help="how visible the dot pattern is (1 = pure halftone, 0 = none)")
    g.add_argument("--angle", type=float, default=0, help="rotate all screens by this many degrees")
    g.add_argument("--misprint", type=float, default=1.5, help="how far plates drift out of register, px")
    g.add_argument("--dot-gain", type=float, default=0.08, help="how much dots spread (0–0.3)")
    g.add_argument("--rag", type=float, default=0.10, help="raggedness of dot edges (0–0.3)")
    g.add_argument("--density", type=float, default=1.0, help="ink strength (0–1)")
    g.add_argument("--saturation", type=float, default=0.95)
    g.add_argument("--warmth", type=float, default=0.03)
    g.add_argument("--black", type=float, default=0.035, help="lift blacks (0–0.2)")
    g.add_argument("--white", type=float, default=0.97, help="dull whites (0.85–1)")
    g.add_argument("--contrast", type=float, default=1.05, help="mono style only")
    g.add_argument("--paper", default="#f3ecdc", help="paper colour")
    g.add_argument("--ink", default="#2b2440", help="ink colour (mono style)")

    f = p.add_argument_group("auto film look (measured from each photo; set any of these to override)")
    f.add_argument("--no-auto", dest="auto", action="store_false", help="skip the automatic film/tone step")
    f.add_argument("--explain", action="store_true", help="print what was measured and chosen for each photo")
    f.add_argument("--target-mid", type=float, help="force where middle grey lands (e.g. 0.47)")
    f.add_argument("--crush", type=float, help="force how much shadow falls into black (0–0.08)")
    f.add_argument("--film-contrast", type=float, help="force S-curve strength (2.5 soft – 5.5 punchy)")
    f.add_argument("--local-contrast", type=float, help="force local contrast (1 = keep, 0.6 = flat/analog)")
    f.add_argument("--unhdr", type=float, help="force shadow re-darkening (0–0.5)")
    f.add_argument("--auto-balance", type=float, default=0.5, help="how much of a measured colour cast to remove (0–1)")
    f.add_argument("--target-chroma", type=float, help="force how colourful strong colours end up (Lab chroma, ~46)")

    s = p.add_argument_group("scan")
    s.add_argument("--paper-texture", type=float, default=0.07)
    s.add_argument("--light", type=float, default=0.10, help="uneven scanner light (0–0.3)")
    s.add_argument("--dust", type=float, default=0.00002, help="specks per pixel")
    s.add_argument("--grain", type=float, default=0.02)
    s.add_argument("--soft", type=float, default=0.25, help="final softening (0 = crisp dots)")
    a = p.parse_args()
    for key, val in PRESETS[a.preset].items():
        if getattr(a, key, None) is None:
            setattr(a, key, val)

    files = []
    for inp in a.inputs:
        if os.path.isdir(inp):
            for f in sorted(os.listdir(inp)):
                if os.path.splitext(f)[1].lower() in IMAGE_EXTS:
                    files.append(os.path.join(inp, f))
        elif os.path.isfile(inp):
            files.append(inp)
        else:
            print(f"skip: {inp} not found", file=sys.stderr)
    if not files:
        p.error("no images found")
    if a.out:
        os.makedirs(a.out, exist_ok=True)

    for f in files:
        stem = os.path.splitext(os.path.basename(f))[0] + a.suffix + "." + a.format
        dest = os.path.join(a.out or os.path.dirname(os.path.abspath(f)), stem)
        try:
            process(f, dest, a)
            print(f"ok   {f} -> {dest}")
        except Exception as e:  # keep going on a bad file
            print(f"fail {f}: {e}", file=sys.stderr)


if __name__ == "__main__":
    main()
