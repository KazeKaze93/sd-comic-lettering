"""Bubbles with spikes or scallops are found; the look-alikes that stay out.

The thresholds of the detector were measured on generated scenes: 50 without any bubble (white
dresses, lace, foam, clouds, fur, stickers, starbursts, teeth, windows) where nothing was found,
and drawn and generated bubbles of every shape. These tests keep the shapes in view.

Run from the repository folder:  python -m pytest tests
"""
import math
import os
import random
import sys
from typing import List, Tuple

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering.detect import detect_bubbles  # noqa: E402

SIZE = (640, 640)
BACKGROUND = (112, 118, 126)
FILL = (250, 250, 250)
INK = (20, 20, 20)
OUTLINE = 5
BOX = (200, 180, 440, 400)  # a bubble about 7 % of the picture


def canvas():
    # type: () -> Image.Image
    return Image.new("RGB", SIZE, BACKGROUND)


def star(box, spikes, inner, rng=None, fill=FILL, outline=INK):
    # type: (Tuple[int, int, int, int], int, float, random.Random, Tuple, Tuple) -> Image.Image
    image = canvas()
    cx, cy, a, b = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0, (box[2] - box[0]) / 2.0, (box[3] - box[1]) / 2.0
    points = []
    for index in range(spikes * 2):
        turn = math.pi * index / spikes
        reach = (1.0 - (rng.uniform(0.0, 0.1) if rng else 0.0)) if index % 2 == 0 else inner
        points.append((cx + a * reach * math.cos(turn), cy + b * reach * math.sin(turn)))
    pen = ImageDraw.Draw(image)
    pen.polygon(points, fill=fill)
    if outline is not None:
        pen.line(points + [points[0]], fill=outline, width=OUTLINE, joint="curve")
    return image


def found(image):
    # type: (Image.Image) -> List
    return detect(np.asarray(image))


def detect(rgb):
    # type: (np.ndarray) -> List
    return detect_bubbles(rgb)


def test_a_burst_bubble_is_found():
    # type: () -> None
    assert len(found(star(BOX, 16, 0.66))) == 1


def test_a_deep_burst_on_an_oval_is_found():
    # type: () -> None
    assert len(found(star((150, 200, 490, 380), 16, 0.6))) == 1


def test_a_jagged_bubble_is_found():
    # type: () -> None
    assert len(found(star(BOX, 22, 0.7, random.Random(3)))) == 1


def test_a_scalloped_cloud_bubble_is_found():
    # type: () -> None
    image = canvas()
    pen = ImageDraw.Draw(image)
    cx, cy, a, b = 320, 290, 120, 110
    circles = [(cx + (a - 28) * math.cos(2 * math.pi * i / 14), cy + (b - 28) * math.sin(2 * math.pi * i / 14), 34) for i in range(14)]
    pen.ellipse((cx - 0.8 * a, cy - 0.8 * b, cx + 0.8 * a, cy + 0.8 * b), fill=INK)
    for x, y, r in circles:
        pen.ellipse((x - r - OUTLINE, y - r - OUTLINE, x + r + OUTLINE, y + r + OUTLINE), fill=INK)
    pen.ellipse((cx - 0.8 * a + OUTLINE, cy - 0.8 * b + OUTLINE, cx + 0.8 * a - OUTLINE, cy + 0.8 * b - OUTLINE), fill=FILL)
    for x, y, r in circles:
        pen.ellipse((x - r, y - r, x + r, y + r), fill=FILL)
    assert len(found(image)) == 1


def test_the_bubble_found_is_where_it_was_drawn():
    # type: () -> None
    bubbles = found(star(BOX, 16, 0.66))
    x0, y0, x1, y1 = bubbles[0].bbox()
    assert BOX[0] <= x0 and x1 <= BOX[2] and BOX[1] <= y0 and y1 <= BOX[3]
    assert (x1 - x0) > 0.5 * (BOX[2] - BOX[0])


@pytest.mark.parametrize("what", ["small", "tinted", "no outline", "gray fill on gray", "rectangle", "dim"])
def test_look_alikes_stay_out(what):
    # type: (str) -> None
    box = {"small": (300, 300, 350, 350)}.get(what, BOX)
    kwargs = {}
    if what == "tinted":
        kwargs["fill"] = (232, 190, 160)  # skin in a bright scene
    if what == "no outline":
        kwargs["outline"] = None
    if what == "dim":
        kwargs["fill"] = (110, 110, 110)
    image = star(box, 16, 0.66, **kwargs)
    if what == "gray fill on gray":
        image = star(box, 16, 0.66, fill=BACKGROUND, outline=None)
    if what == "rectangle":
        image = canvas()
        ImageDraw.Draw(image).rectangle(BOX, fill=FILL, outline=INK, width=OUTLINE)  # a window pane, a picture frame
    assert found(image) == [], what


def test_a_busy_picture_with_no_bubble_has_none():
    # type: () -> None
    rng = np.random.RandomState(4)
    noise = Image.fromarray(rng.randint(0, 256, (SIZE[1], SIZE[0], 3)).astype(np.uint8), "RGB")
    assert found(noise) == []
