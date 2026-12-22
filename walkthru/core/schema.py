"""The Demo Document schema — the single source of truth (SSOT) for walkthru.

This module authors the Demo Document **once**, in Pydantic v2, as the canonical schema for
both operating modes (generative and capture). JSON is the wire format; the JSON Schema emitted
here (:func:`demo_document_json_schema`) is what the TypeScript side mirrors (codegened Zod) and
what a renderer validates against. See ``DECISIONS.md`` §D1 for why the SSOT is authored
Python-first rather than Zod-first.

Conventions baked into the schema:

* **camelCase on the wire, snake_case in Python.** Every model uses a camelCase alias generator
  with ``populate_by_name=True``, so Python code reads idiomatically while the JSON keys match the
  TypeScript/Zod side.
* **Relative, anchor-based time.** Durations are integer **milliseconds**; there are *no absolute
  timestamps*. Cues, narration, and camera anchor to a ``(stepId, localOffsetMs)`` pair; global
  time is derived by composition. (Report 02 §A.3.)
* **Separate tracks.** Commands live in ``sections[].steps``; cues, narration, and camera live on
  their own :class:`Tracks`, associated to steps **by anchor** — the anchor is the SSOT for that
  association (no denormalized ``cueRefs`` on steps; see ``DECISIONS.md`` §D8).
* **Discriminated unions, not flag soup.** ``Step`` is ``CommandStep | Beat`` (discriminator
  ``kind``); ``Cue`` is the five proven variants (discriminator ``type``); ``WaitFor`` is the two
  readiness conditions (discriminator ``kind``).
* **Runtime gates are not timeline time.** ``Timing.waitFor`` tells a *live runner* when a step's
  effect has actually landed; the wall-clock it costs is never written back into the SSOT, and
  :func:`~walkthru.core.timeline.resolve_timeline` composes ``durationMs``/``holdAfterMs`` only.
* **Reserved seams, not built features.** ``CommandStep.next`` is a type-level branching seam with
  no traversal in the engine (Report 02 §Stage 3).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, model_serializer
from pydantic.alias_generators import to_camel

Id = str


class _Base(BaseModel):
    """Common config: camelCase wire aliases, populate-by-name, strict extras."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


# --------------------------------------------------------------------------------------
# Geometry, locators, and resilient target references
# --------------------------------------------------------------------------------------


class Rect(_Base):
    """An axis-aligned rectangle in CSS pixels (viewport coordinates)."""

    x: float
    y: float
    width: float
    height: float


class Locator(_Base):
    """A single way to find an element. Prefer role/test-id over brittle CSS/XPath."""

    strategy: Literal["role", "testid", "text", "label", "css", "xpath", "passage"]
    #: The selector, or, with ``strategy="passage"``, the quoted text of the passage.
    value: str
    #: Accessible name, used with ``strategy="role"`` to disambiguate.
    name: Optional[str] = None
    #: With ``strategy="passage"``: which occurrence of the quote (0-based; the first that
    #: verifies when omitted). A passage is a range of visible text, resolved at run time like
    #: ``walkthru.evidence`` does: normalised text, range text equality, on-screen and hit tests.
    nth: Optional[int] = Field(default=None, ge=0)


class ScrollAnchor(_Base):
    """How to re-find a target after the scroll position changes (Report 02 §A.4)."""

    locator: Optional[Locator] = None
    #: Fractional scroll position (0..1) of the scroll container at record time.
    fraction: Optional[float] = None


class Target(_Base):
    """A resilient, prioritized locator: try ``primary``, then ``fallbacks`` in order.

    ``bbox`` is a last-resort geometry captured at record time; ``scrollAnchor`` lets a cue be
    re-anchored after scrolling. Self-healing (re-resolving a drifted target) must be surfaced as
    a human-reviewable suggestion, never a silent rewrite of this SSOT.
    """

    primary: Locator
    fallbacks: list[Locator] = Field(default_factory=list)
    bbox: Optional[Rect] = None
    scroll_anchor: Optional[ScrollAnchor] = None


