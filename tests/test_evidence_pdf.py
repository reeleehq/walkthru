"""PDF passage capture: born-digital text layers, and scanned pages re-boxed by OCR.

The PDFs are generated here with PyMuPDF, so nothing is downloaded. The OCR seam is faked for the
logic; one test runs real Tesseract through ``ocracy`` when both are installed.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

pymupdf = pytest.importorskip("pymupdf")
PIL = pytest.importorskip("PIL.Image")

from walkthru.evidence import Capture, capture_passage, page_image_coverage  # noqa: E402

LINES = [
    "Requirements written late are expensive to change, and the",
    "recog-",
    "nition rate rose sharply once reviews moved earlier in the",
    "project. Nobody measured how much the reviews themselves cost.",
]
#: Where each line's baseline sits, in points. Wide spacing leaves blank bands between lines, so
#: a box shifted by half a line lands on paper instead of ink.
BASELINES = [200, 260, 320, 380]
QUOTE = "recognition rate rose sharply"


def _write_born_digital(path: Path, *, pages: int = 2) -> Path:
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page(width=612, height=792)
        if i == pages - 1:  # the quote is on the last page
            for text, y in zip(LINES, BASELINES):
                page.insert_text((72, y), text, fontsize=16)
        else:
            page.insert_text((72, 200), "A title page with nothing quoted on it.", fontsize=16)
    doc.save(str(path))
    return path


def _write_scanned(path: Path, *, layer_shift: float = 30.0) -> Path:
    """A one-page 'scan': the born-digital page as an image, plus an invisible text layer that
    sits ``layer_shift`` points below the glyphs (as a poor OCR layer does)."""
    src = pymupdf.open(str(_write_born_digital(path.with_suffix(".src.pdf"), pages=1)))
    png = src[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=png)
    for text, y in zip(LINES, BASELINES):
        page.insert_text((72, y + layer_shift), text, fontsize=16, render_mode=3)
    doc.save(str(path))
    return path


def _ink_fraction(cap: Capture) -> float:
    img = PIL.open(cap.png).convert("L")
    ink = total = 0
    for x0, y0, x1, y1 in cap.rects:
        px = img.crop((int(x0), int(y0), int(x1), int(y1))).tobytes()  # mode L: a byte per pixel
        total += len(px)
        ink += sum(1 for v in px if v < 128)
    return ink / max(1, total)


def test_born_digital_quote_across_a_hyphenated_line_break(tmp_path):
    pdf = _write_born_digital(tmp_path / "paper.pdf")
    cap = capture_passage(pdf, QUOTE, out=tmp_path / "shot")
    assert cap.found and cap.verified_by == "pdf-text" and cap.page == 1
    assert cap.matched == "recog- nition rate rose sharply"
    assert len(cap.rects) == 2, "one bar per line"
    W, H = cap.size
    assert abs(W / H - 16 / 9) < 0.01
    for x0, y0, x1, y1 in cap.rects:
        assert 0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H
    assert _ink_fraction(cap) > 0.05
    assert Capture.load(cap.png) == cap
    # Per-word boxes, with offsets into `matched`; the hyphenated word is two fragments.
    assert [cap.matched[w.start : w.end] for w in cap.words] == ["recog-", "nition", "rate", "rose", "sharply"]
    for w in cap.words:
        assert any(r[0] - 1 <= w.box[0] and w.box[2] <= r[2] + 1 and r[1] - 1 <= w.box[1] and w.box[3] <= r[3] + 1 for r in cap.rects)


def test_absent_quote_and_no_quote(tmp_path):
    pdf = _write_born_digital(tmp_path / "paper.pdf")
    missing = capture_passage(pdf, "a sentence this paper never says", out=tmp_path / "a")
    assert not missing.found and missing.reason == "not-in-text" and missing.rects == ()
    assert missing.png.exists()
    plain = capture_passage(pdf, None, out=tmp_path / "b", page=0)
    assert not plain.found and plain.reason == "no-quote" and plain.page == 0


def test_nth_counts_occurrences_through_the_document(tmp_path):
    doc = pymupdf.open()
    for _ in range(2):
        doc.new_page().insert_text((72, 200), "the same phrase again", fontsize=14)
    pdf = tmp_path / "twice.pdf"
    doc.save(str(pdf))
    assert capture_passage(pdf, "same phrase", out=tmp_path / "a").page == 0
    second = capture_passage(pdf, "same phrase", out=tmp_path / "b", nth=1)
    assert second.found and second.page == 1 and second.nth == 1
    assert not capture_passage(pdf, "same phrase", out=tmp_path / "c", nth=2).found


def _layer_boxes(pdf, tmp_path):
    """Where the scan's (offset) text layer puts QUOTE, in image pixels."""
    probe = capture_passage(pdf, QUOTE, out=tmp_path / "probe", ocr=lambda png: [])
    assert probe.reason == "ocr-mismatch"
    return probe.details["text_layer_rects"]


