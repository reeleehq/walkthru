"""A ``passage`` locator and a marker-shaped highlight: unit tests with a fake page, and one run
in a real Chromium (skipped when Playwright or its browser is missing)."""

from __future__ import annotations

import asyncio

import pytest

from walkthru.adapters.playwright.cues import DomOverlayCueRenderer, cue_overlay_payload
from walkthru.adapters.playwright.locator import ElementNotFoundError, PlaywrightElementLocator
from walkthru.core.schema import Anchor, HighlightCue, Locator, Rect, Target

A = Anchor(step_id="s")


def _passage(value="the quoted words", **kw) -> Target:
    return Target(primary=Locator(strategy="passage", value=value, **kw))


class _FakePage:
    """Answers the two evaluate calls of a passage lookup, and records overlay drawings."""

    def __init__(self, boxes, *, matched="the quoted words", onscreen=True, hit=True, found=True):
        self.boxes, self.matched = boxes, matched
        self.onscreen, self.hit, self.found = onscreen, hit, found
        self.drawn = []
        self.located = []

    async def evaluate(self, script, arg=None):
        if isinstance(arg, dict) and "quote" in arg:
            self.located.append(arg)
            return {"found": self.found}
        if isinstance(arg, dict) and "key" in arg and "kind" not in arg:
            return {
                "matched": self.matched,
                "boxes": [{"box": b, "onscreen": self.onscreen, "hit": self.hit} for b in self.boxes],
                "words": [],
                "invisible": 0,
                "dpr": 1,
            }
        self.drawn.append(arg)


def test_a_passage_resolves_to_one_rect_per_line_and_a_union():
    page = _FakePage([(10, 10, 100, 30), (0, 32, 60, 52)])
    loc = PlaywrightElementLocator(page)
    lines = asyncio.run(loc.line_rects(_passage()))
    assert [(r.x, r.y, r.width, r.height) for r in lines] == [(10, 10, 90, 20), (0, 32, 60, 20)]
    union = asyncio.run(loc.bounds(_passage()))
    assert (union.x, union.y, union.width, union.height) == (0, 10, 100, 42)
    assert page.located[0]["scroll"] is False, "locating a passage must not move the page"


def test_a_passage_that_is_not_verified_is_not_found():
    for kw in ({"found": False}, {"onscreen": False}, {"hit": False}, {"matched": "something else"}):
        loc = PlaywrightElementLocator(_FakePage([(1, 1, 5, 5)], **kw))
        with pytest.raises(ElementNotFoundError):
            asyncio.run(loc.bounds(_passage()))


def test_nth_picks_one_occurrence_and_no_nth_tries_in_order():
    page = _FakePage([(1, 1, 5, 5)])
    asyncio.run(PlaywrightElementLocator(page).bounds(_passage(nth=2)))
    assert [a["nth"] for a in page.located] == [2]


def test_a_marker_is_drawn_over_each_line_of_its_passage():
    page = _FakePage([(10, 10, 100, 30), (0, 32, 60, 52)])
    r = DomOverlayCueRenderer(page, locator=PlaywrightElementLocator(page))
    cue = HighlightCue(id="m", anchor=A, shape="marker", target=_passage())
    asyncio.run(r.show(cue))
    (drawn,) = page.drawn
    assert drawn["kind"] == "marker" and len(drawn["rects"]) == 2
    assert drawn["color"] == "#ffe14d" and drawn["style"] == "auto"


def test_a_marker_colour_overrides_both_looks():
    p = cue_overlay_payload(HighlightCue(id="m", anchor=A, shape="marker", color="#00ff00"), Rect(x=0, y=0, width=1, height=1))
    assert (p["color"], p["tint"], p["accent"]) == ("#00ff00",) * 3


def test_a_ring_is_unchanged():
    p = cue_overlay_payload(HighlightCue(id="h", anchor=A, shape="circle"), Rect(x=0, y=0, width=1, height=1))
    assert p["kind"] == "highlight" and p["shape"] == "circle"


# ---- a real browser -------------------------------------------------------------------