# --------------------------------------------------------------------------------------
# Readiness — the declarative gate a step waits on before it is considered done
# --------------------------------------------------------------------------------------


class ElementReady(_Base):
    """Wait until ``target`` resolves to a visible element.

    The condition for content that arrives asynchronously — a lazily mounted panel, a WebGL
    canvas that draws seconds after the page loads. Only *appearance* is modelled; "and then it
    stopped moving" is expressed with the step's existing ``holdAfterMs``, not a second condition.

    ``target`` is the same resilient :class:`Target` cues use: the whole candidate set
    (``primary`` plus ``fallbacks``) is one gate on one budget, satisfied by the first candidate a
    runner sees become visible. ``Target.bbox`` plays no part — it is record-time geometry, and
    geometry says nothing about whether the live element is there yet.
    """

    kind: Literal["element"] = "element"
    target: Target
    #: ``None`` means "the runner's own default" — the SSOT does not invent a timeout number.
    timeout_ms: Optional[int] = Field(default=None, ge=0)


class NetworkIdle(_Base):
    """Wait until the app's in-flight network activity has quiesced."""

    kind: Literal["networkIdle"] = "networkIdle"
    #: ``None`` means "the runner's own default" — the SSOT does not invent a timeout number.
    timeout_ms: Optional[int] = Field(default=None, ge=0)


WaitFor = Annotated[
    Union[ElementReady, NetworkIdle],
    Field(discriminator="kind"),
]


# --------------------------------------------------------------------------------------
# Timing and anchors (all relative; milliseconds)
# --------------------------------------------------------------------------------------


class Timing(_Base):
    """Local duration of a step, in milliseconds, plus an optional trailing hold and gate.

    ``waitFor`` is a **runtime readiness gate**, not timeline time: a live runner blocks on it
    before the step is done, so a screen recording of an async effect is reliable without a
    guessed sleep (issue #18). It is deliberately *not* composed by
    :func:`~walkthru.core.timeline.resolve_timeline` — how long a gate happened to take is
    wall-clock fact about one run, and the SSOT stores only nominal relative time. ``durationMs``
    remains what the step is worth on the rendered timeline.
    """

    duration_ms: int = Field(ge=0)
    hold_after_ms: Optional[int] = Field(default=None, ge=0)
    wait_for: Optional[WaitFor] = None


class Anchor(_Base):
    """A point on a step's local timeline: ``(stepId, localOffsetMs)``."""

    step_id: Id
    local_offset_ms: int = Field(default=0, ge=0)


class NarrationAnchor(_Base):
    """An anchored *span* (a narration segment plays for ``durationMs``)."""

    step_id: Id
    local_offset_ms: int = Field(default=0, ge=0)
    duration_ms: int = Field(ge=0)


# --------------------------------------------------------------------------------------
# Cues — the five proven MVP variants (discriminated by ``type``)
# --------------------------------------------------------------------------------------


class _CueBase(_Base):
    id: Id
    anchor: Anchor
    duration_ms: Optional[int] = Field(default=None, ge=0)
    target: Optional[Target] = None


class HighlightCue(_CueBase):
    """A ring/outline drawn around the target element, or a highlighter sweep over a passage.

    ``shape="marker"`` draws one bar per line of the target, like a marker pen, instead of a
    ring: aim it with a ``passage`` locator. Where the page is light the colour is multiplied
    into it (the ink stays dark); on a dark page it is a translucent amber wash with an
    underline. ``color`` overrides the default colour of either; ``thickness`` and ``padding``
    do not apply to a marker.
    """

    type: Literal["highlight"] = "highlight"
    color: Optional[str] = None
    thickness: Optional[int] = None
    padding: Optional[int] = None
    shape: Optional[Literal["rect", "circle", "marker"]] = None


