"""The page composer: spec parsing, the grid, crops, tails mapped through crops, keep zones,
texts kept inside their panels, warnings instead of dropped text, determinism, the CLI.

Run from the repository folder:  python -m pytest tests
"""
import json
import os
import sys

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering import page as composer  # noqa: E402
from comic_lettering.page import Mapping, SpecError, compose_page, fit_crop, panel_rects, parse_spec, plan  # noqa: E402

SOURCE_SIZE = (1344, 1728)

EXAMPLE = """# a comment
PAGE 1
size: 1600x2100
margin: 40
gutter: 30

ROW h=720
  PANEL 1
ROW h=700
  PANEL 2 w=1
  PANEL 3 w=1
ROW h=540
  PANEL 4

--- PANEL 1 ---
src: source.png
crop: 0,0,1344,637
caption: GUILD HALL. 9 A.M.   @ top-left
voice: Name and race?   @ bottom-left
bubble: Mira.|Courier.   @ top-right   tail: 655,315
keep: 450,150,900,450

--- PANEL 2 ---
src: source.png
crop: 230,800,800,1336
voice: Experience with treasure?   @ top-left
bubble: Fast. Cheap.   @ bottom-center   tail: offscreen-up
keep: 300,800,800,950

--- PANEL 3 ---
src: source.png
crop: 960,1200,1344,1561
bubble: All of it.   @ right   tail: offscreen-up

--- PANEL 4 ---
src: source.png
crop: 300,190,1044,455
bubble: "Yes. @ You will."   tail: 655,315   shape=cloud theme=dark size=40
sfx: THUD x2
"""


@pytest.fixture
def folder(tmp_path):
    """A source image with a texture (so calm and busy areas differ) beside a spec."""
    rng = np.random.RandomState(3)
    base = np.zeros(SOURCE_SIZE[::-1] + (3,), dtype=np.uint8) + np.array([40, 60, 90], dtype=np.uint8)
    image = Image.fromarray(base)
    pen = ImageDraw.Draw(image)
    for _ in range(300):
        x, y = rng.randint(0, SOURCE_SIZE[0]), rng.randint(0, SOURCE_SIZE[1])
        r = rng.randint(4, 30)
        pen.ellipse((x - r, y - r, x + r, y + r), fill=tuple(int(v) for v in rng.randint(0, 255, 3)))
    image.save(str(tmp_path / "source.png"))
    (tmp_path / "spec.txt").write_text(EXAMPLE, encoding="utf-8")
    return tmp_path


# ---------------------------------------------------------------- parsing

def test_the_example_spec_is_read_with_everything_it_says():
    spec = parse_spec(EXAMPLE)
    page = spec["pages"][0]
    assert page["size"] == [1600, 2100] and page["margin"] == 40 and page["gutter"] == 30
    assert [row["height"] for row in page["rows"]] == [720, 700, 540]
    assert [cell["id"] for cell in page["rows"][1]["panels"]] == ["2", "3"]
    one = page["panels"]["1"]
    assert one["crop"] == [0, 0, 1344, 637] and one["keep"] == [[450, 150, 900, 450]]
    kinds = [e["kind"] for e in one["elements"]]
    assert kinds == ["caption", "voice", "bubble"], "reading order is the order in the spec"
    bubble = one["elements"][2]
    assert bubble["text"] == "Mira.|Courier." and bubble["anchor"] == "top-right" and bubble["tail"] == [655, 315]
    assert page["panels"]["2"]["elements"][1]["tail"] == "offscreen-up"
    assert page["panels"]["3"]["elements"][0]["anchor"] == "center-right", "right is read as center-right"
    four = page["panels"]["4"]["elements"]
    assert four[0]["text"] == "Yes. @ You will.", "a quoted text keeps an @"
    assert four[0]["options"] == {"shape": "cloud", "theme": "dark", "size": 40.0} and four[0]["anchor"] is None
    assert four[1] == dict(four[1], kind="sfx", text="THUD x2")


@pytest.mark.parametrize("bad, line, words", [
    ("size: 1600x2100\nROW\n  PANEL 1\n", 2, "before the first PAGE"),
    ("PAGE 1\nsize: 1600x2100\ncolour: red\n", 3, "unknown page setting"),
    ("PAGE 1\nsize: 1600x2100\nROW h=100\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 10,10,5,50\n", 7, "empty"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n"
     "bubble: Hi @ upper-left\n", 8, "unknown anchor"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n"
     "caption: Hi tail: 4,4\n", 8, "only a bubble has a tail"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n"
     "bubble: Hi tail: offscreen-north\n", 8, "unknown tail"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n"
     "bubble: Hi shape=star\n", 8, "unknown shape"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\nbubble: Hi wobble=3\n",
     8, "unknown option"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9\n", 7, "4 numbers"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n--- PANEL 1 ---\n", 8,
     "described twice"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\nbubble:   \n", 8,
     "no text"),
])
def test_bad_specs_name_the_line(bad, line, words):
    with pytest.raises(SpecError) as error:
        parse_spec(bad)
    assert ("line %d" % line) in str(error.value) and words in str(error.value)