def test_scanned_page_never_uses_the_text_layer_boxes(tmp_path):
    pdf = _write_scanned(tmp_path / "scan.pdf")
    assert page_image_coverage(pymupdf.open(str(pdf))[0]) > 0.9

    unverified = capture_passage(pdf, QUOTE, out=tmp_path / "a", ocr=None)
    assert not unverified.found and unverified.reason == "scanned-needs-ocr"

    (l0, l1) = _layer_boxes(pdf, tmp_path)  # two lines: "recog-" / "nition rate rose sharply"
    up = 90  # the glyphs sit 30 pt (90 px at zoom 3) above the layer
    seen = []

    def fake_ocr(png):
        seen.append(png)
        return [
            ("recognition", (0, 0, 60, 20)),  # a decoy far from the layer: ignored
            ("rate", (70, 0, 99, 20)),
            ("rose", (100, 0, 140, 20)),
            ("sharply", (150, 0, 200, 20)),
            ("recognition", (l1[0], l1[1] - up, l1[0] + 150, l1[3] - up)),
            ("rate", (l1[0] + 160, l1[1] - up, l1[0] + 210, l1[3] - up)),
            ("rose", (l1[0] + 220, l1[1] - up, l1[0] + 270, l1[3] - up)),
            ("sharply", (l1[0] + 280, l1[1] - up, l1[0] + 360, l1[3] - up)),
        ]

    cap = capture_passage(pdf, QUOTE, out=tmp_path / "b", ocr=fake_ocr)
    assert seen == [cap.png], "OCR reads the rendered window, whose pixels the boxes refer to"
    assert cap.found and cap.verified_by == "ocr"
    assert cap.rects == ((l1[0], l1[1] - up, l1[0] + 360, l1[3] - up),)
    assert [cap.matched[w.start : w.end] for w in cap.words] == ["recognition", "rate", "rose", "sharply"]
    assert [w.box for w in cap.words][1] == (l1[0] + 160, l1[1] - up, l1[0] + 210, l1[3] - up)


def test_scanned_page_ocr_that_drops_a_word_is_rejected(tmp_path):
    pdf = _write_scanned(tmp_path / "scan.pdf")
    l1 = _layer_boxes(pdf, tmp_path)[1]
    near = (l1[0], l1[1] - 90, l1[2], l1[3] - 90)
    quote = "recognition rate rose sharply once"
    words = [("recognition", near), ("rate", near), ("sharply", near), ("once", near)]
    cap = capture_passage(pdf, quote, out=tmp_path / "shot", ocr=lambda png: words)
    assert not cap.found and cap.reason == "ocr-mismatch", "a missing word is not a misread"


def test_a_scan_stored_as_strips_is_still_a_scan(tmp_path):
    src = pymupdf.open(str(_write_born_digital(tmp_path / "src.pdf", pages=1)))
    png = src[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    for k in range(4):  # four horizontal strips, each a quarter of the page
        band = pymupdf.Rect(0, k * 198, 612, (k + 1) * 198)
        page.insert_image(band, stream=png, keep_proportion=False)
    for text, y in zip(LINES, BASELINES):
        page.insert_text((72, y + 30), text, fontsize=16, render_mode=3)
    pdf = tmp_path / "strips.pdf"
    doc.save(str(pdf))
    assert page_image_coverage(pymupdf.open(str(pdf))[0]) > 0.99
    cap = capture_passage(pdf, QUOTE, out=tmp_path / "shot", ocr=None)
    assert not cap.found and cap.reason == "scanned-needs-ocr"


def test_invisible_text_layer_alone_marks_a_scan(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 200), "words drawn as pixels elsewhere", fontsize=14, render_mode=3)
    pdf = tmp_path / "ocrlayer.pdf"
    doc.save(str(pdf))
    cap = capture_passage(pdf, "drawn as pixels", out=tmp_path / "shot", ocr=None)
    assert not cap.found and cap.reason == "scanned-needs-ocr"
    assert cap.details["invisible_text"] is True


def test_word_boundaries_count(tmp_path):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 200), "the therapist said the accurate rose was fine", fontsize=14)
    pdf = tmp_path / "words.pdf"
    doc.save(str(pdf))
    assert not capture_passage(pdf, "the rapist said", out=tmp_path / "a").found
    assert not capture_passage(pdf, "rate rose", out=tmp_path / "b").found
    assert capture_passage(pdf, "accurate rose", out=tmp_path / "c").found


def test_rotated_page_boxes_land_on_the_glyphs(tmp_path):
    pdf = _write_born_digital(tmp_path / "paper.pdf", pages=1)
    doc = pymupdf.open(str(pdf))
    doc[0].set_rotation(90)
    rotated = tmp_path / "rotated.pdf"
    doc.save(str(rotated))
    cap = capture_passage(rotated, "rate rose sharply once reviews", out=tmp_path / "shot")
    assert cap.found and _ink_fraction(cap) > 0.05


