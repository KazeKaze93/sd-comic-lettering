"""Phone-message balloons, a soft patch behind a thought, and wavy tremor lines along a stroke.

Run from the repository folder:  python -m pytest tests
"""
import math
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering import BUBBLE_SHAPES, BUBBLE_THEMES, Style, arrange, draw, letter, web  # noqa: E402
from comic_lettering.core import _regions  # noqa: E402
from comic_lettering.fonts import list_fonts, missing_glyphs  # noqa: E402
from comic_lettering.painting import LINES_LOOKS  # noqa: E402

SIZE = (440, 360)
SKY = (226, 210, 196)
GRAY_BODY = (229, 229, 234)
BLUE_BODY = (45, 156, 255)
MIN_PIXELS = 40


def base():
    # type: () -> Image.Image
    return Image.new("RGB", SIZE, SKY)


def message(theme, tail, text="hey mom!\nlook at this", **more):
    # type: (str, str, str, **object) -> np.ndarray
    style = Style(caption_bubble="message", caption_bubble_theme=theme, caption_tail=tail, free_size=6.5, font="PT Sans", caption_font="PT Sans",
                  caption_colors="custom", text_color="#111111" if theme == "gray" else "#ffffff", stroke_width=0.0, shadow=0.0, **more)
    return np.asarray(letter(base(), caption=text, placement="center", style=style)[0]).astype(int)


def count(picture, color, reach=10):
    # type: (np.ndarray, tuple, int) -> int
    return int((np.abs(picture - np.array(color)).sum(axis=2) < reach).sum())


def columns(picture, color):
    # type: (np.ndarray, tuple) -> tuple
    xs = np.nonzero((np.abs(picture - np.array(color)).sum(axis=2) < 10).any(axis=0))[0]
    return int(xs.min()), int(xs.max())


def test_the_new_shapes_themes_and_font_are_choices():
    # type: () -> None
    assert {"message", "soft"} <= set(BUBBLE_SHAPES) and {"gray", "blue"} <= set(BUBBLE_THEMES)
    assert "tremor" in LINES_LOOKS
    values = web.merge_values({"caption_bubble": "message", "caption_bubble_theme": "blue"})
    assert values["caption_bubble"] == "message" and values["caption_bubble_theme"] == "blue"
    assert "PT Sans" in list_fonts() and missing_glyphs("PT Sans", u"hey mom! Привет") == ""


def test_gray_and_blue_messages_have_the_fills_of_a_phone_and_no_outline():
    # type: () -> None
    gray, blue = message("gray", "down-left"), message("blue", "down-right")
    assert count(gray, GRAY_BODY) > 3000 and count(blue, BLUE_BODY) > 3000
    assert count(gray, (17, 17, 17), 40) > MIN_PIXELS, "dark letters on gray"
    assert count(blue, (255, 255, 255), 40) > MIN_PIXELS, "light letters on blue"
    dark = np.abs(gray - np.array((15, 15, 15))).sum(axis=2) < 40
    assert not dark[gray.sum(axis=2) > 0].all()
    # No dark outline round the gray bubble: no pixel of the outline's color touches the body's edge.
    body = np.abs(gray - np.array(GRAY_BODY)).sum(axis=2) < 10
    edge = np.zeros_like(body)
    edge[1:-1, 1:-1] = ~body[1:-1, 1:-1] & (body[:-2, 1:-1] | body[2:, 1:-1] | body[1:-1, :-2] | body[1:-1, 2:])
    assert (gray[edge].sum(axis=1) < 150).sum() < 0.02 * edge.sum()


def test_the_hook_of_a_message_is_on_the_side_it_is_asked_for():
    # type: () -> None
    def foot(picture):
        # Where the lowest rows of the bubble stand, against the middle of the bubble: the hook hangs below the rest.
        body = np.abs(picture - np.array(GRAY_BODY)).sum(axis=2) < 10
        ys, xs = np.nonzero(body)
        lowest = xs[ys >= ys.max() - 2]
        return float(lowest.mean() - (xs.min() + xs.max()) / 2.0), int(ys.max())
    left, right, none = foot(message("gray", "down-left")), foot(message("gray", "down-right")), foot(message("gray", "none"))
    assert left[0] < -10 < 10 < right[0], "the hook is on the side it is asked for"
    assert abs(none[0]) < 10 or none[0] != left[0]
    assert columns(message("gray", "none"), GRAY_BODY) != columns(message("gray", "down-left"), GRAY_BODY)


