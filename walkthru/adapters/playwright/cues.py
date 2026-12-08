"""A Python ``CueRenderer``: draw a Demo Document's cues on the live page as DOM overlays.

Until now the only planned :class:`~walkthru.ports.CueRenderer` was driver.js on the TS side, so
nothing in Python could draw a cue: a step and its cues could be *filmed* only by an app that drew
its own. :class:`DomOverlayCueRenderer` draws them on the page itself, as absolutely positioned
elements in one overlay layer, so a screenshot or a screencast of the page shows them:

- ``highlight``: a ring around the target (``color``, ``thickness``, ``padding``, ``shape``);
  with ``shape="marker"``, a highlighter sweep over a passage, one bar per line;
- ``callout``: a numbered badge at the target's top-left corner, the number being the callout's
  order among the callouts shown since the last :meth:`~DomOverlayCueRenderer.clear` (so a guide
  can list the callout texts in the same order); ``callout_text=True`` also draws the text;
- ``spotlight``: the page dimmed around a cut-out over the target;
- ``hotspot``: a dot at the target's centre;
- ``cursor``: nothing (the synthetic cursor of :mod:`~walkthru.adapters.playwright.cursor` and
  :class:`~walkthru.adapters.playwright.gestures.Hand` move the pointer).

A cue's rect is what the :class:`~walkthru.ports.ElementLocator` returns (viewport coordinates);
the overlay script places it relative to the overlay layer's own box (which carries the page's
scroll), so the overlay stays on its element when the window scrolls and lands in the right place
on a full-page screenshot. Overlays are placed when drawn: they do not follow an element that
moves afterwards (a fixed header under a scroll, an inner scroller, a layout shift), and they sit
under the browser's top layer (an open modal ``<dialog>`` or popover). Like the rest of this package it
drives an injected, duck-typed page (only ``evaluate`` is used) and imports nothing from
``playwright``.

>>> import asyncio
>>> from walkthru.core.schema import Anchor, CalloutCue, HighlightCue, Rect
>>> class FakePage:
...     def __init__(self): self.calls = []
...     async def evaluate(self, script, arg=None): self.calls.append(arg)
>>> page = FakePage()
>>> r = DomOverlayCueRenderer(page)
>>> a = Anchor(step_id="s1")
>>> asyncio.run(r.show(HighlightCue(id="h", anchor=a), Rect(x=1, y=2, width=3, height=4)))
>>> asyncio.run(r.show(CalloutCue(id="c", anchor=a, text="Here"), Rect(x=0, y=0, width=1, height=1)))
>>> [(c["kind"], c.get("number")) for c in page.calls]
[('highlight', None), ('callout', 1)]
>>> asyncio.run(r.clear()); page.calls[-1]
{'kind': 'clear', 'layer': 'walkthru-cue-layer'}
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Optional

from walkthru.core.schema import (
    CalloutCue,
    Cue,
    CursorCue,
    HighlightCue,
    HotspotCue,
    Rect,
    SpotlightCue,
    Target,
)

if TYPE_CHECKING:  # type-checker only — never imported at runtime (firewall)
    from walkthru.ports import ElementLocator

__all__ = [
    "DEFAULT_CUE_COLOR",
    "CUE_LAYER_ID",
    "DomOverlayCueRenderer",
    "cue_overlay_payload",
]

#: The default colour of rings, badges and hotspots (a saturated orange that reads on light and
#: dark UIs alike).
DEFAULT_CUE_COLOR = "#ff5a1f"
DEFAULT_THICKNESS = 3
DEFAULT_PADDING = 6
DEFAULT_SPOTLIGHT_OPACITY = 0.55
DEFAULT_BADGE_SIZE = 26
#: The marker's colour on a light background (multiplied into the page) and on a dark one.
DEFAULT_MARKER_COLOR = "#ffe14d"
DEFAULT_MARKER_TINT = "rgba(255, 191, 0, 0.38)"
DEFAULT_HOTSPOT_SIZE = 18
#: The id of the one element every overlay is drawn in; :meth:`DomOverlayCueRenderer.clear`
#: removes it.
CUE_LAYER_ID = "walkthru-cue-layer"

#: Draws one overlay (or clears the layer). Coordinates arrive viewport-relative and are moved to
#: document coordinates here, with the scroll offset at the moment of drawing.
_OVERLAY_SCRIPT = r"""
(p) => {
  const doc = document.documentElement;
  let layer = document.getElementById(p.layer);
  const blendId = p.layer + '-blend';
  let blend = document.getElementById(blendId);
  if (p.kind === 'clear') { if (layer) layer.remove(); if (blend) blend.remove(); return; }
  // Markers live in a sibling layer with no stacking context of its own, so `multiply` blends
  // with the page itself and not with an empty layer.
  if (p.kind === 'hide') {
    for (const l of [layer, blend]) if (l) l.querySelectorAll('[data-walkthru-cue-id="' + CSS.escape(p.id) + '"]')
      .forEach((n) => n.remove());
    return;
  }
  if (!layer) {
    layer = document.createElement('div');
    layer.id = p.layer;
    layer.setAttribute('aria-hidden', 'true');
    Object.assign(layer.style, {position: 'absolute', left: '0px', top: '0px', width: '0px',
      height: '0px', overflow: 'visible', pointerEvents: 'none', zIndex: '2147483647'});
    doc.appendChild(layer);
  }
  if (p.kind === 'marker') {
    if (!blend) {
      blend = document.createElement('div');
      blend.id = blendId;
      blend.setAttribute('aria-hidden', 'true');
      Object.assign(blend.style, {position: 'absolute', left: '0px', top: '0px', width: '0px',
        height: '0px', overflow: 'visible', pointerEvents: 'none'});
      doc.appendChild(blend);
    }
    const B = blend.getBoundingClientRect();
    let style = p.style;
    if (style === 'auto') {  // from the page's own background: the first opaque one, body then html
      let lum = 1;
      for (const el of [document.body, doc]) {
        const m = getComputedStyle(el).backgroundColor.match(/[\d.]+/g);
        if (m && (m.length < 4 || Number(m[3]) > 0.5)) {
          lum = (0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]) / 255;
          break;
        }
      }
      style = lum < 0.5 ? 'tint' : 'multiply';
    }
    for (const r of p.rects) {
      const bar = document.createElement('div');
      bar.dataset.walkthruCue = 'marker';
      if (p.id) bar.dataset.walkthruCueId = p.id;
      Object.assign(bar.style, {position: 'absolute', boxSizing: 'border-box', pointerEvents: 'none',
        left: (r.x - B.left) + 'px', top: (r.y - B.top) + 'px', width: r.width + 'px',
        height: r.height + 'px', borderRadius: '2px'});
      if (style === 'multiply') {
        Object.assign(bar.style, {background: p.color, mixBlendMode: 'multiply'});
      } else {
        Object.assign(bar.style, {background: p.tint, borderBottom: '2px solid ' + p.accent});
      }
      blend.appendChild(bar);
    }
    return;
  }
  // Relative to the layer's own box, not window.scroll: right under a positioned, offset or
  // zoomed <html> too, and the scroll is in it already.
  const L = layer.getBoundingClientRect();
  const x = p.rect.x - L.left, y = p.rect.y - L.top;
  const el = document.createElement('div');
  el.dataset.walkthruCue = p.kind;
  if (p.id) el.dataset.walkthruCueId = p.id;
  const base = {position: 'absolute', boxSizing: 'border-box', pointerEvents: 'none'};
  if (p.kind === 'highlight') {
    const pad = p.padding;
    Object.assign(el.style, base, {left: (x - pad) + 'px', top: (y - pad) + 'px',
      width: (p.rect.width + 2 * pad) + 'px', height: (p.rect.height + 2 * pad) + 'px',
      border: p.thickness + 'px solid ' + p.color,
      borderRadius: p.shape === 'circle' ? '50%' : '6px'});
  } else if (p.kind === 'spotlight') {
    Object.assign(el.style, base, {left: x + 'px', top: y + 'px', width: p.rect.width + 'px',
      height: p.rect.height + 'px', borderRadius: '6px',
      boxShadow: '0 0 0 200vmax ' + p.color});
  } else if (p.kind === 'hotspot') {
    const s = p.size;
    Object.assign(el.style, base, {left: (x + p.rect.width / 2 - s / 2) + 'px',
      top: (y + p.rect.height / 2 - s / 2) + 'px', width: s + 'px', height: s + 'px',
      borderRadius: '50%', background: p.color, boxShadow: '0 0 0 4px rgba(255,255,255,0.8)'});
  } else if (p.kind === 'callout') {
    const s = p.size;
    Object.assign(el.style, base, {left: (x - s / 2) + 'px', top: (y - s / 2) + 'px',
      display: 'flex', alignItems: 'center', gap: '6px'});
    const badge = document.createElement('div');
    badge.textContent = String(p.number);
    Object.assign(badge.style, {width: s + 'px', height: s + 'px', borderRadius: '50%',
      background: p.color, color: '#fff', font: 'bold ' + Math.round(s * 0.55) + 'px sans-serif',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      boxShadow: '0 0 0 2px #fff, 0 1px 4px rgba(0,0,0,0.4)'});
    el.appendChild(badge);
    if (p.text) {
      const t = document.createElement('div');
      t.textContent = p.text;
      Object.assign(t.style, {background: '#fff', color: '#111', border: '2px solid ' + p.color,
        borderRadius: '6px', padding: '4px 8px', font: '14px sans-serif', maxWidth: '280px',
        boxShadow: '0 1px 4px rgba(0,0,0,0.3)'});
      el.appendChild(t);
    }
  }
  layer.appendChild(el);
}
"""


def cue_overlay_payload(
    cue: Cue,
    rect: Rect,
    *,
    number: Optional[int] = None,
    color: str = DEFAULT_CUE_COLOR,
    callout_text: bool = False,
    layer: str = CUE_LAYER_ID,
    rects: Optional[list[Rect]] = None,
) -> Optional[dict]:
    """What the overlay script draws for ``cue`` at ``rect``, or ``None`` for nothing.

    The cue's own style fields win over the defaults. Pure, so the mapping is testable without a
    page.

    >>> from walkthru.core.schema import Anchor, HighlightCue, Rect
    >>> p = cue_overlay_payload(HighlightCue(id="h", anchor=Anchor(step_id="s"), thickness=5),
    ...                         Rect(x=0, y=0, width=10, height=10))
    >>> p["kind"], p["thickness"], p["padding"], p["color"]
    ('highlight', 5, 6, '#ff5a1f')
    """
    common = {"layer": layer, "rect": rect.model_dump(), "id": cue.id}
    if isinstance(cue, HighlightCue) and cue.shape == "marker":
        return {
            **common,
            "kind": "marker",
            "rects": [r.model_dump() for r in (rects or [rect])],
            "style": "auto",
            "color": cue.color or DEFAULT_MARKER_COLOR,
            "tint": cue.color or DEFAULT_MARKER_TINT,
            "accent": cue.color or "#ffbf00",
        }
    if isinstance(cue, HighlightCue):
        return {
            **common,
            "kind": "highlight",
            "color": cue.color or color,
            "thickness": DEFAULT_THICKNESS if cue.thickness is None else cue.thickness,
            "padding": DEFAULT_PADDING if cue.padding is None else cue.padding,
            "shape": cue.shape or "rect",
        }
    if isinstance(cue, SpotlightCue):
        opacity = DEFAULT_SPOTLIGHT_OPACITY if cue.opacity is None else cue.opacity
        return {
            **common,
            "kind": "spotlight",
            "color": cue.color or f"rgba(0,0,0,{opacity})",
        }
    if isinstance(cue, HotspotCue):
        return {
            **common,
            "kind": "hotspot",
            "color": color,
            "size": cue.size or DEFAULT_HOTSPOT_SIZE,
        }
    if isinstance(cue, CalloutCue):
        return {
            **common,
            "kind": "callout",
            "color": color,
            "number": number,
            "size": DEFAULT_BADGE_SIZE,
            "text": cue.text if callout_text else None,
        }
    if isinstance(cue, CursorCue):
        return None
    raise TypeError(f"not a cue: {type(cue).__name__}")


#: How far (CSS pixels) a given box may sit from the union of a passage's lines and still
#: be that union: the two are read from the page a moment apart.
_UNION_TOLERANCE_PX = 2.0


def _is_union(rect: Rect, lines: list[Rect]) -> bool:
    if not lines:
        return False
    edges = (
        (rect.x, min(r.x for r in lines)),
        (rect.y, min(r.y for r in lines)),
        (rect.x + rect.width, max(r.x + r.width for r in lines)),
        (rect.y + rect.height, max(r.y + r.height for r in lines)),
    )
    return all(abs(a - b) <= _UNION_TOLERANCE_PX for a, b in edges)


class DomOverlayCueRenderer:
    """A :class:`~walkthru.ports.CueRenderer` that draws cues as DOM overlays on a page.

    Args:
        page: a Playwright ``Page`` (injected, duck-typed: only ``evaluate`` is used).
        color: the colour of rings, badges and hotspots a cue does not set itself.
        callout_text: draw a callout's text beside its badge (a filmed tour); off for stills,
            whose callout texts a guide lists under the picture.
        locator: resolves a cue's ``target`` when :meth:`show` gets no ``rect``; defaults to a
            :class:`~walkthru.adapters.playwright.locator.PlaywrightElementLocator` on ``page``.
        layer: the overlay layer's element id.
    """

    def __init__(
        self,
        page: Any,
        *,
        color: str = DEFAULT_CUE_COLOR,
        callout_text: bool = False,
        locator: Optional["ElementLocator"] = None,
        layer: str = CUE_LAYER_ID,
    ):
        self._page = page
        self._color = color
        self._callout_text = callout_text
        self._locator = locator
        self._layer = layer
        self._callouts = 0

    @property
    def callouts_shown(self) -> int:
        """How many callouts were shown since the last :meth:`clear`, drawn or not (the next
        badge is this + 1)."""
        return self._callouts

    async def show(self, cue: Cue, rect: Optional[Rect] = None) -> None:
        """Draw ``cue`` at ``rect`` (viewport coordinates), resolving its target when ``rect`` is
        ``None``. A cue with neither draws nothing.

        A callout takes its number before anything else, even one that cannot be drawn (no
        target, or a target the locator cannot find, whose ``LookupError`` propagates): the
        numbers then stay the callouts' order in the step, which is the order a guide lists their
        texts in.
        """
        number = None
        if isinstance(cue, CalloutCue):
            self._callouts += 1
            number = self._callouts
        rects: Optional[list[Rect]] = None
        if (
            isinstance(cue, HighlightCue)
            and cue.shape == "marker"
            and cue.target is not None
        ):
            rects = await self._marker_lines(cue.target, rect)
            if rects is not None:
                rect = rects[0]
        if rect is None and cue.target is not None:
            rect = await self._locator_().bounds(cue.target)
        if rect is None:
            return
        payload = cue_overlay_payload(
            cue,
            rect,
            number=number,
            color=self._color,
            callout_text=self._callout_text,
            layer=self._layer,
            rects=rects,
        )
        if payload is not None:
            await self._page.evaluate(_OVERLAY_SCRIPT, payload)

    async def _marker_lines(
        self, target: Target, rect: Optional[Rect]
    ) -> Optional[list[Rect]]:
        """The line boxes a marker is drawn over (never their union), or ``None`` to draw
        at ``rect``. The filmed-tour and stills drivers hand over the target's union box,
        which is replaced by its lines; any other ``rect`` is the caller's own choice."""
        line_rects = getattr(self._locator_(), "line_rects", None)
        if line_rects is None:
            return None
        try:
            lines = await line_rects(target)
        except LookupError:
            if rect is None:
                raise
            return None
        if rect is not None and not _is_union(rect, lines):
            return None
        return lines or None

    async def hide(self, cue_id: str) -> None:
        """Remove one cue's overlay (a cue whose ``durationMs`` ran out), keeping the others."""
        await self._page.evaluate(
            _OVERLAY_SCRIPT, {"kind": "hide", "layer": self._layer, "id": cue_id}
        )

    async def clear(self) -> None:
        """Remove every overlay, and restart callout numbering."""
        self._callouts = 0
        await self._page.evaluate(
            _OVERLAY_SCRIPT, {"kind": "clear", "layer": self._layer}
        )

    def _locator_(self) -> "ElementLocator":
        if self._locator is None:
            from walkthru.adapters.playwright.locator import PlaywrightElementLocator

            self._locator = PlaywrightElementLocator(self._page)
        return self._locator