@pytest.mark.parametrize("bad, words", [
    ("PAGE 1\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n", "size"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n", "no --- PANEL 1 --- block"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\nsrc: a.png\ncrop: 0,0,9,9\n--- PANEL 2 ---\n"
     "src: a.png\ncrop: 0,0,9,9\n", "in no ROW"),
    ("PAGE 1\nsize: 1600x2100\nROW\n  PANEL 1\n--- PANEL 1 ---\ncrop: 0,0,9,9\n", "no src"),
    ("", "no PAGE"),
])
def test_incomplete_specs_are_refused(bad, words):
    with pytest.raises(SpecError, match=words):
        parse_spec(bad)


def test_settings_before_the_first_page_are_defaults_for_every_page():
    two = ("font: Londrina Solid\nmargin: 20\n" + EXAMPLE.replace("# a comment\n", "")
           + EXAMPLE.replace("# a comment\n", "").replace("PAGE 1", "PAGE 2").replace("size: 1600x2100", "size: 1600x2100\nfont: Bangers"))
    pages = parse_spec(two)["pages"]
    assert pages[0]["font"] == "Londrina Solid" and pages[1]["font"] == "Bangers", "a page's own setting wins"
    assert pages[0]["margin"] == 40 and pages[1]["margin"] == 40
    with pytest.raises(SpecError, match="line 1: before the first PAGE"):
        parse_spec("src: a.png\n" + EXAMPLE)


def test_a_dict_spec_works_like_the_text_one(folder):
    from_text = parse_spec(EXAMPLE, str(folder))
    as_dict = json.loads(json.dumps(from_text))
    assert plan(as_dict)["pages"][0]["panels"] == plan(from_text)["pages"][0]["panels"]


# ---------------------------------------------------------------- geometry

def test_the_grid_of_the_example():
    rects, warnings = panel_rects(parse_spec(EXAMPLE)["pages"][0])
    assert rects == {"1": [40, 40, 1560, 760], "2": [40, 790, 785, 1490], "3": [815, 790, 1560, 1490],
                     "4": [40, 1520, 1560, 2060]}
    assert warnings == []


def test_rows_that_do_not_add_up_are_scaled_and_said():
    page = parse_spec(EXAMPLE.replace("ROW h=540", "ROW h=300"))["pages"][0]
    rects, warnings = panel_rects(page)
    assert rects["4"][3] == 2060 and warnings and "scaled" in warnings[0]
    weighted = parse_spec(EXAMPLE.replace("PANEL 2 w=1", "PANEL 2 w=3").replace("PANEL 3 w=1", "PANEL 3 w=2"))
    rects, _ = panel_rects(weighted["pages"][0])
    assert abs((rects["2"][2] - rects["2"][0]) / float(rects["3"][2] - rects["3"][0]) - 1.5) < 0.01


def test_a_crop_is_trimmed_symmetrically_to_the_panel_and_never_stretched():
    used, notes = fit_crop([0, 0, 1000, 400], (1344, 1728), (500, 500))
    assert used == [300, 0, 700, 400] and "300 px left and right" in notes[0]
    used, notes = fit_crop([100, 0, 500, 1000], (1344, 1728), (400, 200))
    assert used == [100, 400, 500, 600] and "top and bottom" in notes[0]
    used, notes = fit_crop([0, 0, 800, 400], (1344, 1728), (800, 400))
    assert used == [0, 0, 800, 400] and notes == []
    used, notes = fit_crop([-50, 0, 400, 400], (1344, 1728), (400, 400))
    assert used[0] == 0 and "outside" in notes[0]


def test_source_points_map_through_the_crop():
    mapping = Mapping([200, 100, 600, 500], [40, 40, 840, 840])
    assert mapping.scale == 2.0
    assert mapping.point(200, 100) == (40, 40) and mapping.point(400, 300) == (440, 440)
    # the same source point stays on the same feature when the crop moves
    moved = Mapping([300, 100, 700, 500], [40, 40, 840, 840])
    assert moved.point(400, 300) == (240, 440)


