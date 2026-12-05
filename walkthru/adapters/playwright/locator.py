"""Playwright ``ElementLocator`` — resolve a resilient ``Target`` to live viewport geometry.

walkthru's first real :class:`~walkthru.ports.ElementLocator` (PLAN §3.4). A
:class:`~walkthru.core.schema.Target` is a *prioritized* locator: try ``primary``, then each of
``fallbacks`` in order, and only then the record-time ``bbox`` the Target explicitly carries as a
last resort. The first candidate that resolves to a visible element wins; its Playwright
``bounding_box()`` becomes the returned :class:`~walkthru.core.schema.Rect`.

**Firewall.** This adapter imports nothing from ``playwright`` at runtime — it drives an injected,
duck-typed Playwright ``Page`` (anything whose ``get_by_role`` / ``get_by_test_id`` / ``locator`` /
… return objects exposing ``count()`` and ``first.bounding_box()``). So the core stays vendor-free,
the ``playwright`` extra is needed only to *construct* a real page, and the adapter is unit-testable
with an in-memory fake. This mirrors the lazy-``reelee`` discipline of
:mod:`walkthru.ecosystem.reelee`.

**Guardrail (#6, ``reserve-don't-build``).** Falling back to ``Target.bbox`` is *not* self-healing
— it is using the geometry the SSOT deliberately captured at record time for exactly this case.
Re-resolving a *drifted* locator into a new SSOT entry must remain a human-reviewed suggestion and
is out of scope here.

**Passages.** A ``passage`` locator names a range of visible text by its quote. It is resolved by
the same locate-and-verify procedure as :mod:`walkthru.evidence.html` (normalised text with a
per-character map, range text equality, on-screen and hit tests), so a passage that is hidden,
covered or off screen is *not found* rather than boxed anyway. :meth:`PlaywrightElementLocator.bounds`
returns the union of its line boxes; :meth:`PlaywrightElementLocator.line_rects` returns one
rect per line, which is what a marker is drawn over.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from walkthru.core.schema import Locator, Rect, Target

if TYPE_CHECKING:  # type-checker only — never imported at runtime (firewall)
    from playwright.async_api import Page


class ElementNotFoundError(LookupError):
    """No locator (``primary``, any ``fallback``, or the record-time ``bbox``) resolved a target."""

    def __init__(self, target: Target):
        self.target = target
        tried = ", ".join(
            f"{loc.strategy}={loc.value!r}"
            for loc in (target.primary, *target.fallbacks)
        )
        super().__init__(
            f"could not resolve any locator for target (tried: {tried}), and no "
            f"record-time bbox was available as a last resort"
        )


def build_locator(page: Any, loc: Locator) -> Any:
    """Map a schema :class:`~walkthru.core.schema.Locator` onto a Playwright locator.

    Prefers Playwright's semantic getters (role / test-id / text / label) over raw CSS/XPath,
    matching the schema's own ordering bias toward resilient strategies. Shared with
    :mod:`walkthru.adapters.playwright.readiness`, which waits on the same locators.
    """
    if loc.strategy == "role":
        return page.get_by_role(loc.value, name=loc.name)
    if loc.strategy == "testid":
        return page.get_by_test_id(loc.value)
    if loc.strategy == "text":
        return page.get_by_text(loc.value)
    if loc.strategy == "label":
        return page.get_by_label(loc.value)
    if loc.strategy == "css":
        return page.locator(loc.value)
    if loc.strategy == "xpath":
        return page.locator(f"xpath={loc.value}")
    if loc.strategy == "passage":
        raise ValueError("a passage is resolved by text, not by a Playwright locator")
    # Unreachable: ``strategy`` is a schema ``Literal`` validated at construction.
    raise ValueError(f"unknown locator strategy: {loc.strategy!r}")


#: How many occurrences of a passage are tried when the locator does not give ``nth``.
MAX_PASSAGE_OCCURRENCES = 6
_PASSAGE_KEY = "walkthru-passage"


class PlaywrightElementLocator:
    """A :class:`~walkthru.ports.ElementLocator` backed by Playwright ``bounding_box()``.

    Args:
        page: a Playwright ``Page`` (injected, duck-typed — see the module docstring).
    """

    def __init__(self, page: "Page"):
        self._page = page

    async def bounds(self, target: Target) -> Rect:
        """Resolve ``target`` to a viewport :class:`~walkthru.core.schema.Rect`.

        Tries ``primary`` then each ``fallback`` in order; the first that resolves to an element
        with a bounding box wins (a passage: the union of its line boxes). If none resolve,
        returns the record-time ``Target.bbox`` when present, else raises
        :class:`ElementNotFoundError`.
        """
        for loc in (target.primary, *target.fallbacks):
            rects = await self._resolve_rects(loc)
            if rects:
                return _union(rects)
        if target.bbox is not None:
            return target.bbox
        raise ElementNotFoundError(target)

    async def line_rects(self, target: Target) -> list[Rect]:
        """Like :meth:`bounds`, but one rect per line of a passage (one rect for an element).

        This is what a marker is drawn over. The record-time ``bbox`` is the last resort, as in
        :meth:`bounds`.
        """
        for loc in (target.primary, *target.fallbacks):
            rects = await self._resolve_rects(loc)
            if rects:
                return rects
        if target.bbox is not None:
            return [target.bbox]
        raise ElementNotFoundError(target)

    async def _resolve_rects(self, loc: Locator) -> list[Rect]:
        if loc.strategy == "passage":
            return await self._resolve_passage(loc)
        rect = await self._resolve(loc)
        return [rect] if rect is not None else []

    async def _resolve_passage(self, loc: Locator) -> list[Rect]:
        """The verified line boxes of the passage, or ``[]`` when it is not verifiably on screen."""
        from walkthru.evidence.html import (
            PASSAGE_LOCATE_JS,
            PASSAGE_VERIFY_JS,
            judge_passage,
            locate_args,
        )
        from walkthru.evidence.text import merge_line_boxes

        tries = (
            [loc.nth]
            if loc.nth is not None
            else range(MAX_PASSAGE_OCCURRENCES)
        )
        for k in tries:
            args = locate_args(loc.value, nth=k, key=_PASSAGE_KEY, scroll=False)
            if not (await self._page.evaluate(PASSAGE_LOCATE_JS, args)).get("found"):
                return []
            state = await self._page.evaluate(PASSAGE_VERIFY_JS, {"key": _PASSAGE_KEY})
            verdict = judge_passage(state, loc.value, nth=k)
            if verdict.get("found"):
                return [
                    Rect(x=b[0], y=b[1], width=b[2] - b[0], height=b[3] - b[1])
                    for b in merge_line_boxes(x["box"] for x in verdict["boxes"])
                ]
        return []

    async def _resolve(self, loc: Locator) -> Optional[Rect]:
        """The Playwright geometry for ``loc``, or ``None`` if it matches nothing visible.

        Uses ``count()`` (which returns immediately) to skip non-matching candidates rather than
        letting ``bounding_box()`` block on its auto-wait timeout — so fallbacks are cheap to try.
        """
        pw_locator = build_locator(self._page, loc)
        if await pw_locator.count() == 0:
            return None
        box = await pw_locator.first.bounding_box()
        if not box:  # ``None`` (not visible) or an empty mapping
            return None
        return Rect(x=box["x"], y=box["y"], width=box["width"], height=box["height"])


def _union(rects: list[Rect]) -> Rect:
    x0 = min(r.x for r in rects)
    y0 = min(r.y for r in rects)
    x1 = max(r.x + r.width for r in rects)
    y1 = max(r.y + r.height for r in rects)
    return Rect(x=x0, y=y0, width=x1 - x0, height=y1 - y0)
