"""Letters that touch a bubble's outline belong to the bubble: they are erased and leave room for text.

Run from the repository folder:  python -m pytest tests
"""
import math
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering import letter  # noqa: E402
from comic_lettering.detect import detect_bubbles  # noqa: E402

SIZE = (600, 500)
GROUND = (150, 120, 100)
INK = (20, 20, 20)
PAPER = (240, 240, 236)


def shout(letter_on_edge=True):
    # type: (bool) -> Image.Image
    """A jagged bubble with a thick letter bar that runs into its outline."""
    image = Image.new("RGB", SIZE, GROUND)
    pen = ImageDraw.Draw(image)
    cx, cy, a, b = 300, 240, 190, 150
    points = []
    for step in range(56):
        angle = math.pi * step / 28.0
        reach = 1.0 if step % 2 == 0 else 0.86
        points.append((cx + a * reach * math.cos(angle), cy + b * reach * math.sin(angle)))
    pen.polygon(points, fill=PAPER, outline=INK)
    pen.line(points + points[:1], fill=INK, width=5)
    # Letters drawn by the model: a thick bar that reaches the outline on the left, and two in the middle.
    pen.rectangle((cx - a - 3 if letter_on_edge else cx - 120, cy - 60, cx - 60, cy - 30), fill=INK)
    pen.rectangle((cx - 20, cy - 60, cx + 10, cy + 40), fill=INK)
    pen.rectangle((cx + 40, cy - 60, cx + 70, cy + 40), fill=INK)
    return image


def test_a_letter_that_touches_the_outline_is_taken_into_the_bubble():
    # type: () -> None
    bubbles = detect_bubbles(np.asarray(shout()))
    assert len(bubbles) == 1
    bubble = bubbles[0]
    x0, y0, x1, y1 = bubble.bbox()
    bar = (150, 195)  # a point on the bar that touches the outline
    inside = bubble.filled[bar[1] - bubble.y0, bar[0] - bubble.x0]
    assert inside, "the bar is part of the bubble now"


def test_it_is_erased_and_the_outline_stays():
    # type: () -> None
    shown = np.asarray(letter(shout(), "HEY")[0]).astype(int)
    bar = shown[185:205, 140:220]
    assert (np.abs(bar - np.array(INK)).sum(axis=2) < 60).mean() < 0.05, "the bar is gone"
    # the outline far from the bar is still there: the rightmost spike
    right = shown[230:250, 480:500]
    assert (np.abs(right - np.array(INK)).sum(axis=2) < 80).any(), "the outline is kept"
    # and the area outside the bubble is untouched
    assert np.array_equal(shown[5:40, 5:40], np.asarray(shout()).astype(int)[5:40, 5:40])


def dark_bubble():
    # type: () -> Image.Image
    """A black bubble with a white line on a gray ground, a light letter bar that runs into the line."""
    image = Image.new("RGB", SIZE, (120, 120, 125))
    pen = ImageDraw.Draw(image)
    pen.ellipse((110, 90, 490, 390), fill=(4, 4, 4), outline=(250, 250, 250), width=6)
    pen.rectangle((104, 220, 260, 250), fill=(245, 245, 245))  # into the line on the left
    pen.rectangle((300, 180, 330, 300), fill=(245, 245, 245))
    return image


def test_a_light_letter_at_the_edge_of_a_dark_bubble_is_erased():
    # type: () -> None
    bubbles = detect_bubbles(np.asarray(dark_bubble()))
    assert len(bubbles) == 1 and bubbles[0].dark
    shown = np.asarray(letter(dark_bubble(), "HEY")[0]).astype(int)
    bar = shown[225:245, 125:200]
    assert (bar.sum(axis=2) > 600).mean() < 0.05, "the bar is gone"
    assert (shown[235, 100:112].sum(axis=1) > 600).any(), "the white line on the left is kept"