def test_the_tail_ends_at_the_mapped_target(folder):
    report = compose_page(str(folder / "spec.txt"), str(folder / "out"))
    page = report["pages"][0]
    one = page["panels"][0]
    bubble = [e for e in one["elements"] if e["kind"] == "bubble"][0]
    mapping = Mapping(one["crop_used"], one["rect"])
    assert np.allclose(bubble["tail_tip"], mapping.point(655, 315), atol=0.2)
    # the tail is drawn: pixels of the bubble's fill reach toward the target
    image = np.asarray(Image.open(page["file"]).convert("RGB")).astype(int)
    x, y = mapping.point(655, 315)
    size = bubble["size"]
    # the tail narrows to a point: a little way back from its end it is still solid fill
    box = bubble["box"]
    cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
    length = float(np.hypot(x - cx, y - cy))
    back = 1.2 * size / length
    px, py = int(round(x + (cx - x) * back)), int(round(y + (cy - y) * back))
    near = image[py - 2:py + 3, px - 2:px + 3]
    assert ((np.abs(near - np.array([252, 252, 250])).sum(axis=2)) < 12).any(), "the tail comes close to the mouth"


def test_upscale_above_one_and_a_half_is_warned(folder):
    laid = plan(str(folder / "spec.txt"))
    panels = {p["panel"]: p for p in laid["pages"][0]["panels"]}
    assert panels["3"]["upscale"] > 1.5 and any("panel 3: upscale" in w for w in laid["warnings"])
    assert panels["1"]["upscale"] < 1.5 and not any("panel 1: upscale" in w for w in laid["warnings"])


# ---------------------------------------------------------------- placement

def _boxes_report(folder, text):
    (folder / "spec.txt").write_text(text, encoding="utf-8")
    return compose_page(str(folder / "spec.txt"), str(folder / "out"))


def _overlap(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))


def test_specs_of_one_book_keep_their_own_reports(folder):
    (folder / "other.txt").write_text(EXAMPLE.replace("PAGE 1", "PAGE 2"), encoding="utf-8")
    composer.main([str(folder / "spec.txt")])
    composer.main([str(folder / "other.txt")])
    names = sorted(p.name for p in (folder / "pages").iterdir())
    assert names == ["other.report.json", "page_01.png", "page_02.png", "spec.report.json"]


def test_texts_stay_inside_their_panel_and_apart(folder):
    report = _boxes_report(folder, EXAMPLE)
    for panel in report["pages"][0]["panels"]:
        rect = panel["rect"]
        boxes = [e["box"] for e in panel["elements"]]
        for box in boxes:
            assert rect[0] <= box[0] and rect[1] <= box[1] and box[2] <= rect[2] and box[3] <= rect[3], (panel["panel"], box)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                assert _overlap(boxes[i], boxes[j]) == 0, (panel["panel"], boxes[i], boxes[j])


SINGLE = """PAGE 1
size: 1000x1000
margin: 20
gutter: 20
ROW
  PANEL 1
--- PANEL 1 ---
src: source.png
crop: 0,0,1344,1344
%s
"""


def test_keep_zones_are_never_covered_even_against_the_anchor(folder):
    # the keep zone fills the top two thirds; the anchor asks for the top
    keep = [0, 0, 1344, 900]
    report = _boxes_report(folder, SINGLE % ("keep: 0,0,1344,900\nbubble: Hello there, stranger.   @ top-center\n"
                                              "caption: Later that day.   @ top-left"))
    panel = report["pages"][0]["panels"][0]
    mapping = Mapping(panel["crop_used"], panel["rect"])
    zone = mapping.box(keep)
    for element in panel["elements"]:
        assert _overlap(element["box"], zone) == 0, element
    assert not any("keep zone" in w for w in report["warnings"])


def test_text_that_cannot_fit_is_still_drawn_and_warned(folder):
    report = _boxes_report(folder, SINGLE % "keep: 0,0,1344,1344\nbubble: Nowhere to go but here.")
    panel = report["pages"][0]["panels"][0]
    assert len(panel["elements"]) == 1, "never dropped"
    assert any(w.startswith("page 1 panel 1:") and "keep zone" in w for w in report["warnings"])
    saved = json.loads((folder / "out" / "spec.report.json").read_text(encoding="utf-8"))
    assert saved["warnings"] == report["warnings"]
    assert panel["elements"][0]["keep_covered"] and panel["elements"][0]["keep_covered"][0]["zone"] == [0, 0, 1344, 1344]


@pytest.mark.parametrize("kind", ["caption", "voice"])
def test_a_box_on_a_keep_zone_is_warned_like_a_bubble(folder, kind):
    report = _boxes_report(folder, SINGLE % ("keep: 0,0,1344,1344\n%s: Meanwhile, at the guild." % kind))
    element = report["pages"][0]["panels"][0]["elements"][0]
    assert element["kind"] == kind and element["keep_covered"][0]["px"] > 0
    assert any(w.startswith("page 1 panel 1: %s " % kind) and "covers" in w and "keep zone 0,0,1344,1344" in w
               for w in report["warnings"])


