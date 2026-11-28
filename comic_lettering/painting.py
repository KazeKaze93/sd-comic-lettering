"""Painted areas that lie on the art under the lettering: screen tones, speed and focus lines, frames.

Each function takes the size of the image and the mask of the area (a boolean array of that
size) and returns an RGBA layer the size of the image, clear outside the area, to be
composited onto the art. Sizes are relative to the image's shorter side, so a look scales
with the image.
"""
import math
import random
from typing import List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi

TONE_LOOKS = ("dots", "hatch", "cross", "fade")
LINES_LOOKS = ("focus", "speed", "tremor")
FRAME_LOOKS = ("border", "double", "dark")

TONE_CELL = 0.012      # of the shorter side: the pitch of a tone's dots or lines, with strength 1
TONE_FLOOR = 3         # pixels: no tone is finer
DOT_RADIUS = 0.32      # of a cell, in a plain tone of dots
HATCH_WIDTH = 0.18     # of a cell: half the width of a hatching line
FADE_FROM = 0.04       # of a cell: the radius of the smallest dot of a fading tone
FADE_TO = 0.46         # and of the largest
SPEED_LINES = 46       # streaks in a speed-lines area of strength 1
SPEED_LENGTH = (0.2, 1.0)  # of the area's diagonal: the shortest and the longest streak
SPEED_WIDTH = 0.004    # of the shorter side: the widest streak
FOCUS_RAYS = 120       # rays of a focus-lines area of strength 1
FOCUS_HOLE = 0.35      # of the area's half-size: the clear middle the rays stop short of
FOCUS_JITTER = 0.25    # how much the rays' inner ends differ, of the hole
FOCUS_SPREAD = 0.006   # radians: the angle at which a ray widens, at most, with the base number of rays
SOFTEN = 0.6           # pixels of blur that smooth the edges of drawn lines
TREMOR_LANE = 0.55     # of the brush width: how far from the path the wavy lines run, on each side
TREMOR_WAVE = 1.1      # of the brush width: the length of one wave
TREMOR_SWING = 0.14    # of the brush width: how far a wavy line swings from its lane
TREMOR_DASH = (1.5, 4.0)   # of a wave: the length of a stretch of line
TREMOR_GAP = (0.5, 1.6)    # of a wave: the gap between two stretches
TREMOR_WIDTH = 0.0035  # of the shorter side: how thick a wavy line is
FRAME_WIDTH = 0.008    # of the shorter side: the width of a frame's border, with strength 1
FRAME_FLOOR = 2       # pixels
WINDOW_FILL = (14, 14, 18)
WINDOW_ALPHA = 0.9
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)


def _layer(color, alpha):
    # type: (Tuple[int, int, int], np.ndarray) -> Image.Image
    """A flat color through an alpha of 0..1 (an array the size of the image)."""
    layer = Image.new("RGBA", (alpha.shape[1], alpha.shape[0]), tuple(color) + (0,))
    layer.putalpha(Image.fromarray((np.clip(alpha, 0.0, 1.0) * 255).astype(np.uint8), "L"))
    return layer


def _bounds(mask):
    # type: (np.ndarray) -> Tuple[float, float, float, float]
    """The box of the area: (x0, y0, x1, y1)."""
    ys, xs = np.nonzero(mask)
    return float(xs.min()), float(ys.min()), float(xs.max() + 1), float(ys.max() + 1)


def tone(mask, look, cell, angle, ink):
    # type: (np.ndarray, str, int, float, Tuple[int, int, int]) -> Image.Image
    """A screen tone over the area: `dots` in rows, `hatch` lines, `cross` hatching, or `fade`
    dots that grow along the pattern's direction. cell is the pitch in pixels, angle the turn of the pattern."""
    ys, xs = np.mgrid[0:mask.shape[0], 0:mask.shape[1]]
    cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    u = (xs * cos + ys * sin) / float(cell)
    v = (-xs * sin + ys * cos) / float(cell)
    fu, fv = (u % 1.0) - 0.5, (v % 1.0) - 0.5
    if look == "hatch":
        reach, distance = HATCH_WIDTH, np.abs(fv)
    elif look == "cross":
        reach, distance = HATCH_WIDTH, np.minimum(np.abs(fv), np.abs(fu))
    elif look == "fade":
        x0, y0, x1, y1 = _bounds(mask)
        corners = [(-x * sin + y * cos) / float(cell) for x in (x0, x1) for y in (y0, y1)]
        along = np.clip((v - min(corners)) / max(1e-6, max(corners) - min(corners)), 0.0, 1.0)
        reach, distance = FADE_FROM + (FADE_TO - FADE_FROM) * along, np.hypot(fu, fv)
    else:
        reach, distance = DOT_RADIUS, np.hypot(fu, fv)
    alpha = np.clip((reach - distance) * cell + 0.5, 0.0, 1.0) * mask  # a pixel of soft edge
    return _layer(ink, alpha)


