"""A shock halo, ghost copies, an x-ray window, a glow behind sound effects and a hatched heart.

Run from the repository folder:  python -m pytest tests
"""
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering import EXTRAS, Style, arrange, draw, letter, web  # noqa: E402
from comic_lettering.core import CENSOR_LOOKS, LOOKS, _regions  # noqa: E402
from comic_lettering.render import SYMBOLS, symbol_tile  # noqa: E402

SIZE = (440, 360)
SKY = (226, 210, 196)
SQUARE = [[150, 110], [290, 110], [290, 250], [150, 250]]


def art():
    # type: () -> Image.Image
    image = Image.new("RGB", SIZE, SKY)
    pen = ImageDraw.Draw(image)
    pen.ellipse((150, 90, 290, 250), fill=(240, 190, 160), outline=(40, 30, 30), width=4)
    pen.rectangle((60, 270, 200, 330), fill=(120, 150, 200))
    for x in range(160, 280, 12):  # something to tell apart inside a window
        pen.line((x, 100, x + 30, 240), fill=(30 + x % 200, 60, 90), width=3)
    return image


def render(regions, **more):
    # type: (list, **object) -> np.ndarray
    image = art()
    return np.asarray(draw(image, arrange(image, regions=regions, **more))).astype(int)


def test_the_new_looks_are_choices():
    # type: () -> None
    assert "halo" in LOOKS["lines"] and "xray" in LOOKS["frame"] and "ghost" in CENSOR_LOOKS
    assert _regions([{"id": "a", "kind": "lines", "look": "halo", "shapes": [{"type": "polygon", "points": SQUARE}]}])[0]["look"] == "halo"
    assert "hatched hearts" in EXTRAS
    assert web.merge_values({"sfx_glow": 3, "sfx_glow_color": "#ff3a8c"}) == dict(web.merge_values({}), sfx_glow=1.0, sfx_glow_color="#ff3a8c")


def test_a_halo_stands_outside_the_outline_and_is_the_same_every_time():
    # type: () -> None
    regions = [{"id": "h", "kind": "lines", "look": "halo", "shapes": [{"type": "polygon", "points": SQUARE}]}]
    shown = render(regions)
    plain = np.asarray(art()).astype(int)
    changed = np.abs(shown - plain).sum(axis=2) > 60
    assert changed.sum() > 400
    ys, xs = np.nonzero(changed)
    inside = (xs > 154) & (xs < 286) & (ys > 114) & (ys < 246)
    assert inside.mean() < 0.02, "the spikes stand outside the drawn outline"
    assert xs.min() < 150 and xs.max() > 290 and ys.min() < 110 and ys.max() > 250, "on every side"
    assert np.array_equal(shown, render(regions)), "the same every time"
    assert not np.array_equal(shown, render(regions, style=Style(seed=7))), "and different with another seed"
    longer = render([dict(regions[0], scale=2.0)])
    assert np.abs(longer - plain).sum(axis=2).astype(bool).sum() > changed.sum(), "a larger strength gives longer spikes"


def test_a_halo_along_a_stroke_has_spikes_on_both_sides():
    # type: () -> None
    path = [[100 + 8 * t, 180] for t in range(30)]
    shown = render([{"id": "h", "kind": "lines", "look": "halo", "shapes": [{"type": "stroke", "points": path, "width": 20}]}])
    changed = np.abs(shown - np.asarray(art()).astype(int)).sum(axis=2) > 60
    ys, _ = np.nonzero(changed[:, 100:340])
    assert ys.min() < 165 and ys.max() > 195


def test_ghost_copies_trail_behind_the_area_and_leave_it_sharp():
    # type: () -> None
    plain = np.asarray(art()).astype(int)
    box = [[60, 270], [200, 270], [200, 330], [60, 330]]
    right = render([{"id": "g", "kind": "censor", "look": "ghost", "rotation": 0, "scale": 2, "shapes": [{"type": "polygon", "points": box}]}])
    changed = np.abs(right - plain).sum(axis=2) > 12
    ys, xs = np.nonzero(changed)
    assert xs.min() >= 195 and xs.max() > 215, "the copies are to the right"
    assert np.array_equal(right[285:315, 70:190], plain[285:315, 70:190]), "the area itself is untouched"
    down = render([{"id": "g", "kind": "censor", "look": "ghost", "rotation": 90, "scale": 2, "shapes": [{"type": "polygon", "points": box}]}])
    ys, xs = np.nonzero(np.abs(down - plain).sum(axis=2) > 12)
    assert ys.min() >= 325 and ys.max() > 335, "and below with a turn of 90"
    near = np.abs(right[300, 201:240] - plain[300, 201:240]).sum(axis=1)
    assert near[0] > near[-1] or near[-1] == 0, "each copy is weaker than the one before"


