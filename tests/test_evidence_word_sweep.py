"""A highlighter that follows the narration word by word (#41)."""

from __future__ import annotations

import pytest

from walkthru.evidence import progress_from_words
from walkthru.evidence.capture import Capture, word_boxes

# "one two three" over two lines: "one two" on the first (width 100), "three" (50) below
BOXES = [
    ("one", (0, 0, 40, 10)),
    ("two", (60, 0, 100, 10)),
    ("three", (0, 20, 50, 30)),
]
SPOKEN = [("so", 0), ("one", 1000), ("two", 2000), ("three", 4000), ("done", 5000)]


def _capture(**kw):
    fields = dict(
        png="page.png",
        found=True,
        quote="one two three",
        matched="one two three",
        rects=((0, 0, 100, 10), (0, 20, 50, 30)),
        words=word_boxes(BOXES),
        verified_by="pdf-text",
        size=(160, 90),
    )
    fields.update(kw)
    return Capture(**fields)


def test_the_pen_is_on_each_word_while_it_is_spoken():
    pen = progress_from_words(_capture(), SPOKEN)
    total = 150
    assert pen(0.5) == 0.0
    assert pen(1.0) == 0.0
    assert pen(1.85) == pytest.approx(40 / total)  # "one" said
    assert pen(2.0) == pytest.approx(60 / total)  # at the start of "two"
    assert pen(3.7) == pytest.approx(100 / total)  # first line done
    assert pen(4.0) == pytest.approx(100 / total)  # second line starts where it ended
    assert pen(5.0) == 1.0 and pen(9.0) == 1.0
    samples = [pen(i / 20) for i in range(130)]
    assert samples == sorted(samples), "the pen never goes back"


def test_the_clock_starts_where_the_clip_does():
    pen = progress_from_words(_capture(), SPOKEN, origin_ms=1000)
    assert pen(0.85) == pytest.approx(40 / 150)


@pytest.mark.parametrize(
    "capture, words",
    [
        (_capture(words=()), SPOKEN),
        (_capture(), None),
        (_capture(), [("something", 0), ("else", 100)]),
        (_capture(words=word_boxes(BOXES[:2])), SPOKEN),  # not word for word
    ],
)
def test_what_cannot_follow_the_voice_keeps_the_even_sweep(capture, words):
    assert progress_from_words(capture, words) is None


def test_the_frames_are_marked_by_the_pen(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    from walkthru.evidence import iter_highlight_frames

    png = tmp_path / "page.png"
    Image.new("RGB", (160, 90), "white").save(png)
    seen = []

    def marker(image, rects, progress):
        seen.append(progress)
        return image

    cap = _capture(png=str(png))
    pen = progress_from_words(cap, SPOKEN)
    list(
        iter_highlight_frames(
            cap, duration=6.0, fps=2, size=(32, 18), marker=marker, progress=pen
        )
    )
    expected, last = [], 0.0
    for i in range(12):
        if pen(i / 2) != last:
            last = pen(i / 2)
            expected.append(last)
    assert seen == pytest.approx(expected) and seen[-1] == 1.0


def _pen(words, quote, spoken, rects):
    """A pen over ``words`` = ``[(text, box), ...]``, asked for as ``quote``."""
    matched = " ".join(w for w, _ in words)
    cap = _capture(quote=quote, matched=matched, words=word_boxes(words), rects=rects)
    return progress_from_words(cap, spoken)


def test_hyphenation_punctuation_and_split_words_do_not_shift_the_pen():
    line = ((0, 0, 100, 10), (0, 20, 100, 30))
    hyphenated = [("recog-", (50, 0, 100, 10)), ("nition", (0, 20, 100, 30))]
    spoken = [("recognition", 0), ("done", 1000)]
    pen = _pen(hyphenated, "recognition", spoken, line)
    assert pen is not None and pen(0.85) == 1.0
    dash = [
        ("send", (0, 0, 20, 10)),
        ("e-mail", (30, 0, 60, 10)),
        ("—", (65, 0, 70, 10)),
        ("now", (80, 0, 100, 10)),
    ]
    spoken = [("send", 0), ("e", 1000), ("mail", 2000), ("now", 3000)]
    pen = _pen(dash, "send e mail now", spoken, ((0, 0, 100, 10),))
    assert pen(2.85) == pytest.approx(0.6), "'mail' ends where 'e-mail' does"
    assert pen(3.0) == pytest.approx(0.8), "'now' starts on its own box"


def test_overlapping_boxes_never_pull_the_pen_back():
    words = [("one", (0, 0, 48, 10)), ("two", (42, 0, 100, 10))]
    pen = _pen(words, "one two", [("one", 0), ("two", 1000)], ((0, 0, 100, 10),))
    samples = [pen(i / 50) for i in range(120)]
    assert samples == sorted(samples) and samples[-1] == 1.0


def test_a_word_wrapped_over_two_lines_is_one_spoken_word():
    wrapped = word_boxes([("longword", (60, 0, 100, 10))])[0]
    second = type(wrapped)(wrapped.start, wrapped.end, (0.0, 20.0, 40.0, 30.0))
    cap = _capture(
        quote="longword",
        matched="longword",
        words=(wrapped, second),
        rects=((60, 0, 100, 10), (0, 20, 40, 30)),
    )
    pen = progress_from_words(cap, [("longword", 0), ("so", 1000)])
    assert pen(0.425) == pytest.approx(0.5) and pen(0.85) == 1.0
    assert pen.span == (0.0, pytest.approx(0.85))


def test_a_point_is_placed_on_the_box_of_its_row_it_falls_in():
    from walkthru.evidence.clip import _width_before

    rects = [(0, 0, 40, 10), (200, 0, 300, 10)]  # two cells of one table row
    assert _width_before((250, 0, 300, 10), rects, 250) == 90
    assert _width_before((0, 0, 40, 10), rects, 40) == 40