def lines(mask, look, strength, angle, ink, seed, short_side):
    # type: (np.ndarray, str, float, float, Tuple[int, int, int], int, int) -> Image.Image
    """Lines over the area: `speed` streaks along `angle` (degrees, 0 is level), or `focus` rays
    that run in towards the middle of the area and leave it clear."""
    height, width = mask.shape
    x0, y0, x1, y1 = _bounds(mask)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    diagonal = math.hypot(x1 - x0, y1 - y0)
    rng = random.Random(seed)
    canvas = Image.new("L", (width, height), 0)
    pen = ImageDraw.Draw(canvas)
    if look == "speed":
        cos, sin = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        for _ in range(max(1, int(SPEED_LINES * strength))):
            across = rng.uniform(-0.5, 0.5) * diagonal  # where the streak lies across the direction
            length = rng.uniform(*SPEED_LENGTH) * diagonal
            along = rng.uniform(-0.5, 0.5) * diagonal
            wide = max(1.0, rng.uniform(0.3, 1.0) * SPEED_WIDTH * short_side)
            px, py = cx - sin * across + cos * along, cy + cos * across + sin * along
            pen.line([(px - cos * length / 2.0, py - sin * length / 2.0), (px + cos * length / 2.0, py + sin * length / 2.0)],
                     fill=255, width=int(round(wide)))
    else:
        outer = diagonal / 2.0 * 1.05
        hole = FOCUS_HOLE * min(x1 - x0, y1 - y0) / 2.0
        count = max(8, int(FOCUS_RAYS * strength))
        for index in range(count):
            theta = 2 * math.pi * (index + rng.uniform(-0.4, 0.4)) / count
            spread = rng.uniform(0.2, 1.0) * FOCUS_SPREAD * FOCUS_RAYS / count  # fewer rays are wider, as they fill the same circle
            inner = hole * (1 + rng.uniform(-FOCUS_JITTER, FOCUS_JITTER))
            pen.polygon([(cx + outer * math.cos(theta - spread), cy + outer * math.sin(theta - spread)),
                         (cx + outer * math.cos(theta + spread), cy + outer * math.sin(theta + spread)),
                         (cx + inner * math.cos(theta), cy + inner * math.sin(theta))], fill=255)
    soft = np.asarray(canvas.filter(ImageFilter.GaussianBlur(SOFTEN)), dtype=np.float32) / 255.0
    return _layer(ink, soft * mask)


def tremor(shape, paths, strength, ink, seed, short_side):
    # type: (Tuple[int, int], List[Tuple[List[Tuple[float, float]], float]], float, Tuple[int, int, int], int, int) -> Image.Image
    """Wavy broken lines that run along the paths, on both sides: the shiver drawn along the
    outline of a body that shakes. A path is (points, width): the brush's own width for a
    stroke. Not clipped to the area: the lines stand just beside the stroke."""
    height, width = shape
    rng = random.Random(seed)
    canvas = Image.new("L", (width, height), 0)
    pen = ImageDraw.Draw(canvas)
    lanes = [-TREMOR_LANE, TREMOR_LANE] + ([0.0] if strength > 1.5 else [])
    for points, wide in paths:
        if len(points) < 2:
            continue
        steps = np.array(points, dtype=np.float64)
        length = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(steps, axis=0).T))])
        total = float(length[-1])
        if total < 1.0:
            continue
        along = np.arange(0.0, total, 2.0)
        xs, ys = np.interp(along, length, steps[:, 0]), np.interp(along, length, steps[:, 1])
        dx, dy = np.gradient(xs), np.gradient(ys)
        norm = np.maximum(np.hypot(dx, dy), 1e-6)
        nx, ny = -dy / norm, dx / norm  # beside the path
        wave = max(10.0, wide * TREMOR_WAVE)
        for lane in lanes:
            position = rng.uniform(0.0, wave)
            while position < total:
                dash = rng.uniform(*TREMOR_DASH) * wave
                end = min(total, position + dash)
                index = np.nonzero((along >= position) & (along <= end))[0]
                if len(index) > 1:
                    swing = wide * TREMOR_SWING * np.sin(2 * math.pi * along[index] / wave + rng.uniform(0, 6.28))
                    offset = wide * lane + swing
                    line = [(float(xs[i] + nx[i] * o), float(ys[i] + ny[i] * o)) for i, o in zip(index, offset)]
                    pen.line(line, fill=255, width=max(2, int(round(short_side * TREMOR_WIDTH * rng.uniform(0.8, 1.3)))), joint="curve")
                position = end + rng.uniform(*TREMOR_GAP) * wave
    soft = np.asarray(canvas.filter(ImageFilter.GaussianBlur(SOFTEN)), dtype=np.float32) / 255.0
    return _layer(ink, soft)


def frame(mask, look, width, ink):
    # type: (np.ndarray, str, int, Tuple[int, int, int]) -> Image.Image
    """A border along the area's outline, like the window of a cutaway: `border`, `double` (two
    lines with white between) or `dark` (the inside darkened, with a light border)."""
    inside = ndi.distance_transform_edt(mask)
    outside = ndi.distance_transform_edt(~mask)
    signed = outside - inside  # positive outside the area, negative inside it
    if look == "double":
        white = ((signed > 0) & (signed <= width * 1.1)).astype(np.float32)
        black = ((signed > width * 1.1) & (signed <= width * 1.8)) | ((signed <= 0) & (signed >= -width * 0.7))
        layer = Image.alpha_composite(_layer(WHITE, white), _layer(ink, black.astype(np.float32)))
        return layer
    border = (np.abs(signed) <= width / 2.0).astype(np.float32)
    if look == "dark":
        body = _layer(WINDOW_FILL, mask.astype(np.float32) * WINDOW_ALPHA)
        return Image.alpha_composite(body, _layer(WHITE, border))
    return _layer(ink, border)
