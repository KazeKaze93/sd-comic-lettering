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


# ---------------------------------------------------------------- images put aside for a page

def upload_tray(color, size=(64, 64)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    status, body = web.answer_upload(buffer.getvalue(), "tray.png", tray=True)
    assert status == 200
    return body["session"]


def test_tray_images_outlive_other_uploads_up_to_their_own_limit():
    first = upload_tray((1, 1, 1))
    for index in range(web.MAX_SESSIONS + 4):
        upload((index, 0, 0), (32, 32))
    assert web.get_session(first) is not None
    trays = [upload_tray((index, 9, 9)) for index in range(web.MAX_TRAY)]
    assert web.get_session(first) is None  # the oldest went once there were more than MAX_TRAY
    assert all(web.get_session(key) is not None for key in trays)


def test_compose_keeps_the_tray_and_says_which_images_are_gone():
    plain = upload((5, 5, 5), (32, 32))
    status, made = web.answer_page_compose({"page": {"layout": {"panel": "1"}}, "keep": [plain, "nope"]})
    assert status == 200 and made["gone"] == ["nope"]
    assert web.get_session(plain).get("tray")


def write_png(path, color, size=(40, 30)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(str(path))
    return path


def test_recent_outputs_newest_first_from_every_image_folder(tmp_path):
    import os as _os
    import time as _time
    outputs, desktop = tmp_path / "outputs", tmp_path / "desktop"
    old = write_png(outputs / "txt2img-images" / "2026-12-01" / "old.png", (1, 2, 3))
    new = write_png(desktop / "new.jpg", (4, 5, 6))
    deep = write_png(desktop / "a" / "b" / "c" / "d" / "deep.png", (4, 5, 6))
    write_png(outputs / "comic-pages" / "book" / "page_01.png", (7, 8, 9))
    (desktop / "notes.txt").write_text("not an image")
    now = _time.time()
    _os.utime(str(old), (now - 100, now - 100))
    _os.utime(str(new), (now, now))
    # a folder given twice, and one inside another, are looked through once
    listed = web.recent_outputs([str(outputs), str(desktop), str(desktop), str(outputs / "txt2img-images"), ""])
    assert [entry["path"] for entry in listed] == [str(new), str(old)]  # not the comic pages, not 4 folders down
    assert listed[1]["folder"] == "2026-12-01" and listed[1]["name"] == "old.png"
    assert str(deep) not in [entry["path"] for entry in listed]
    assert web.recent_outputs([str(tmp_path / "missing")]) == []


def test_an_output_opens_as_a_tray_image_and_nothing_outside_the_folders_does(tmp_path):
    folder = tmp_path / "outputs"
    inside = write_png(folder / "txt2img-images" / "a.png", (10, 20, 30), (50, 70))
    outside = write_png(tmp_path / "outside.png", (0, 0, 0))
    status, body = web.answer_page_open({"path": str(inside)}, [str(folder)])
    assert status == 200 and (body["width"], body["height"]) == (50, 70) and body["path"].endswith("/txt2img-images/a.png")
    session = web.get_session(body["session"])
    assert session["tray"] and session["name"] == "a.png"
    climbing = str(folder / "txt2img-images" / ".." / ".." / "outside.png")
    for bad in (str(outside), climbing, str(folder / "none.png"), ""):
        assert web.answer_page_open({"path": bad}, [str(folder)])[0] == 404
    thumb = web.output_thumb([str(folder)], str(inside))
    assert max(Image.open(io.BytesIO(thumb)).size) <= web.THUMB
    assert web.output_thumb([str(folder)], str(outside)) is None
    assert Image.open(io.BytesIO(web.session_thumb(session))).format == "JPEG"


# ---------------------------------------------------------------- text on a page

from comic_lettering import Style, arrange, draw  # noqa: E402

PANELS = [[20, 20, 780, 480], [20, 510, 380, 980], [410, 510, 780, 980]]


def blue_page():
    image = Image.new("RGB", (800, 1000), (255, 255, 255))
    for rect in PANELS:
        image.paste((120, 160, 200), tuple(rect))
    return image


def box_region(ident, kind, box, text, **extra):
    x0, y0, x1, y1 = box
    region = {"id": ident, "kind": kind, "text": text, "fill": "none",
              "shapes": [{"type": "polygon", "points": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}]}
    region.update(extra)
    return region


def test_text_on_a_page_stays_inside_its_panel():
    page = blue_page()
    # a bubble whose body is in panel 1 but reaches across the gutter into panel 3
    bubble = box_region("b", "text", (300, 340, 560, 600), "Across the gutter", fill="light")
    scene = arrange(page, "", style=Style(), regions=[bubble], panels=PANELS)
    out = draw(page, scene)
    assert out.getpixel((450, 495)) == (255, 255, 255)        # the gutter stays paper
    assert out.getpixel((450, 600)) == (120, 160, 200)        # panel 3 below is untouched
    assert out.getpixel((420, 470)) != (120, 160, 200)        # panel 1 has the bubble
    # without panels the same bubble paints over the gutter, as before
    plain = draw(page, arrange(page, "", style=Style(), regions=[bubble]))
    assert plain.getpixel((450, 495)) != (255, 255, 255)


def test_a_template_bubble_belongs_to_the_panel_of_its_body():
    page = blue_page()
    # body in panel 2, a long tail polygon reaching up into panel 1
    bubble = box_region("b", "text", (60, 700, 300, 860), "Hi", fill="light",
                        template={"shape": "oval", "tail": "up", "box": [60, 700, 300, 860]})
    bubble["shapes"].append({"type": "polygon", "points": [[150, 700], [170, 300], [190, 700]]})
    out = draw(page, arrange(page, "", style=Style(), regions=[bubble], panels=PANELS))
    assert out.getpixel((170, 780)) != (120, 160, 200)    # the body is drawn
    assert out.getpixel((170, 420)) == (120, 160, 200)    # the tail stops at panel 2's edge


def test_the_caption_is_placed_inside_a_panel():
    page = blue_page()
    for placement in ("top-right", "auto", "bottom-left"):
        box = arrange(page, "", caption="TUESDAY, 4 P.M.", placement=placement, style=Style(), panels=PANELS)["items"][0]["box"]
        middle = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
        assert 20 <= middle[0] <= 780 and 20 <= middle[1] <= 480, (placement, box)
    # the size is a share of the page's height, as on a whole image
    on_page = arrange(page, "", caption="TUESDAY", placement="top-left", style=Style(), panels=PANELS)["items"][0]["size"]
    whole = arrange(page, "", caption="TUESDAY", placement="top-left", style=Style())["items"][0]["size"]
    assert abs(on_page - whole) <= 2, (on_page, whole)
    pinned = arrange(page, "", caption="LATER", style=Style(), panels=PANELS, pins={"caption": {"cx": 600, "cy": 700}})
    assert (pinned["items"][0]["cx"], pinned["items"][0]["cy"]) == (600.0, 700.0)


def test_effects_keep_off_the_gutters():
    page = blue_page()
    scene = arrange(page, "", sfx="BOOM\nTHUD\nCRASH", style=Style(), panels=PANELS)
    for item in scene["items"]:
        x0, y0 = item["x"], item["y"]
        x1, y1 = x0 + item["nominal"][0], y0 + item["nominal"][1]
        assert any(r[0] <= x0 and r[1] <= y0 and x1 <= r[2] and y1 <= r[3] for r in PANELS), (x0, y0, x1, y1)


def test_voice_and_card_regions_fill_their_boxes():
    page = blue_page()
    voice = box_region("v", "voice", (40, 40, 400, 140), "Name and race?")
    card = box_region("c", "card", (430, 530, 770, 900), "GUILD FORM\nName: Vyra\nClass: Ranger")
    scene = arrange(page, "", style=Style(), regions=[voice, card], panels=PANELS)
    boxes = [item for item in scene["items"] if item["kind"] == "box"]
    assert [item["box_kind"] for item in boxes] == ["voice", "card"]
    for item, (x0, y0, x1, y1) in zip(boxes, ((40, 40, 400, 140), (430, 530, 770, 900))):
        sprite = pages.box_sprite(item["box_kind"], item["text"], item["width"], item["height"], item["size"])
        assert sprite.width <= x1 - x0 + 2 and sprite.height <= y1 - y0 + 2
        # as large as fits: one step larger does not
        bigger = pages.box_sprite(item["box_kind"], item["text"], item["width"], item["height"], item["size"] + 1)
        assert bigger.width > x1 - x0 + 1 or bigger.height > y1 - y0 + 1
    out = draw(page, scene)
    assert pages.VOICE_FILL in [out.getpixel((x, 90)) for x in range(40, 400, 4)]


def test_card_text_is_a_header_and_fields():
    assert pages.card_parts("FORM\nName: Vyra\nNotes\n  \nAge:   ") == (
        "FORM", [{"label": "Name", "value": "Vyra"}, {"label": "Notes", "value": ""}, {"label": "Age", "value": ""}])
    assert pages.card_parts("") == ("", [])
    assert pages.box_sprite("card", "JUST A HEADER", 300, 120, 20).width <= 300


def test_auto_place_moves_only_auto_areas_inside_their_panel():
    art = upload((90, 120, 160), (800, 1000))
    layout = {"split": "rows", "sizes": [1, 1], "children": [{"panel": "1"}, {"panel": "2"}]}
    status, made = web.answer_page_compose({"page": {"size": [800, 1000], "layout": layout,
                                                     "panels": {"1": {"session": art}, "2": {"session": art}}}})
    assert status == 200
    top, bottom = [entry["rect"] for entry in made["panels"]]
    manual = box_region("m", "voice", (top[0] + 20, top[1] + 20, top[0] + 300, top[1] + 100), "Placed by hand")
    bubble = box_region("b", "text", (300, 200, 400, 260), "Placed by the engine, please", fill="light", auto=True,
                        template={"shape": "oval", "tail": "down", "box": [300, 200, 400, 260], "tip": [400, 400]})
    card = box_region("c", "card", (100, 700, 300, 800), "FORM\nName: X", auto=True)
    empty = box_region("e", "voice", (500, 700, 600, 760), "", auto=True)
    regions = [manual, bubble, card, empty]
    status, result = web.answer_page_place({"session": made["session"], "regions": regions})
    assert status == 200, result
    assert set(result["placed"]) == {"b", "c"}  # not the one placed by hand, not the empty one
    for ident, rect in (("b", top), ("c", bottom)):
        x0, y0, x1, y1 = result["placed"][ident]
        assert rect[0] <= x0 and rect[1] <= y0 and x1 <= rect[2] and y1 <= rect[3], (ident, result["placed"][ident], rect)
    # the bubble keeps off the voice box placed by hand
    bx0, by0, bx1, by1 = result["placed"]["b"]
    assert bx1 <= top[0] + 20 or bx0 >= top[0] + 300 or by1 <= top[1] + 20 or by0 >= top[1] + 100
    # only the panel asked for
    status, result = web.answer_page_place({"session": made["session"], "regions": regions, "panels": ["2"]})
    assert set(result["placed"]) == {"c"}


def test_a_tip_outside_the_panel_is_an_offscreen_speaker():
    rect = [0, 0, 100, 100]
    tail = lambda tip: web._tail_of({"template": {"tip": tip}}, rect)
    assert tail([50, 50]) == [50.0, 50.0]
    assert tail([50, -30]) == "offscreen-up"
    assert tail([180, 90]) == "offscreen-right"
    assert tail([50, 140]) == "offscreen-down"
    assert web._tail_of({"template": {}}, rect) is None


# ---------------------------------------------------------------- pages saved and specs opened

TALL_RIGHT_SPEC = """# a tall panel on the right, a row under all
PAGE 7
size: 1600x2100
margin: 40
gutter: 30
font: Bangers

ROW h=760
  PANEL 1 w=2
  PANEL 2 w=3 rows=2
ROW h=700
  PANEL 3 w=2
ROW h=470
  PANEL 4

--- PANEL 1 ---
src: art.png
crop: 0,0,400,300
caption: THE NEXT DAY.   @ top-left
bubble: Hello there.   @ top-right   tail: 200,150
keep: 100,100,200,200

--- PANEL 2 ---
src: art.png
crop: 300,0,800,1000
voice: Who is it?
bubble: Me.   tail: offscreen-up

--- PANEL 3 ---
src: other.png
crop: 0,0,300,300
sfx: KNOCK

--- PANEL 4 ---
src: art.png
crop: 0,600,800,900
card: FORM No. 7
  NAME: Vyra
  CLASS: Ranger
"""


def spec_folder(tmp_path):
    folder = tmp_path / "book" / "specs"
    folder.mkdir(parents=True)
    Image.new("RGB", (800, 1000), (200, 120, 60)).save(str(tmp_path / "book" / "art.png"))
    Image.new("RGB", (300, 300), (60, 120, 200)).save(str(tmp_path / "book" / "other.png"))
    (folder / "page_07_test.txt").write_text(TALL_RIGHT_SPEC, encoding="utf-8")
    (folder / "broken.txt").write_text("PAGE 1\nsize: 10x10\n", encoding="utf-8")
    (folder / "notes.md").write_text("not a spec", encoding="utf-8")
    return folder


def test_a_grid_with_spans_becomes_the_same_tree_of_cuts(tmp_path):
    spec = pages.parse_spec(TALL_RIGHT_SPEC)
    rects, _ = pages.panel_rects(spec["pages"][0])
    tree = pages.tree_from_rects(rects)
    assert tree["split"] == "rows" and tree["children"][1] == {"panel": "4"}
    assert tree["children"][0]["split"] == "cols"
    assert pages.layout_rects(tree, [1600, 2100], 40, 30) == rects
    with pytest.raises(SpecError, match="cannot be cut"):
        # a pinwheel: no straight cut runs across it
        pages.tree_from_rects({"a": [0, 0, 60, 30], "b": [60, 0, 100, 60], "c": [40, 60, 100, 100],
                               "d": [0, 30, 40, 100], "e": [40, 30, 60, 60]})


def test_a_spec_page_opens_as_an_editor_page(tmp_path):
    folder = spec_folder(tmp_path)
    page = pages.spec_to_editor(str(folder / "page_07_test.txt"))
    assert (page["project"], page["number"], page["font"]) == ("book", 7, "Bangers")
    assert pages.layout_rects(page["layout"], page["size"], page["margin"], page["gutter"]) == \
        pages.panel_rects(pages.load_spec(str(folder / "page_07_test.txt"))["pages"][0])[0]
    assert page["panels"]["3"]["name"] == "other.png" and page["panels"]["1"]["path"].endswith("art.png")
    kinds = [(region["kind"], region.get("auto", False)) for region in page["regions"]]
    assert kinds == [("keepout", False), ("narration", True), ("text", True), ("voice", True), ("text", True),
                     ("sfx", True), ("card", True)]
    first_bubble, second_bubble = [r for r in page["regions"] if r["kind"] == "text"]
    rect = pages.panel_rects(pages.load_spec(str(folder / "page_07_test.txt"))["pages"][0])[0]["1"]
    tip = first_bubble["template"]["tip"]
    assert rect[0] <= tip[0] <= rect[2] and rect[1] <= tip[1] <= rect[3]
    assert second_bubble["template"]["tail"] == "up" and "tip" not in second_bubble["template"]
    assert page["regions"][1]["anchor"] == "top-left" and page["regions"][2]["anchor"] == "top-right"
    card = page["regions"][-1]
    assert card["text"] == "FORM No. 7\nNAME: Vyra\nCLASS: Ranger"
    listed = pages.spec_pages(str(folder))
    assert [(e["file"], e["page"]) for e in listed if not e["error"]] == [("page_07_test.txt", "7")]
    assert [e["file"] for e in listed if e["error"]] == ["broken.txt"]


def test_import_opens_the_images_and_auto_place_puts_the_texts_in_their_panels(tmp_path):
    folder = spec_folder(tmp_path)
    status, opened = web.answer_page_import({"path": str(folder / "page_07_test.txt"), "page": "7"})
    assert status == 200, opened
    assert len(opened["tray"]) == 2  # art.png once, other.png once
    fills = opened["page"]["panels"]
    assert fills["1"]["session"] == fills["2"]["session"] != fills["3"]["session"]
    status, made = web.answer_page_compose({"page": dict(opened["page"])})
    assert status == 200
    regions = opened["lettering"]["regions"]
    for region in regions:  # the editor draws a bubble's outline from its template
        if region.get("template") and not region["shapes"]:
            region["shapes"] = [pages._rect_shape(region["template"]["box"])]
    status, placed = web.answer_page_place({"session": made["session"], "regions": regions})
    assert status == 200, placed
    texts = [r for r in regions if r.get("auto")]
    assert set(placed["placed"]) == set(r["id"] for r in texts)
    rects = dict((p["id"], p["rect"]) for p in made["panels"])
    for region in texts:
        box = placed["placed"][region["id"]]
        assert any(r[0] <= box[0] and r[1] <= box[1] and box[2] <= r[2] and box[3] <= r[3] for r in rects.values())
    assert web.answer_page_import({"path": str(folder / "broken.txt")})[0] == 400
    assert web.answer_page_import({"path": str(folder / "notes.md")})[0] == 404
    assert web.answer_page_specs(str(folder))[1]["specs"][0]["file"] == "broken.txt"
    assert web.answer_page_specs(str(tmp_path / "none"))[0] == 400


def test_a_saved_page_opens_again_with_its_images_and_lettering(tmp_path):
    art = upload((10, 160, 90), (300, 400), name="hero.png")
    layout = {"split": "cols", "sizes": [1, 1], "children": [{"panel": "1"}, {"panel": "2"}]}
    doc = {"size": [800, 1000], "margin": 40, "gutter": 30, "border": 6, "background": "#ffffff", "layout": layout,
           "panels": {"1": {"session": art, "name": "hero.png", "zoom": 1.5, "cx": 150, "cy": 200}}, "project": "My book",
           "font": "Bangers"}
    _, made = web.answer_page_compose({"page": doc})
    lettering = {"pins": {"caption": {"cx": 100, "cy": 100}}, "regions": [box_region("v", "voice", (60, 60, 300, 140), "Hi")]}
    status, out = web.answer_page_export({"session": made["session"], "project": "My book", "number": 2, "doc": doc,
                                          "lettering": lettering}, str(tmp_path))
    assert status == 200 and out["edit"].endswith(os.path.join("My_book", "_edit", "page_02.json"))
    assert len(os.listdir(str(tmp_path / "comic-pages" / "My_book" / "_edit" / "sources"))) == 1
    assert web.saved_pages(str(tmp_path))[0]["project"] == "My_book"
    # after a restart of the server the uploaded image is gone, but the page opens from its files
    web._sessions.pop(art, None)
    status, opened = web.answer_page_load({"project": "My_book", "number": 2}, str(tmp_path))
    assert status == 200, opened
    fill = opened["page"]["panels"]["1"]
    assert (fill["width"], fill["height"], fill["zoom"], fill["cx"]) == (300, 400, 1.5, 150)
    assert web.get_session(fill["session"])["image"].getpixel((5, 5)) == (10, 160, 90)
    assert opened["lettering"] == lettering and opened["page"]["layout"] == layout
    assert opened["page"]["font"] == "Bangers"  # the page's own bubble font comes back with it
    assert web.answer_page_load({"project": "My_book", "number": 9}, str(tmp_path))[0] == 404


def test_narration_is_drawn_in_its_box():
    page = blue_page()
    scene = arrange(page, "", style=Style(), regions=[box_region("n", "narration", (40, 40, 500, 120), "The next day.")],
                    panels=PANELS)
    item = scene["items"][0]
    assert item["kind"] == "box" and item["box_kind"] == "narration"
    out = draw(page, scene)
    assert pages.CAPTION_FILL in [out.getpixel((x, 80)) for x in range(40, 500, 3)]


def test_spec_breaks_become_line_breaks_and_the_editor_places_like_the_command_line(tmp_path):
    folder = spec_folder(tmp_path)
    path = str(folder / "page_07_test.txt")
    text = TALL_RIGHT_SPEC.replace("bubble: Hello there.", "bubble: [5]Hello|there.")
    (folder / "page_07_test.txt").write_text(text, encoding="utf-8")
    status, opened = web.answer_page_import({"path": path, "page": "7"})
    bubble = [r for r in opened["lettering"]["regions"] if r["kind"] == "text"][0]
    assert bubble["text"] == "Hello\nthere." and bubble["text_size"] == 5  # no "|" drawn; the size mark kept apart
    status, made = web.answer_page_compose({"page": dict(opened["page"])})
    regions = opened["lettering"]["regions"]
    for region in regions:
        if region.get("template") and not region["shapes"]:
            region["shapes"] = [pages._rect_shape(region["template"]["box"])]
    # with the spec's font and capitals, as the editor sends them, the engine places as the command line does
    status, placed = web.answer_page_place({"session": made["session"], "regions": regions, "font": "Bangers",
                                            "uppercase": True})
    assert status == 200, placed
    report = pages.compose_page(path, str(tmp_path / "out"))
    cli = [e["box"] for p in report["pages"][0]["panels"] for e in p["elements"]]
    editor = [placed["placed"][r["id"]] for r in regions if r["id"] in placed["placed"]]
    assert len(cli) == len(editor)
    for a, b in zip(cli, editor):
        assert all(abs(x - y) <= 2 for x, y in zip(a, b)), (a, b)
    # a font that is not installed is not passed on
    assert web.place_settings({"font": "No Such Font", "uppercase": "yes"}) == {}


def test_the_page_finds_its_files_wherever_the_extensions_lie(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # the host's folder; the extension lies in another, as with --data-dir
    whole = "/file=%s/ui/dist/assets/index.js" % web.BASE_DIR.replace(os.sep, "/").replace(" ", "%20")
    assert whole in web.ui_html()
    inside = tmp_path / "extensions" / web.EXTENSION / "ui" / "dist"
    inside.mkdir(parents=True)
    (inside / "index.html").write_text("")
    assert '"/file=extensions/%s/ui/dist/assets/index.js' % web.EXTENSION in web.ui_html()
    assert '"/static/assets/index.js' in web.ui_html("/static")  # ComfyUI gives an address of its own