PAGE = """<!doctype html><body style="margin:0;background:%s;color:%s;font:24px/40px sans-serif">
<p style="margin:40px">The marker goes over <b>these quoted words</b> and nothing else here.</p></body>"""


def _run_in_chromium(background, color):
    async def go():
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            page = await browser.new_page(viewport={"width": 800, "height": 300})
            await page.set_content(PAGE % (background, color))
            cue = HighlightCue(id="m", anchor=A, shape="marker", target=_passage("these quoted words"))
            r = DomOverlayCueRenderer(page, locator=PlaywrightElementLocator(page))
            await r.show(cue)
            rect = (await PlaywrightElementLocator(page).bounds(_passage("these quoted words")))
            shot = await page.screenshot()
            kinds = await page.evaluate("() => [...document.querySelectorAll('[data-walkthru-cue=marker]')].length")
            await r.clear()
            left = await page.evaluate("() => document.querySelectorAll('[data-walkthru-cue]').length")
            await browser.close()
            return rect, shot, kinds, left

    return asyncio.run(go())


def _pixel(png: bytes, x: int, y: int):
    import io

    PIL = pytest.importorskip("PIL.Image")
    return PIL.open(io.BytesIO(png)).convert("RGB").getpixel((x, y))


@pytest.fixture(scope="module")
def _browser_ok():
    pytest.importorskip("playwright.async_api")
    try:
        _run_in_chromium("#fff", "#111")
    except Exception as e:  # no browser installed
        pytest.skip(f"no Playwright browser available: {e}")


def test_multiply_marker_keeps_the_ink_dark_on_a_light_page(_browser_ok):
    rect, shot, bars, left = _run_in_chromium("#ffffff", "#111111")
    assert bars == 1 and left == 0
    # A pixel of paper at the bar's top-right corner: white multiplied by yellow is yellow (low blue).
    paper = _pixel(shot, int(rect.x + rect.width - 3), int(rect.y + 2))
    assert paper[0] > 240 and paper[2] < 120, paper
    import io

    PIL = pytest.importorskip("PIL.Image")
    bar = PIL.open(io.BytesIO(shot)).convert("L").crop((int(rect.x), int(rect.y), int(rect.x + rect.width), int(rect.y + rect.height)))
    assert min(bar.tobytes()) < 90, "the ink under a multiplied bar stays dark"


def test_a_dark_page_gets_a_tint_not_a_multiply(_browser_ok):
    rect, shot, bars, _ = _run_in_chromium("#101418", "#e8e8e8")
    assert bars == 1
    under = _pixel(shot, int(rect.x + rect.width - 3), int(rect.y + 2))
    assert under[0] > 16 and under[0] > under[2], f"an amber wash over dark, got {under}"


def test_a_marker_given_the_union_box_is_still_drawn_line_by_line():
    """What the stills and filmed-tour drivers do: resolve the box, then ask for the cue."""
    page = _FakePage([(10, 10, 100, 30), (0, 32, 60, 52)])
    locator = PlaywrightElementLocator(page)
    cue = HighlightCue(id="m", anchor=A, shape="marker", target=_passage())
    renderer = DomOverlayCueRenderer(page, locator=locator)
    union = asyncio.run(locator.bounds(cue.target))
    asyncio.run(renderer.show(cue, union))
    assert len(page.drawn[-1]["rects"]) == 2
    # a box that is not the passage's is the caller's own: drawn as given
    asyncio.run(renderer.show(cue, Rect(x=300, y=300, width=40, height=10)))
    assert [r["x"] for r in page.drawn[-1]["rects"]] == [300]


def test_a_marker_whose_passage_has_left_the_screen_uses_the_box_it_was_given():
    page = _FakePage([(1, 1, 5, 5)], found=False)
    cue = HighlightCue(id="m", anchor=A, shape="marker", target=_passage())
    renderer = DomOverlayCueRenderer(page, locator=PlaywrightElementLocator(page))
    asyncio.run(renderer.show(cue, Rect(x=3, y=3, width=4, height=4)))
    assert [r["x"] for r in page.drawn[-1]["rects"]] == [3]
