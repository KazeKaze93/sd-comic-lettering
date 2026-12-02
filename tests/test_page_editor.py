"""Pages built in the editor: the layout tree, the view of each panel, the page as a session and
its export.

Run from the repository folder:  python -m pytest tests
"""
import io
import json
import os
import sys

import pytest
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from comic_lettering import page as pages, web  # noqa: E402
from comic_lettering.page import SpecError  # noqa: E402

TALL_LEFT = {"split": "rows", "sizes": [2, 1], "children": [
    {"split": "cols", "sizes": [1, 1], "children": [
        {"panel": "1"},
        {"split": "rows", "sizes": [1, 1], "children": [{"panel": "2"}, {"panel": "3"}]}]},
    {"panel": "4"}]}


def upload(color, size=(800, 1000), name="art.png"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    status, body = web.answer_upload(buffer.getvalue(), name)
    assert status == 200
    return body["session"]


# ---------------------------------------------------------------- layout tree

def test_one_panel_fills_the_page_inside_the_margin():
    assert pages.layout_rects({"panel": "1"}, [1600, 2100], 40, 30) == {"1": [40, 40, 1560, 2060]}


def test_rows_and_columns_fill_the_page_a_gutter_apart():
    rects = pages.layout_rects(TALL_LEFT, [1600, 2100], 40, 30)
    assert pages.check_layout(TALL_LEFT) == ["1", "2", "3", "4"]
    # the rows add up to the page: the last bottom is the bottom margin
    assert rects["4"][3] == 2060 and rects["1"][1] == 40
    assert rects["4"][1] - rects["1"][3] == 30
    # the tall panel spans both panels on its right
    assert rects["1"][1] == rects["2"][1] and rects["1"][3] == rects["3"][3]
    assert rects["3"][1] - rects["2"][3] == 30 and rects["2"][0] - rects["1"][2] == 30
    # weights: the upper row is twice the lower one
    upper, lower = rects["1"][3] - rects["1"][1], rects["4"][3] - rects["4"][1]
    assert abs(upper - 2 * lower) <= 1


@pytest.mark.parametrize("layout, message", [
    ({"split": "rows", "sizes": [1], "children": [{"panel": "1"}]}, "at least two"),
    ({"split": "diagonal", "sizes": [1, 1], "children": [{"panel": "1"}, {"panel": "2"}]}, "rows' or 'cols"),
    ({"split": "rows", "sizes": [1, 0], "children": [{"panel": "1"}, {"panel": "2"}]}, "above 0"),
    ({"split": "rows", "sizes": [1, 1], "children": [{"panel": "1"}, {"panel": "1"}]}, "used twice"),
])
def test_a_bad_layout_says_what_is_wrong(layout, message):
    with pytest.raises(SpecError, match=message):
        pages.layout_rects(layout, [1600, 2100], 40, 30)


def test_a_panel_too_small_is_refused():
    layout = {"split": "cols", "sizes": [1, 1000], "children": [{"panel": "1"}, {"panel": "2"}]}
    with pytest.raises(SpecError, match="too small"):
        pages.layout_rects(layout, [1600, 2100], 40, 30)


# ---------------------------------------------------------------- the view of a panel

def test_zoom_one_is_the_largest_crop_of_the_panels_shape():
    assert pages.view_crop((1000, 1000), (500, 250)) == [0.0, 250.0, 1000.0, 750.0]
    assert pages.view_crop((1000, 1000), (250, 500)) == [250.0, 0.0, 750.0, 1000.0]


def test_zoom_and_middle_pick_the_crop_and_it_stays_inside_the_image():
    crop = pages.view_crop((1000, 1000), (500, 500), {"zoom": 2, "cx": 300, "cy": 400})
    assert crop == [50.0, 150.0, 550.0, 650.0]
    # pushed past the corner: moved back inside
    assert pages.view_crop((1000, 1000), (500, 500), {"zoom": 4, "cx": 990, "cy": 5}) == [750.0, 0.0, 1000.0, 250.0]
    # below 1 is 1: the panel is always filled
    assert pages.view_crop((1000, 1000), (500, 500), {"zoom": 0.3}) == [0.0, 0.0, 1000.0, 1000.0]


def test_a_spec_crop_becomes_the_view_that_shows_it():
    view = pages.crop_view((1344, 1728), (700, 700), [230, 800, 800, 1336])
    used, _ = pages.fit_crop([230, 800, 800, 1336], (1344, 1728), (700, 700))
    again = pages.view_crop((1344, 1728), (700, 700), view)
    assert all(abs(a - b) < 0.5 for a, b in zip(again, used))


def test_compose_fills_framed_panels_and_reports_upscale():
    red = Image.new("RGB", (400, 400), (220, 20, 20))
    image, laid = pages.compose_panels([1000, 600], [
        {"id": "1", "rect": [20, 20, 490, 580], "image": red, "view": {"zoom": 1}},
        {"id": "2", "rect": [510, 20, 980, 580], "image": None, "view": {}},
    ], background="#ffffff", border=6)
    assert image.size == (1000, 600)
    assert image.getpixel((250, 300)) == (220, 20, 20)
    assert image.getpixel((22, 300)) == (0, 0, 0)  # the frame
    assert image.getpixel((700, 300)) == (255, 255, 255)  # empty: the paper
    first, second = laid
    assert first["upscale"] == pytest.approx(560 / 400.0, abs=0.01) and not first["warnings"]
    assert second["empty"] and second["crop"] is None
    _, laid = pages.compose_panels([1000, 600], [{"id": "1", "rect": [20, 20, 490, 580], "image": red, "view": {"zoom": 2}}])
    assert laid[0]["upscale"] > pages.UPSCALE_WARN and "upscale" in laid[0]["warnings"][0]


# ---------------------------------------------------------------- the page as a session

def test_a_page_is_a_session_rebuilt_in_place():
    art = upload((20, 120, 220))
    body = {"page": {"size": [1600, 2100], "margin": 40, "gutter": 30, "layout": TALL_LEFT,
                     "panels": {"1": {"session": art}, "4": {"session": art, "zoom": 1.2}}}}
    status, made = web.answer_page_compose(body)
    assert status == 200, made
    assert (made["width"], made["height"]) == (1600, 2100)
    assert [panel["id"] for panel in made["panels"]] == ["1", "2", "3", "4"]
    assert made["panels"][1]["empty"] and made["panels"][0]["source"] == art
    page_session = web.get_session(made["session"])
    assert page_session["image"].getpixel((300, 400)) == (20, 120, 220)
    # lettered like any image
    status, rendered = web.answer_render({"session": made["session"], "text": "", "caption": "HELLO", "settings": {}})
    assert status == 200 and not rendered["empty"]
    # a change of the layout keeps the session, and the lettering is drawn again on the new page
    body["session"] = made["session"]
    body["page"]["gutter"] = 60
    status, again = web.answer_page_compose(body)
    assert status == 200 and again["session"] == made["session"] and again["revision"] == made["revision"] + 1
    assert web.get_session(made["session"])["result"] is None


def test_the_images_of_a_page_are_not_forgotten():
    art = upload((200, 200, 0))
    status, made = web.answer_page_compose({"page": {"layout": {"panel": "1"}, "panels": {"1": {"session": art}}}})
    assert status == 200
    for index in range(web.MAX_SESSIONS + 3):
        upload((index, index, index), (64, 64))
    assert web.get_session(art) is not None and web.get_session(made["session"]) is not None


def test_a_bad_layout_is_a_400_with_the_reason():
    status, body = web.answer_page_compose({"page": {"layout": {"split": "rows", "sizes": [1], "children": [{"panel": "1"}]}}})
    assert status == 400 and "at least two" in body["error"]


def test_export_writes_the_page_and_debug_only_when_asked(tmp_path):
    art = upload((90, 160, 60), name="hero shot.png")
    _, made = web.answer_page_compose({"page": {"size": [800, 1000], "layout": {
        "split": "cols", "sizes": [1, 1], "children": [{"panel": "1"}, {"panel": "2"}]},
        "panels": {"1": {"session": art, "zoom": 3}}}})
    status, out = web.answer_page_export({"session": made["session"], "project": "My book!", "number": 3}, str(tmp_path))
    assert status == 200, out
    folder = tmp_path / "comic-pages" / "My_book"
    assert out["path"] == os.path.normpath(str(folder / "page_03.png")) and not out["replaced"]
    assert Image.open(out["path"]).size == (800, 1000)
    assert not (folder / "_debug").exists()
    assert any("empty" in note for note in out["warnings"]) and any("upscale" in note for note in out["warnings"])
    status, out = web.answer_page_export({"session": made["session"], "project": "My book!", "number": 3, "debug": True},
                                         str(tmp_path))
    assert status == 200 and out["replaced"]
    names = sorted(os.listdir(str(folder / "_debug")))
    assert names == ["page_03.report.json", "page_03_grid.png", "page_03_hero_shot_crops.png"]
    report = json.loads((folder / "_debug" / "page_03.report.json").read_text(encoding="utf-8"))
    assert [panel["id"] for panel in report["panels"]] == ["1", "2"] and report["panels"][1]["empty"]


def test_panels_are_numbered_as_a_reader_reads_them(tmp_path):
    # Two columns cut in two each: the tree lists the left column first, a reader the top row first.
    layout = {"split": "cols", "sizes": [1, 1], "children": [
        {"split": "rows", "sizes": [1, 1], "children": [{"panel": "a"}, {"panel": "b"}]},
        {"split": "rows", "sizes": [2, 1], "children": [{"panel": "c"}, {"panel": "d"}]}]}
    rects = pages.layout_rects(layout, [1600, 2100], 40, 30)
    assert pages.check_layout(layout) == ["a", "b", "c", "d"]
    assert pages.reading_order(rects, 30) == ["a", "c", "b", "d"]
    art = upload((10, 200, 10), (300, 300))
    status, made = web.answer_page_compose({"page": {"layout": layout, "panels": {"d": {"session": art, "zoom": 2}}}})
    assert status == 200
    assert [(p["id"], p["number"]) for p in made["panels"]] == [("a", 1), ("c", 2), ("b", 3), ("d", 4)]
    assert made["warnings"] and made["warnings"][0].startswith("panel 4: upscale")
    status, out = web.answer_page_export({"session": made["session"], "number": 1, "debug": True}, str(tmp_path))
    assert "panel 1 is empty" in out["warnings"]
    report = json.loads(open(out["files"][-1], encoding="utf-8").read())
    assert [p["number"] for p in report["panels"]] == [1, 2, 3, 4] and report["panels"][3]["id"] == "d"


def test_only_a_page_is_exported():
    art = upload((1, 2, 3))
    assert web.answer_page_export({"session": art}, ".")[0] == 400
    assert web.answer_page_export({"session": "nope"}, ".")[0] == 404