class SpotlightCue(_CueBase):
    """A dim surround with a cut-out over the target (focus the viewer)."""

    type: Literal["spotlight"] = "spotlight"
    opacity: Optional[float] = None
    color: Optional[str] = None
    feather: Optional[int] = None


class HotspotCue(_CueBase):
    """A pulsing marker inviting interaction at the target."""

    type: Literal["hotspot"] = "hotspot"
    pulse: Optional[Literal["none", "pulse", "double"]] = None
    size: Optional[int] = None


class CalloutCue(_CueBase):
    """A tooltip/callout with text, optionally with an arrow toward the target."""

    type: Literal["callout"] = "callout"
    text: str
    placement: Optional[Literal["top", "bottom", "left", "right", "auto"]] = None
    arrow: Optional[bool] = None


class CursorCue(_CueBase):
    """A synthetic cursor move, optionally ending in a click.

    ``target`` (inherited) is the destination; ``fromTarget`` is the optional origin.
    """

    type: Literal["cursor"] = "cursor"
    from_target: Optional[Target] = None
    click: Optional[bool] = None
    easing: Optional[str] = None


Cue = Annotated[
    Union[HighlightCue, SpotlightCue, HotspotCue, CalloutCue, CursorCue],
    Field(discriminator="type"),
]


# --------------------------------------------------------------------------------------
# Narration — text is the editable SSOT; media follows the text (Descript model)
# --------------------------------------------------------------------------------------


class AssetRights(_Base):
    """The rights record for a third-party asset: may we ship it, and whom must we credit?

    Field names mirror ``illustration.persistence._CandidateRef`` (itself a mirror of
    ``illustration.schema.RIGHTS_FIELDS``) exactly, so a producer that already holds one of those
    records can populate this one-for-one with no rename table. Every field is optional and
    defaults to ``None`` — an asset with no rights record simply omits this altogether (see
    :attr:`AssetRef.rights`), and ``cacheable`` is ``bool | None`` (not illustration's
    ``ImageResult.cacheable``, which is ``bool = False``) so "not recorded" stays distinguishable
    from "recorded as not cacheable".
    """

    license: Optional[str] = None
    license_url: Optional[str] = None
    attribution: Optional[str] = None
    source_page_url: Optional[str] = None
    author: Optional[str] = None
    author_url: Optional[str] = None
    cacheable: Optional[bool] = None
    #: What the licence asks beyond its name (illustration's condition codes). ``None``
    #: means "not recorded", ``[]`` that it asks nothing more.
    license_conditions: Optional[list[str]] = None

    @model_serializer(mode="wrap")
    def _omit_conditions_when_none(self, handler) -> dict:
        """Unrecorded conditions are left out, so a walkthru older than the field loads."""
        data = handler(self)
        if self.license_conditions is None:
            for key in ("license_conditions", "licenseConditions"):
                data.pop(key, None)
        return data


class AssetRef(_Base):
    """A reference to an external media asset (audio/video/image).

    ``rights`` is omitted from serialized output entirely when ``None`` (a custom
    :func:`~pydantic.model_serializer`, not ``exclude_none`` — every other field still serializes
    its ``None``) so a rights-free ``AssetRef`` round-trips byte-identical to the shape this field
    didn't exist, and stays loadable by a walkthru older than this field: only a document that
    actually carries rights data needs a walkthru new enough to have this field.
    """

    uri: str
    mime: Optional[str] = None
    #: Optional rights/attribution record for third-party media. ``None`` means "not recorded",
    #: not "no rights apply" — a producer that knows the asset is third-party media should
    #: always populate this rather than leaving it empty.
    rights: Optional[AssetRights] = None

    @model_serializer(mode="wrap")
    def _omit_rights_when_none(self, handler) -> dict:
        data = handler(self)
        if self.rights is None:
            data.pop("rights", None)
        return data


class TTS(_Base):
    """Synthesis parameters; editing ``NarrationSegment.text`` invalidates rendered audio."""

    engine: Optional[str] = None
    voice: Optional[str] = None
    rate: Optional[float] = None
    ssml: Optional[str] = None