def test_an_xray_window_turns_what_is_under_it_into_a_blue_negative():
    # type: () -> None
    plain = np.asarray(art()).astype(int)
    shown = render([{"id": "x", "kind": "frame", "look": "xray", "shapes": [{"type": "polygon", "points": SQUARE}]}])
    window = shown[125:235, 165:275]
    assert (np.abs(window - plain[125:235, 165:275]).sum(axis=2) > 80).mean() > 0.8
    assert window[..., 2].mean() > window[..., 0].mean() + 20, "blue"
    assert window.reshape(-1, 3).std(axis=0).max() > 15, "the picture is still there: a negative, not a flat fill"
    assert np.array_equal(shown[:80, :], plain[:80, :]), "outside is untouched"
    edge = shown[110, 200]
    assert edge.min() > 180, "a light border"
    green = render([{"id": "x", "kind": "frame", "look": "xray", "color": "#40ff80", "shapes": [{"type": "polygon", "points": SQUARE}]}])[125:235, 165:275]
    assert green[..., 1].mean() > green[..., 2].mean(), "a tint of your own"


def test_the_glow_behind_a_sound_effect_has_the_color_asked_for():
    # type: () -> None
    base = Style(sfx_colors="custom", sfx_color="#ffffff")
    plain = np.asarray(letter(art(), sfx="DOKI!", placement="center", style=base)[0]).astype(int)
    glowing = Style(sfx_colors="custom", sfx_color="#ffffff", sfx_glow=0.9, sfx_glow_color="#ff3a8c")
    shown = np.asarray(letter(art(), sfx="DOKI!", placement="center", style=glowing)[0]).astype(int)
    changed = np.abs(shown - plain).sum(axis=2) > 30
    assert changed.sum() > 500
    pink = shown[changed]
    assert (pink[:, 0] > pink[:, 1] + 40).mean() > 0.5, "pink"
    same = np.asarray(letter(art(), sfx="DOKI!", placement="center", style=Style(sfx_colors="custom", sfx_color="#ffffff", sfx_glow=0.0))[0]).astype(int)
    assert np.array_equal(same, plain), "none by default"
    more = np.asarray(letter(art(), sfx="DOKI!", placement="center", style=Style(sfx_colors="custom", sfx_color="#ffffff", sfx_glow=0.2,
                                                                                 sfx_glow_color="#ff3a8c"))[0]).astype(int)
    assert np.abs(shown - plain).sum() > np.abs(more - plain).sum(), "stronger with a larger number"
    auto = np.asarray(letter(art(), sfx="DOKI!", placement="center", style=Style(sfx_colors="custom", sfx_color="#ffcc00", sfx_glow=0.9))[0]).astype(int)
    assert auto[..., 0].max() > 0 and not np.array_equal(auto, np.asarray(letter(art(), sfx="DOKI!", placement="center",
                                                                                  style=Style(sfx_colors="custom", sfx_color="#ffcc00"))[0]).astype(int))


def test_the_hatched_heart_is_a_heart_with_lines_across_it():
    # type: () -> None
    assert SYMBOLS[u"\U0001F493"] == "heart_hatch"
    hatched = np.asarray(symbol_tile("heart_hatch", 96)) > 128
    hollow = np.asarray(symbol_tile("heart_line", 96)) > 128
    plain = np.asarray(symbol_tile("heart", 96)) > 128
    assert hollow.sum() < hatched.sum() < plain.sum(), "more than an outline, less than a full heart"
    middle = hatched[40:60, 30:66]
    assert 0.3 < middle.mean() < 0.9 and not middle.all(), "lines with gaps between them"
    shown = np.asarray(letter(art(), caption=u"\U0001F493", placement="center", style=Style(free_size=12))[0]).astype(int)
    assert (np.abs(shown - np.asarray(art()).astype(int)).sum(axis=2) > 60).sum() > 300


def test_an_xray_window_on_a_flat_area_is_tinted_not_blown_out():
    # type: () -> None
    flat = Image.new("RGB", SIZE, (240, 190, 160))
    shown = np.asarray(draw(flat, arrange(flat, regions=[{"id": "x", "kind": "frame", "look": "xray",
                                                          "shapes": [{"type": "polygon", "points": SQUARE}]}]))).astype(int)
    inside = shown[130:230, 170:270].reshape(-1, 3).mean(axis=0)
    assert np.abs(inside - np.array((70, 175, 255))).max() < 40, inside  # the tint itself: neither near white nor near black
