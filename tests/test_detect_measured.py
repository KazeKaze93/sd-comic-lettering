"""The bubble rule against measurements taken from generated scenes.

Each row is what detect.scan() measured on a region of a generated image: real jagged or cloud
bubbles full of shouted letters that the rule used to miss, and the dim regions it used to take
for bubbles (a face in a night scene, a gray wall). The images themselves are not kept.

Run from the repository folder:  python -m pytest tests
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from comic_lettering.detect import is_bubble  # noqa: E402


class Found(object):
    def __init__(self, color, dark=False):
        self.color = color
        self.dark = dark


def item(share, flatness, solidity, extent, outline, body, color):
    return {"bubble": Found(tuple(color)), "share": share, "flatness": flatness, "solidity": solidity, "extent": extent,
            "outline": outline, "body": body, "line_contrast": 100.0}


# share, flatness, solidity, extent, outline, body, fill color
MISSED = {
    "jagged shout, letters to the edge": (0.050, 1.14, 0.78, 0.61, 0.99, 0.86, (223, 213, 200)),
    "long spikes": (0.024, 1.25, 0.55, 0.40, 0.99, 0.65, (224, 217, 210)),
    "spiky shout": (0.054, 1.29, 0.64, 0.57, 0.99, 0.76, (230, 221, 205)),
    "jagged with two lines of letters": (0.018, 1.59, 0.71, 0.65, 1.00, 0.87, (230, 221, 205)),
    "cream burst of huge letters": (0.068, 2.02, 0.74, 0.63, 0.967, 0.76, (228, 210, 183)),
    "cream oval": (0.033, 1.07, 0.96, 0.79, 1.00, 0.99, (243, 226, 206)),
    "small burst": (0.013, 1.47, 0.76, 0.56, 1.00, 0.95, (213, 202, 186)),
    "rounded jagged": (0.024, 1.33, 0.90, 0.72, 1.00, 0.98, (219, 217, 205)),
}
WRONG = {
    "a face in a night scene": (0.035, 0.96, 0.88, 0.65, 0.82, 0.91, (127, 125, 135)),
    "a gray wall patch": (0.020, 1.16, 0.96, 0.77, 0.93, 0.95, (127, 133, 132)),
    # Near misses from the scenes without bubbles: bright, but open, or dim and ragged.
    "a lit window": (0.016, 3.06, 0.75, 0.52, 0.94, 0.93, (146, 138, 156)),
    "sea foam": (0.011, 4.15, 0.56, 0.26, 0.00, 0.54, (174, 188, 181)),
    "a plate": (0.067, 0.46, 0.79, 0.69, 0.00, 0.93, (248, 247, 240)),
    "a shirt in shade": (0.014, 2.34, 0.82, 0.60, 0.79, 0.89, (144, 139, 155)),
}
STILL_FOUND = {
    "plain white oval": (0.040, 0.68, 0.99, 0.82, 1.00, 1.00, (215, 216, 215)),
    "paper bubble": (0.042, 0.83, 0.93, 0.81, 1.00, 0.99, (223, 215, 200)),
    "spiky bubble found before": (0.072, 0.90, 0.87, 0.72, 1.00, 0.98, (228, 217, 202)),
}


def test_jagged_and_lettered_bubbles_from_the_corpus_are_found():
    # type: () -> None
    for name, row in MISSED.items():
        assert is_bubble(item(*row)), name


def test_what_was_found_before_still_is():
    # type: () -> None
    for name, row in STILL_FOUND.items():
        assert is_bubble(item(*row)), name


def test_dim_and_open_look_alikes_are_not_bubbles():
    # type: () -> None
    for name, row in WRONG.items():
        assert not is_bubble(item(*row)), name