class WordTiming(_Base):
    """A single word aligned to a media offset (from STT or TTS marks)."""

    word: str
    t_ms: int = Field(ge=0)


class NarrationSegment(_Base):
    """Timed, editable narration. ``text`` is the source of truth; ``audioRef`` is regenerable."""

    id: Id
    text: str
    anchor: NarrationAnchor
    audio_ref: Optional[AssetRef] = None
    tts: Optional[TTS] = None
    word_timings: Optional[list[WordTiming]] = None


# --------------------------------------------------------------------------------------
# Camera — a first-class track so a pan/zoom can outlast the command that triggered it
# --------------------------------------------------------------------------------------


class CameraKeyframe(_Base):
    """A camera state (focus rect + zoom) anchored to a point in time."""

    id: Id
    anchor: Anchor
    focus: Optional[Rect] = None
    zoom: float = 1.0
    easing: Optional[str] = None
    hold_ms: Optional[int] = Field(default=None, ge=0)


# --------------------------------------------------------------------------------------
# Steps — a discriminated union (CommandStep | Beat)
# --------------------------------------------------------------------------------------


class Command(_Base):
    """A vendor-neutral command: ``{id, params}``.

    Mirrors the ecosystem command shape (acture's ``SequenceStep {commandId, params}``) but stays
    neutral — the ``id <-> commandId`` translation lives in the acture adapter, not here.
    """

    id: str
    params: Optional[dict[str, Any]] = None


class CommandStep(_Base):
    """A step that runs one command."""

    kind: Literal["command"] = "command"
    id: Id
    command: Command
    timing: Timing
    #: Optional pre-captured still for this step — the panel image a render target shows while the
    #: step plays (e.g. reelee maps it to ``PanelView.image_path``). Like ``audioRef``, it is a
    #: regenerable reference, not the SSOT: the command/timing is the source of truth.
    poster: Optional[AssetRef] = None
    #: RESERVED branching seam — typed but never traversed by the engine (YAGNI / rule of three).
    next: Optional[Id] = None


class Beat(_Base):
    """A non-command step: a pure pause, a title/text card, or a B-roll insert."""

    kind: Literal["beat"] = "beat"
    id: Id
    beat_kind: Literal["pause", "textCard", "broll"]
    timing: Timing
    text: Optional[str] = None
    #: Optional still shown for this beat (a title-card background, a B-roll frame). Maps to a
    #: render target's panel image just like :attr:`CommandStep.poster`.
    poster: Optional[AssetRef] = None


Step = Annotated[Union[CommandStep, Beat], Field(discriminator="kind")]


# --------------------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------------------


class Tracks(_Base):
    """Parallel annotation tracks, associated to steps by anchor."""

    cues: list[Cue] = Field(default_factory=list)
    narration: list[NarrationSegment] = Field(default_factory=list)
    camera: list[CameraKeyframe] = Field(default_factory=list)


class Meta(_Base):
    """Document metadata."""

    title: Optional[str] = None
    description: Optional[str] = None
    schema_version: str = "0.1.0"


class Section(_Base):
    """An ordered group of steps."""

    id: Id
    title: Optional[str] = None
    steps: list[Step]


class DemoDocument(_Base):
    """The editable, re-renderable demo/tour artifact — walkthru's whole representation."""

    id: Id
    meta: Meta = Field(default_factory=Meta)
    sections: list[Section]
    tracks: Tracks = Field(default_factory=Tracks)


def demo_document_json_schema() -> dict:
    """The published JSON Schema for the Demo Document (camelCase keys).

    This is the cross-language contract: the TypeScript side codegens its Zod types from this, and
    a renderer validates incoming artifacts against it. Regenerate the committed
    ``schema/demo-document.schema.json`` with::

        python -c "import json,walkthru.core.schema as s; \
print(json.dumps(s.demo_document_json_schema(), indent=2))"
    """
    return DemoDocument.model_json_schema(by_alias=True)