def test_passages_at_page_edges_and_long_ones_stay_on_the_image(tmp_path):
    doc = pymupdf.open()
    wide = doc.new_page(width=1600, height=400)  # wider than 16:9
    wide.insert_text((20, 200), "left edge words here", fontsize=14)
    tall = doc.new_page(width=612, height=792)
    for i in range(30):
        tall.insert_text((72, 60 + i * 23), f"line number {i} of a very long quote", fontsize=12)
    pdf = tmp_path / "edges.pdf"
    doc.save(str(pdf))
    for quote, name in [
        ("left edge words here", "a"),
        (" ".join(f"line number {i} of a very long quote" for i in range(30)), "b"),
    ]:
        cap = capture_passage(pdf, quote, out=tmp_path / name)
        W, H = cap.size
        assert cap.found, cap.reason
        assert all(0 <= r[0] and 0 <= r[1] and r[2] <= W and r[3] <= H for r in cap.rects)
        assert _ink_fraction(cap) > 0.05


def test_scanned_page_with_ocr_that_does_not_match_is_not_found(tmp_path):
    pdf = _write_scanned(tmp_path / "scan.pdf")
    cap = capture_passage(
        pdf, QUOTE, out=tmp_path / "shot", ocr=lambda png: [("lorem", (0, 0, 9, 9)), ("ipsum", (9, 0, 19, 9))]
    )
    assert not cap.found and cap.reason == "ocr-mismatch" and cap.rects == ()
    assert cap.details["ocr_score"] < 85


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_scanned_page_real_ocr_lands_on_the_glyphs(tmp_path):
    pytest.importorskip("ocracy")
    pdf = _write_scanned(tmp_path / "scan.pdf")
    cap = capture_passage(pdf, "rate rose sharply once reviews moved earlier", out=tmp_path / "shot")
    assert cap.found and cap.verified_by == "ocr", cap.details
    assert _ink_fraction(cap) > 0.05
    # The shifted text layer's boxes would have landed on blank paper:
    layer = Capture(
        png=cap.png, size=cap.size, found=True, verified_by="probe",
        rects=tuple(tuple(r) for r in cap.details["text_layer_rects"]),
    )  # fmt: skip
    assert _ink_fraction(layer) < 0.02


def _write_scan_without_quote_in_layer(path: Path) -> Path:
    """A scan whose invisible text layer is garbage, so the quote is not in the text at all."""
    src = pymupdf.open(str(_write_born_digital(path.with_suffix(".src.pdf"), pages=1)))
    png = src[0].get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("png")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=png)
    page.insert_text((72, 200), "qzx vwb nnm kkl", fontsize=16, render_mode=3)
    doc.save(str(path))
    return path


def test_ocr_search_finds_a_quote_missing_from_the_text_layer(tmp_path):
    pdf = _write_scan_without_quote_in_layer(tmp_path / "garbled.pdf")
    calls = []

    def fake_ocr(png):  # full-page pixels at zoom 3
        calls.append(png.name)
        return [
            ("recognition", (216, 600, 400, 640)),
            ("rate", (410, 600, 470, 640)),
            ("rose", (480, 600, 540, 640)),
            ("sharply", (550, 600, 650, 640)),
        ]

    off = capture_passage(pdf, QUOTE, out=tmp_path / "a", ocr=fake_ocr)
    assert not off.found and off.reason == "not-in-text" and calls == []

    cache: dict = {}
    cap = capture_passage(pdf, QUOTE, out=tmp_path / "b", ocr=fake_ocr, ocr_search=True, ocr_cache=cache)
    assert cap.found and cap.verified_by == "ocr" and cap.page == 0
    assert cap.details["found_by"] == "ocr-search" and cap.matched == QUOTE
    W, H = cap.size
    assert all(0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H for x0, y0, x1, y1 in cap.rects)
    assert [cap.matched[w.start : w.end] for w in cap.words] == QUOTE.split()
    assert cap.words[0].box[0] == cap.rects[0][0] and cap.words[-1].box[2] == cap.rects[0][2], "the words span the bar"
    assert len(calls) == 1 and len(cache) == 1

    again = capture_passage(pdf, QUOTE, out=tmp_path / "c", ocr=fake_ocr, ocr_search=True, ocr_cache=cache)
    assert again.found and len(calls) == 1, "the page's OCR words come from the cache"

    capped = capture_passage(pdf, QUOTE, out=tmp_path / "d", ocr=fake_ocr, ocr_search=True, max_ocr_pages=0)
    assert not capped.found and capped.details["ocr_page_limit"] == 0


def test_ocr_search_skips_born_digital_pages(tmp_path):
    pdf = _write_born_digital(tmp_path / "paper.pdf")
    seen = []
    cap = capture_passage(
        pdf, "a sentence this paper never says", out=tmp_path / "a",
        ocr=lambda png: seen.append(png) or [], ocr_search=True,
    )
    assert not cap.found and cap.reason == "not-in-text" and seen == []