def test_a_clear_text_reports_no_keep_zone(folder):
    report = _boxes_report(folder, SINGLE % "keep: 0,0,600,600\ncaption: Meanwhile.   @ bottom-right")
    element = report["pages"][0]["panels"][0]["elements"][0]
    assert element["keep_covered"] == [] and not any("keep zone" in w for w in report["warnings"])


def test_without_an_anchor_the_first_text_goes_near_the_top_left(folder):
    report = _boxes_report(folder, SINGLE % "caption: Meanwhile.\nbubble: And then?")
    elements = report["pages"][0]["panels"][0]["elements"]
    first = elements[0]["box"]
    assert first[0] < 500 and first[1] < 500


def test_offscreen_tail_points_to_that_edge(folder):
    report = _boxes_report(folder, SINGLE % "bubble: Who's there?   @ center   tail: offscreen-down")
    page = report["pages"][0]
    box = page["panels"][0]["elements"][0]["box"]
    image = np.asarray(Image.open(page["file"]).convert("RGB")).astype(int)
    white = (np.abs(image - np.array([252, 252, 250])).sum(axis=2) < 12)
    column = white[:, (box[0] + box[2]) // 2]
    below = column[box[3]:min(image.shape[0], box[3] + 20)].any()
    ys = np.nonzero(white[box[1]:box[3], box[0]:box[2]])[0]
    assert not below and ys.max() > (box[3] - box[1]) * 0.8, "the tail is part of the bubble's box, at its bottom"


# ---------------------------------------------------------------- output

def test_the_same_spec_draws_the_same_pixels(folder):
    first = compose_page(str(folder / "spec.txt"), str(folder / "a"))
    second = compose_page(str(folder / "spec.txt"), str(folder / "b"))
    a = np.asarray(Image.open(first["pages"][0]["file"]))
    b = np.asarray(Image.open(second["pages"][0]["file"]))
    assert np.array_equal(a, b)


def test_grid_mode_draws_the_debug_pictures(folder):
    report = compose_page(str(folder / "spec.txt"), str(folder / "grid"), grid=True)
    files = report["pages"][0]["files"]
    assert any(f.endswith("_grid.png") for f in files) and any(f.endswith("_source_crops.png") for f in files)
    assert any(f.endswith("page_01.png") for f in files), "the page itself too"
    assert all(os.path.isfile(f) for f in files) and os.path.isfile(report["report"])


def test_the_cli(folder, capsys):
    assert composer.main([str(folder / "spec.txt"), "--list"]) == 0
    out = capsys.readouterr().out
    assert "panel 3" in out and "SOFT" in out and "WARNINGS" in out
    assert not (folder / "pages").exists(), "a dry run writes nothing"
    assert composer.main([str(folder / "spec.txt")]) == 0
    assert (folder / "pages" / "page_01.png").is_file() and (folder / "pages" / "spec.report.json").is_file()
    (folder / "broken.txt").write_text("PAGE 1\ncolour: red\n", encoding="utf-8")
    assert composer.main([str(folder / "broken.txt"), "--list"]) == 2
    assert "line 2" in capsys.readouterr().err


def test_a_long_box_in_a_narrow_strip_wraps_narrower_instead_of_shrinking(folder):
    # only the left third is free: the narration wraps into more lines and stays at the top
    report = _boxes_report(folder, SINGLE % ("keep: 448,0,1344,1344\ncaption: THE GUILD HALL. RECRUITMENT DAY. APPLICANT NUMBER ONE.   @ top-left\n"
                                              "voice: Name and race?   @ bottom-left"))
    caption, voice = report["pages"][0]["panels"][0]["elements"]
    assert caption["box"][1] < voice["box"][1], "the narration reads first, above the question"
    assert caption["size"] >= 0.8 * round(0.019 * 1000) and len(caption["lines"]) >= 3
    assert not any("keep zone" in w for w in report["warnings"])


# ---------------------------------------------------------------- row spans

SPANS = """PAGE 1
size: 1600x2100
margin: 40
gutter: 30
ROW h=760
  PANEL 1 w=3 rows=2
  PANEL 2 w=2
ROW h=700
  PANEL 3 w=2
ROW h=500
  PANEL 4
""" + "".join("--- PANEL %d ---\nsrc: source.png\ncrop: 0,0,1344,1728\n" % n for n in range(1, 5))


def test_a_panel_spans_rows_and_the_others_keep_to_their_column():
    page = parse_spec(SPANS)["pages"][0]
    assert page["rows"][0]["panels"][0]["rows"] == 2
    rects, warnings = panel_rects(page)
    tall, top, below, wide = rects["1"], rects["2"], rects["3"], rects["4"]
    assert tall[1] == top[1] and tall[3] == below[3], "the tall panel runs from the first row's top to the second's bottom"
    assert top[0] == below[0] and top[2] == below[2], "the stacked panels share their column"
    assert top[0] - tall[2] == 30 and below[1] - top[3] == 30, "gutters between them"
    assert wide[1] - tall[3] == 30 and wide[0] == tall[0] and wide[2] == top[2], "the full row under them"
    assert abs((tall[2] - tall[0]) / float(top[2] - top[0]) - 1.5) < 0.01, "w=3 against w=2"
    boxes = list(rects.values())
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            assert _overlap(boxes[i], boxes[j]) == 0


def test_spans_on_the_right_and_in_the_middle():
    right = parse_spec(SPANS.replace("  PANEL 1 w=3 rows=2\n  PANEL 2 w=2", "  PANEL 2 w=2\n  PANEL 1 w=3 rows=2"))
    rects, _ = panel_rects(right["pages"][0])
    assert rects["1"][2] == 1560 and rects["3"][0] == 40 and rects["3"][2] == rects["2"][2]
    middle = SPANS.replace("  PANEL 1 w=3 rows=2\n  PANEL 2 w=2", "  PANEL 2\n  PANEL 1 rows=2\n  PANEL 5")
    middle = middle.replace("  PANEL 3 w=2", "  PANEL 3\n  PANEL 6") + "--- PANEL 5 ---\nsrc: a.png\ncrop: 0,0,9,9\n--- PANEL 6 ---\nsrc: a.png\ncrop: 0,0,9,9\n"
    rects, _ = panel_rects(parse_spec(middle)["pages"][0])
    assert rects["3"][2] + 30 == rects["1"][0] and rects["1"][2] + 30 == rects["6"][0], "one panel on each side of it"
    wrong = middle.replace("  PANEL 3\n  PANEL 6", "  PANEL 3").replace("--- PANEL 6 ---\nsrc: a.png\ncrop: 0,0,9,9\n", "")
    with pytest.raises(SpecError, match="line 9: panels from rows above split this row into 2 parts"):
        panel_rects(parse_spec(wrong)["pages"][0])


@pytest.mark.parametrize("bad, words", [
    ("  PANEL 1 w=3 rows=2", "  PANEL 1 w=3 rows=0"),
    ("  PANEL 1 w=3 rows=2", "  PANEL 1 w=3 rows=1.5"),
    ("  PANEL 1 w=3 rows=2", "  PANEL 1 w=3 rows=4"),
    ("  PANEL 1 w=3 rows=2", "  PANEL 1 w=3 cols=2"),
])
def test_bad_spans_name_the_line(bad, words):
    with pytest.raises(SpecError, match="line 6"):
        parse_spec(SPANS.replace(bad, words))


def test_the_old_row_syntax_is_unchanged():
    page = parse_spec(EXAMPLE)["pages"][0]
    assert all(cell["rows"] == 1 for row in page["rows"] for cell in row["panels"])
    assert panel_rects(page)[0]["4"] == [40, 1520, 1560, 2060]


def test_a_page_with_spans_renders(folder):
    (folder / "spans.txt").write_text(SPANS.replace("crop: 0,0,1344,1728\n", "crop: 0,0,1344,1728\nbubble: Hi there.\n"),
                                      encoding="utf-8")
    report = compose_page(str(folder / "spans.txt"), str(folder / "spans"))
    for panel in report["pages"][0]["panels"]:
        rect = panel["rect"]
        for element in panel["elements"]:
            box = element["box"]
            assert rect[0] <= box[0] and rect[1] <= box[1] and box[2] <= rect[2] and box[3] <= rect[3]


# ---------------------------------------------------------------- scripts and case

def test_a_font_without_the_letters_gives_way_and_says_so(folder):
    report = _boxes_report(folder, "font: Londrina Solid\n" + SINGLE % u"bubble: Привет, я Мира.")
    element = report["pages"][0]["panels"][0]["elements"][0]
    assert element["font"] != "Londrina Solid"
    assert any("Londrina Solid has no letters" in w and element["font"] in w for w in report["warnings"])
    latin = _boxes_report(folder, "font: Londrina Solid\n" + SINGLE % "bubble: Hello, I am Mira.")
    assert latin["pages"][0]["panels"][0]["elements"][0]["font"] == "Londrina Solid" and not latin["warnings"]


def test_arabic_is_drawn_and_its_limits_are_said(folder):
    report = _boxes_report(folder, SINGLE % u"bubble: مرحبا")
    assert len(report["pages"][0]["panels"][0]["elements"]) == 1, "drawn, not dropped"
    assert any("right to left" in w for w in report["warnings"])
    assert any("empty boxes" in w for w in report["warnings"]), "no font has Arabic: the page shows boxes, and says so"
    assert report["pages"][0]["panels"][0]["elements"][0]["font"] == composer.DEFAULT_FONT


def test_the_case_of_narration_and_voice_can_be_set(folder):
    text = SINGLE % "caption: Later that day.\nvoice: Who is there?"
    elements = _boxes_report(folder, text)["pages"][0]["panels"][0]["elements"]
    assert elements[0]["lines"][0].startswith("LATER") and elements[1]["lines"][0].startswith("Who"), "the defaults"
    flipped = _boxes_report(folder, "caption_uppercase: no\nvoice_uppercase: yes\n" + text)
    elements = flipped["pages"][0]["panels"][0]["elements"]
    assert elements[0]["lines"][0].startswith("Later") and elements[1]["lines"][0].startswith("WHO")


# ---------------------------------------------------------------- errors with line numbers, no traceback

@pytest.mark.parametrize("change, line, words", [
    (lambda s: s.replace("src: source.png\ncrop: 0,0,1344,1344", "src: nowhere.png\ncrop: 0,0,1344,1344"), 8, "not found"),
    (lambda s: s.replace("crop: 0,0,1344,1344", "crop: 2000,2000,2500,2500"), 9, "outside the 1344x1728 image"),
    (lambda s: s + "bubble: Hi   tail: 3000,10\n", 11, "outside the crop"),
    (lambda s: s.replace("margin: 20", "margin: 495"), 6, "too small to draw"),
    (lambda s: "font: Nonexistent Sans\n" + s, 1, "not installed"),
    (lambda s: s + "bubble: Hi   font=\"Nonexistent Sans\"\n", 11, "not installed"),
])
def test_bad_input_gives_a_line_and_no_traceback(folder, capsys, change, line, words):
    text = change(SINGLE % "")
    (folder / "bad.txt").write_text(text, encoding="utf-8")
    assert composer.main([str(folder / "bad.txt"), "--list"]) == 2
    err = capsys.readouterr().err
    assert "Traceback" not in err and ("line %d" % line) in err and words in err, err


def test_two_pages_with_one_broken(folder, capsys):
    text = SINGLE % "bubble: Hi" + "\n" + (SINGLE % "bubble: Hi").replace("PAGE 1", "PAGE 2").replace("ROW", "ROW h=abc")
    (folder / "two.txt").write_text(text, encoding="utf-8")
    assert composer.main([str(folder / "two.txt")]) == 2
    err = capsys.readouterr().err
    assert "line 16" in err and "Traceback" not in err, err
    assert not (folder / "pages").exists(), "nothing is drawn from a broken spec"


def test_an_unreadable_image_is_an_error_with_a_line(folder, capsys):
    (folder / "broken.png").write_bytes(b"not a picture")
    (folder / "bad.txt").write_text((SINGLE % "").replace("source.png", "broken.png"), encoding="utf-8")
    assert composer.main([str(folder / "bad.txt"), "--list"]) == 2
    err = capsys.readouterr().err
    assert "line 8" in err and "cannot be read" in err and "Traceback" not in err


def test_the_page_fonts_come_with_the_repo(folder, monkeypatch, tmp_path):
    """A clean clone: no fonts dropped into fonts/, no system fonts. Every font the composer uses
    by default, and Londrina Solid, is bundled with its license."""
    from comic_lettering import fonts
    empty = tmp_path / "no_fonts"
    empty.mkdir()
    monkeypatch.setattr(fonts, "_system_dirs", lambda: [])
    monkeypatch.setattr(fonts, "FONTS_DIR", str(empty))
    fonts._list_fonts_cached.cache_clear()
    try:
        names = fonts.list_fonts()
        for name in ("Londrina Solid", composer.DEFAULT_FONT, composer.VOICE_FONT, "Bangers"):
            assert name in names and "bundled" in names[name].replace("\\", "/"), name
        licenses = os.listdir(os.path.join(os.path.dirname(fonts.BUNDLED_DIR + "/"), "licenses"))
        assert "londrinasolid-OFL.txt" in licenses
        report = _boxes_report(folder, "font: Londrina Solid\n" + SINGLE % "caption: Later.\nvoice: Who?\nbubble: Me.\nsfx: BAM")
        used = {e["kind"]: e["font"] for e in report["pages"][0]["panels"][0]["elements"]}
        assert used == {"caption": composer.DEFAULT_FONT, "voice": composer.VOICE_FONT, "bubble": "Londrina Solid",
                        "sfx": "Bangers"}
    finally:
        fonts._list_fonts_cached.cache_clear()


# ---------------------------------------------------------------- the smallest text size

def test_the_floor_is_30_px_at_1600_wide_and_scales():
    def floor(text):
        return composer.min_text(parse_spec(text)["pages"][0])
    assert floor(EXAMPLE) == 30
    assert floor(EXAMPLE.replace("size: 1600x2100", "size: 800x1050")) == 15
    assert floor(EXAMPLE.replace("size: 1600x2100", "size: 3200x4200")) == 60
    assert floor(EXAMPLE.replace("size: 1600x2100", "size: 1600x2100\nmin_text_px: 24")) == 24
    with pytest.raises(SpecError, match="line 4: min_text_px must be at least 4"):
        parse_spec(EXAMPLE.replace("size: 1600x2100", "size: 1600x2100\nmin_text_px: 2"))


def test_no_text_is_drawn_below_the_floor(folder):
    report = compose_page(str(folder / "spec.txt"), str(folder / "out"))
    sizes = [e["size"] for p in report["pages"][0]["panels"] for e in p["elements"]]
    assert sizes and min(sizes) >= 30, sizes
    small = _boxes_report(folder, SINGLE % "bubble: Tiny.   size=10")
    assert small["pages"][0]["panels"][0]["elements"][0]["size"] >= composer.min_text(parse_spec(SINGLE % "")["pages"][0])


def test_a_text_that_cannot_fit_above_the_floor_is_not_shrunk_and_says_what_space_it_lacks(folder):
    text = "min_text_px: 40\n" + SINGLE % ("keep: 0,0,1344,1344\n"
                                          "caption: A very long line of narration that has nowhere to go at all.")
    report = _boxes_report(folder, text)
    element = report["pages"][0]["panels"][0]["elements"][0]
    assert element["size"] >= 40, "not shrunk below the floor"
    message = [w for w in report["warnings"] if "does not fit above the smallest text size (40 px)" in w]
    assert message and message[0].startswith("page 1 panel 1:") and "A very long line" in message[0]
    assert "needs a clear space of" in message[0] and "px" in message[0]


# ---------------------------------------------------------------- application cards

CARD = """card: APPLICATION FORM No. 1   @ top-left
  NAME: Mira
  RACE: Human
  AGE:
  NOTES: Carries anything, anywhere. Asks no questions about the parcel."""


def test_a_card_is_read_with_its_fields():
    element = parse_spec(SINGLE % CARD)["pages"][0]["panels"]["1"]["elements"][0]
    assert element["kind"] == "card" and element["text"] == "APPLICATION FORM No. 1" and element["anchor"] == "top-left"
    assert [(f["label"], f["value"]) for f in element["fields"]] == [
        ("NAME", "Mira"), ("RACE", "Human"), ("AGE", ""), ("NOTES", "Carries anything, anywhere. Asks no questions about the parcel.")]
    assert [f["line"] for f in element["fields"]] == [11, 12, 13, 14]
    # a setting after the card, not indented, is a setting again
    after = parse_spec(SINGLE % (CARD + "\nkeep: 0,0,100,100"))["pages"][0]["panels"]["1"]
    assert after["keep"] == [[0, 0, 100, 100]] and len(after["elements"][0]["fields"]) == 4


@pytest.mark.parametrize("text, line, words", [
    ("card:    @ top-left\n  NAME: Mira", 10, "card has no header"),
    ("card: FORM\nkeep: 0,0,9,9", 10, "has no fields"),
    ("card: FORM\n  NAME Mira", 11, "LABEL: value"),
])
def test_bad_cards_name_the_line(text, line, words):
    with pytest.raises(SpecError, match="line %d: .*%s" % (line, words)):
        parse_spec(SINGLE % text)


def test_a_card_keeps_off_the_keep_zones_and_the_border_and_is_reported(folder):
    report = _boxes_report(folder, SINGLE % (CARD + "\nkeep: 0,0,700,1344"))
    panel = report["pages"][0]["panels"][0]
    card = panel["elements"][0]
    zone = Mapping(panel["crop_used"], panel["rect"]).box([0, 0, 700, 1344])
    assert card["kind"] == "card" and card["keep_covered"] == [] and _overlap(card["box"], zone) == 0
    rect = panel["rect"]
    assert rect[0] < card["box"][0] and rect[1] < card["box"][1] and card["box"][2] < rect[2] and card["box"][3] < rect[3]
    assert [f["label"] for f in card["fields"]] == ["NAME", "RACE", "AGE", "NOTES"]
    floor = composer.min_text(parse_spec(SINGLE % "")["pages"][0])
    assert card["size"] >= floor and card["lines"][0] == "APPLICATION FORM No. 1"
    assert any("NOTES: " in line and " / " in line for line in card["lines"]), "a long value wraps inside the card"
    assert not any("keep zone" in w for w in report["warnings"])


def test_a_card_with_no_room_says_what_space_it_lacks(folder):
    report = _boxes_report(folder, SINGLE % (CARD + "\nkeep: 0,0,1344,1344"))
    card = report["pages"][0]["panels"][0]["elements"][0]
    assert card["size"] >= composer.min_text(parse_spec(SINGLE % "")["pages"][0])
    assert any("does not fit above the smallest text size" in w and "APPLICATION FORM" in w and "needs a clear space" in w
               for w in report["warnings"])


# ---------------------------------------------------------------- reading order

def _middle_above(later, earlier):
    return (later[1] + later[3]) / 2.0 < earlier[1]


def test_a_later_text_never_sits_above_an_earlier_one(folder):
    # the top-left corner is blocked for the long narration, so it moves down; the short question
    # that comes after it may not take the free spot above it
    text = SINGLE % ("keep: 300,0,1344,500\n"
                     "caption: THE GUILD HALL. RECRUITMENT DAY. APPLICANT NUMBER ONE, LATE AS USUAL.   @ top-left\n"
                     "voice: Name?   @ top-left")
    report = _boxes_report(folder, text)
    caption, voice = report["pages"][0]["panels"][0]["elements"]
    assert not _middle_above(voice["box"], caption["box"]), (caption["box"], voice["box"])
    assert not any("reading order" in w for w in report["warnings"])
    assert caption["keep_covered"] == [] and voice["keep_covered"] == []


def test_texts_side_by_side_are_in_order(folder):
    report = _boxes_report(folder, SINGLE % "caption: Later.   @ top-left\nbubble: Hello.   @ top-right")
    caption, bubble = report["pages"][0]["panels"][0]["elements"]
    assert abs(caption["box"][1] - bubble["box"][1]) < 40 and not report["warnings"]


def test_reading_order_gives_way_to_keep_zones_and_says_so(folder):
    # only a strip at the very top is free: the second text must go above the first or onto the keep zone
    text = SINGLE % ("keep: 0,250,1344,1344\ncaption: Meanwhile.   @ bottom-right\nvoice: Who?   @ top-left")
    report = _boxes_report(folder, text)
    first, second = report["pages"][0]["panels"][0]["elements"]
    assert first["keep_covered"] == [] and second["keep_covered"] == [], "keep zones first"
    if _middle_above(second["box"], first["box"]):
        assert any(w.startswith("page 1 panel 1: reading order: 'Who?' comes after 'Meanwhile.'") for w in report["warnings"])


# ---------------------------------------------------------------- tail length

TAILED = SINGLE % ("bubble: Over here.   @ top-right   tail: 300,1000\n"
                   "keep: 200,900,400,1100")


def test_a_bubble_stays_near_its_speaker_even_against_its_anchor(folder):
    report = _boxes_report(folder, TAILED)
    bubble = report["pages"][0]["panels"][0]["elements"][0]
    panel = report["pages"][0]["panels"][0]
    short = min(panel["rect"][2] - panel["rect"][0], panel["rect"][3] - panel["rect"][1])
    assert bubble["tail_px"] <= composer.TAIL_LIMIT * short, bubble
    assert bubble["keep_covered"] == [] and not any("tail of" in w for w in report["warnings"])
    # without the tail term the anchor would win: far top-right corner, a tail across the panel
    saved = composer.TAIL_COST, composer.LONG_TAIL_COST, composer.BUBBLE_ANCHOR
    try:
        composer.TAIL_COST, composer.LONG_TAIL_COST, composer.BUBBLE_ANCHOR = 0.0, 0.0, 8.0
        far = _boxes_report(folder, TAILED)["pages"][0]["panels"][0]["elements"][0]
    finally:
        composer.TAIL_COST, composer.LONG_TAIL_COST, composer.BUBBLE_ANCHOR = saved
    assert far["tail_px"] > bubble["tail_px"] * 1.5, (far["tail_px"], bubble["tail_px"])


def test_a_bubble_near_its_speaker_grows_beyond_the_start_size(folder):
    bubble = _boxes_report(folder, TAILED)["pages"][0]["panels"][0]["elements"][0]
    start = round(0.026 * 1000)
    assert bubble["size"] > start, bubble["size"]
    capped = _boxes_report(folder, TAILED.replace("Over here.", "[2]Over here."))["pages"][0]["panels"][0]["elements"][0]
    assert capped["size"] <= max(round(0.02 * 1000), composer.min_text(parse_spec(SINGLE % "")["pages"][0])), "[N] caps it"


def test_a_long_tail_is_reported_with_the_room_the_keep_zones_leave(folder):
    # the speaker sits in a keep zone that fills most of the panel: the bubble can only stand far off
    text = SINGLE % "bubble: Far away.   tail: 700,700\nkeep: 100,100,1344,1344"
    report = _boxes_report(folder, text)
    bubble = report["pages"][0]["panels"][0]["elements"][0]
    message = [w for w in report["warnings"] if "the tail of 'Far away.'" in w]
    assert message and message[0].startswith("page 1 panel 1:") and ("%d px long" % bubble["tail_px"]) in message[0]
    assert "no free pixel nearer its speaker than" in message[0]