def test_a_soft_patch_has_no_outline_and_fades_out():
    # type: () -> None
    style = Style(caption_bubble="soft", caption_bubble_color="#9a9a9a", caption_colors="custom", text_color="#111111", font="PT Sans", caption_font="PT Sans",
                  stroke_width=0.0, shadow=0.0, free_size=6)
    shown = np.asarray(letter(base(), caption="OH DEAR...\nHE'S HAVING TROUBLE", placement="center", style=style)[0]).astype(int)
    sky = np.array(SKY)
    changed = np.abs(shown - sky).sum(axis=2)
    assert (changed > 20).sum() > 5000
    row = changed[SIZE[1] // 2]
    reached = np.nonzero(row > 8)[0]
    edge = row[reached.min():reached.min() + int(0.2 * (reached.max() - reached.min()))]  # the left fifth: no letter there
    assert np.abs(np.diff(edge)).max() < 25 and edge.max() > edge[0] + 10, "no hard edge: the patch fades in"


def test_region_fills_gray_blue_and_soft():
    # type: () -> None
    square = [[100, 80], [340, 80], [340, 220], [100, 220]]
    for fill, body in (("gray", GRAY_BODY), ("blue", BLUE_BODY)):
        regions = [{"id": "a", "kind": "text", "fill": fill, "text": "hey mom!", "shapes": [{"type": "polygon", "points": square}]}]
        assert _regions(regions)[0]["fill"] == fill
        shown = np.asarray(draw(base(), arrange(base(), regions=regions))).astype(int)
        assert count(shown, body) > 15000, fill
    soft = [{"id": "a", "kind": "text", "fill": "soft", "text": "hey mom!", "shapes": [{"type": "polygon", "points": square}]}]
    assert _regions(soft)[0]["fill"] == "soft"
    shown = np.asarray(draw(base(), arrange(base(), regions=soft))).astype(int)
    assert np.abs(shown - np.array(SKY)).sum(axis=2)[150, 220] > 20
    assert _regions([dict(soft[0], fill="sparkly")])[0]["fill"] == "none"


def test_tremor_lines_run_beside_a_stroke_and_not_on_it():
    # type: () -> None
    path = [[100 + 12 * t, 60 + 14 * t] for t in range(21)]
    stroke = [{"id": "t", "kind": "lines", "look": "tremor", "shapes": [{"type": "stroke", "points": path, "width": 26}]}]
    scene = arrange(base(), regions=stroke)
    assert scene["info"]["decorated"] == 1 and not scene["empty"]
    shown = np.asarray(draw(base(), scene)).astype(int)
    ink = np.abs(shown - np.array(SKY)).sum(axis=2) > 60
    assert ink.sum() > MIN_PIXELS
    ys, xs = np.nonzero(ink)
    # every wavy line is near the path: within a brush width and a half of some point of it
    points = np.array(path, dtype=float)
    near = np.array([np.min(np.hypot(points[:, 0] - x, points[:, 1] - y)) for x, y in zip(xs[::7], ys[::7])])
    assert near.max() < 26 * 1.5 + 12
    assert (near > 5).mean() > 0.8, "the lines stand beside the stroke, not along its middle"
    again = np.asarray(draw(base(), arrange(base(), regions=stroke))).astype(int)
    assert np.array_equal(shown, again), "the same every time"
    other = np.asarray(draw(base(), arrange(base(), regions=stroke, style=Style(seed=5)))).astype(int)
    assert not np.array_equal(shown, other), "and different with another seed"


def test_tremor_along_a_polygon_follows_its_outline():
    # type: () -> None
    box = [[120, 100], [320, 100], [320, 260], [120, 260]]
    regions = [{"id": "t", "kind": "lines", "look": "tremor", "color": "#6a4a3a", "shapes": [{"type": "polygon", "points": box}]}]
    shown = np.asarray(draw(base(), arrange(base(), regions=regions))).astype(int)
    assert (np.abs(shown - np.array(SKY)).sum(axis=2) > 60).sum() > MIN_PIXELS
    assert math.isfinite(float(shown.sum()))
