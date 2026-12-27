# walkthru — Decisions & Deviations

> Deliverable 2 of the build brief. Every place this project deviates from
> `misc/docs/WALKTHRU-AGENT-BRIEF.md` or either report, plus every genuinely open judgment
> call — with the reasoning and what in the code justified it. Candid, not deferential, per
> the brief's instruction. Granular follow-up lives in the repo's enhancement issues.

Legend: **[deviation]** departs from a stated brief/report conclusion · **[call]** an open
judgment the brief left to us · **[confirm]** inspection confirmed a brief assumption.

---

## D1. SSOT authored in Python (Pydantic), not Zod-first — **[deviation]**

**Brief said:** Zod is the presumptive SSOT; `zodal` is the presumptive schema layer; author
the Demo Document in TS-Zod / `zodal` and emit JSON Schema for the renderer.

**Decision:** Author the SSOT **once in Python Pydantic v2**; emit JSON Schema; **codegen Zod
v4** for the TS side.

**What justified it:**

- `reelee` defines its content schemas as **Pydantic** `BaseModel`s registered via
  `lacing.register_body_schema`, exports JSON Schema (`reelee export-schemas`), and
  **`reelee-web` codegens its Zod types from that export** (`schemas/` → `src/types/generated/`,
  never hand-written). The federation's SSOT direction is **Python → JSON Schema → Zod**, the
  opposite of the brief's bias.
- Matching this lets the Demo Document register as a `lacing` body schema and round-trip
  losslessly with the renderer side, instead of fighting the grain of the ecosystem.
- `zodal` turned out to be **collection-centric** (`defineCollection`, `DataProvider`,
  list/filter/sort) and TS-only — a poor fit for authoring a single nested document schema. It
  is the right tool for *presenting a library of* Demo Documents/Steps as a collection, not for
  defining the document itself.

**Cost / risk:** the *live* engine runs TS-side (capture taps acture in the browser), so TS
consumes codegened types rather than authoring them. This is exactly how `reelee-web` already
operates, so the toolchain exists. Ecosystem-independence is preserved: Pydantic is a
permissive third-party dep, not an ecosystem package; the `lacing` hook is an optional
`ecosystem/` adapter.

**Superseded in part by §D19:** the live engine is Python's. TS still consumes codegened types.

---

## D2. First `RenderTarget` is reelee's Ken Burns contract, not Remotion — **[deviation]**

**Brief/report said:** treat the hand-off as Remotion-style "input props"; Report 02 used
Remotion as a proxy because "Reelee could not be identified from public sources."

**Decision:** The first `RenderTarget` adapter targets **`reelee`'s actual contract** — a
`reelee.Project` graph projected to an ordered `list[PanelView]`, rendered by
`render_kenburns_video(project, out, ...)` (MoviePy/ffmpeg). Remotion becomes a *secondary,
external* adapter built only if a real need appears.

**What justified it:** `reelee` is a real, inspectable ecosystem package and is **not** a
React/props renderer. Its render input is `PanelView` records (`reelee/storyboard_export.py`) +
`render_kenburns_video` kwargs (`reelee/kenburns_video.py`). The brief itself instructed:
"inspect `reelee`'s actual input contract and write the first `RenderTarget` adapter against
it — the real contract supersedes the Remotion proxy; only the field-mapping adapter changes."
This decision follows that instruction.

**Unchanged:** the boundary principle (we own representation, the renderer owns pixels; hand off
validated JSON; the renderer may ignore what it doesn't understand) holds exactly as written.

**Resolved (was an open question): feed `PanelView`s, don't rebuild a `reelee.Project`.** Issue #3
left open whether the adapter constructs a `reelee.Project` graph or feeds panels directly.
`render_kenburns_video(project, …)` immediately calls `collect_panel_views(project)` — it
re-derives panels from an `nw`/`lacing`/falaw annotation + content-addressed-artifact graph.
Reconstructing that graph from a `DemoDocument` would bleed reelee's whole internal model across
the firewall, only for reelee to throw our panels away and rebuild its own. So
`walkthru.ecosystem.reelee` maps the resolved `Timeline` **directly** to `list[PanelView]` and
drives the film with the *same lower-level primitives* `render_kenburns_video` uses internally
(`burns.ken_burns_path` + an injectable `film_renderer`, default
`reelee.kenburns_video.default_film_renderer`). Per-panel screen time comes from the **walkthru
timeline** (the SSOT already composes it), not reelee's shot-timing strategies. The step-level
`poster` (AssetRef) added in this work is the panel image (`PanelView.image_path`).

---

## D3. The command layer is `acture`; reuse its record/replay primitives — **[confirm + call]**

**Brief said:** reuse the command layer's registry + middleware; find the cleanest capture
interception point.

**Finding:** the layer is **`acture`** (TS/React, Apache-2.0). It already ships, in
`acture/packages/e2e-playwright/src/sequence.ts`:

- `replaySequence(registry, sequence, {ctx, onStep, stopOnError})` — generative replay.
- `recordSequence(registry) → {steps, stop()}` — capture, by wrapping `registry.dispatch`.

**Decision/call:** `walkthru`'s `play()` is a cue/narration/camera-aware **superset of
`replaySequence`**, and its `ActionRecorder` is a Demo-Document-emitting **superset of
`recordSequence`**. We do **not** invent a new engine or a new extension paradigm — observers
wrap `registry.dispatch` exactly as `acture-telemetry`/`acture-devtools` already do. acture has
**no core middleware chain by design** (dispatch interception is an opt-in adapter concern);
`acture-walkthru` slots in as one more opt-in dispatch-observer package beside
`acture-e2e-playwright` and `acture-telemetry`.

**Implication:** much of the TS engine is *composition over acture*, not new code. This is the
single biggest scope reduction inspection produced.

**Superseded in part by §D19:** there is no TS engine, and `acture-walkthru` is not a
dispatch-observer package: it does not depend on acture. The relation to acture's two primitives
holds; the code that has it is Python's `play()` and `record()`.

---

## D4. Command atom mirrors acture's `SequenceStep {commandId, params}` — **[confirm]**

The brief's `command:{id, params}` maps to acture's macro step shape exactly:
`SequenceStep { commandId: string, params?: unknown }` (`sequence.ts`). The full command
*definition* is a richer `CommandRecord {id, title, params: ZodType, when, execute, …}`, but
the *serializable macro step* — what a Demo Document stores — is `{commandId, params}`. We adopt
`{ command: { id, params } }` in the Demo Document and bridge `id ↔ commandId` in the acture
adapter. acture constrains `params` to the JSON-Schema-representable Zod subset; our Pydantic
models honor the same subset so codegen stays faithful.

---

## D5. License = MIT — **[call]**

**Brief said:** pick a permissive license consistent with the ecosystem.

**Decision:** **MIT.** The Python house default across `dol`, `nw`, `lacing`, `reelee`, and
`zodal` is MIT. `acture` is the lone **Apache-2.0** package; since `acture-walkthru` builds on
acture, Apache-2.0 is the relevant *inbound* license, and MIT is outbound-compatible with it
(MIT code may depend on Apache-2.0). MIT keeps walkthru aligned with the Python orbit it
publishes into while remaining compatible with the acture tie. (Since §D19 `acture-walkthru` has no
acture dependency; the licence choice stands.)

---

## D6. Layout = wads current defaults (Python `name/name/` at root); frontend CI deferred — **[call]**

**Brief proposed:** `py/src/walkthru/…`. An earlier draft of this doc used a `py/` + `ts/`
split. Both are superseded.

**Decision:** Use **wads current defaults**. The Python package sits at the **repo root** in the
`name/name/` form — `walkthru/walkthru/` — exactly what `wads populate` produces (hatchling,
`requires-python >= 3.10`, MIT, ruff `D100`, `tests/`, `[tool.wads.ci.*]` SSOT, the 5-line
`.github/workflows/ci.yml` uv stub, plus the wads `.gitignore`/`.gitattributes`/`.editorconfig`).
The TypeScript side lives in a sibling **`ts/`** subdir as a **single** npm package
(`acture-walkthru`).

**What justified it (and the constraint):** the user maintains ~200 repos in the `name/name`
form and wants the Python convention left untouched. wads already models the frontend as a
*separate, additive* overlay (`profiles.py` / `npm_config.py` + a path-filtered workflow), so
supporting a TS frontend alongside the unchanged Python layout costs nothing. Confirmed by
reading wads: `populate` (Python) and `apply_npm_overlay` (frontend) are independent code paths.

**Frontend CI deferred — coordination, not indecision.** wads' frontend overlay is brand-new and
unused (zodal was set up independently/earlier), so its defaults can change freely. We filed
**i2mint/wads#39** to generalize the single npm overlay into a **js/ts language-profile
registry** (extensible, with a monorepo seam), to be built in a separate session. To avoid the
two sessions colliding, walkthru:

- ships the **Python side on wads current defaults now** (this commit), with a **Python-only**
  `ci.yml`; and
- **defers `ts/` scaffolding + `npm-ci.yml`** until the wads `ts` profile lands, then generates
  them via `wads --frontend ts`.

**Single TS package, not a monorepo (for MVP).** `acture`/`zodal` are pnpm+turbo monorepos, but
walkthru's MVP needs only one publishable package. The core/adapter firewall is enforced
*within* one package (not needed since §D19: subpath exports + an import-boundary lint such as dependency-cruiser +
optional peer deps) — separate packages would be premature. The wads single-package overlay
fits; we graduate to the `ts-monorepo` profile (reserved in #39) only if adapters ever need
independent versioning.

**Pre-release CI toggles.** Because there is no release artifact, generated docs, or metrics
history yet, `[tool.wads.ci].publish/docs/metrics` are set to `enabled = false` (testing +
ruff stay on so CI gives real signal). Flip `publish` on at the first release; `docs` on once
docs exist. This is a phase toggle, not a convention change.

**Two packages, two publish gates (issue #23).** Once both `publish` toggles were on, the
Python-only `ci.yml` and the `ts/**`-filtered `npm-ci-ts.yml` overlapped in one direction: a
TS-only push to `main` still ran `ci.yml`, whose publish job auto-bumped and released a Python
version containing no Python change (it fired three times). The fix is a `paths-ignore: ts/**`
on `ci.yml`'s **`push`** trigger only. That is precisely a publish gate — the reusable
workflow's publish job is reachable only from a push to the default branch — while
`pull_request` stays unfiltered so the Python test matrix runs on every PR whatever it touches.
A deny-list is used rather than an allow-list because a forgotten allow-list entry suppresses a
legitimate release *silently*; `paths-ignore` fails open. Fixed locally, **not** in wads'
reusable `uv-ci.yml`, which is the publish gate for ~190 repos where a misfiring paths
predicate would silently suppress releases at fleet scale. `tests/test_ci_workflow.py` pins
both halves.

---

## D7. Pydantic v2 over plain dataclasses for the Python SSOT — **[call]**

The brief left the Python mirror open (dataclasses / pydantic / generated). Chose **Pydantic
v2**: it gives validation *and* JSON-Schema emission in one step (the whole point of the SSOT),
and it is what the federation already uses, so `lacing` schema registration and the reelee
round-trip come for free. The `core` remains pure — schema validation is side-effect-free; only
`play()`'s injected observers/ports perform effects.

---

## D8. Anchor is the single SSOT for cue/narration → step association — **[call]**

**Brief listed** `cueRefs?` and `narrationRef?` on `CommandStep`, *and* anchors on the cue and
narration tracks — i.e. the association stored in two places.

**Decision:** Drop the step-side `cueRefs`/`narrationRef`. The **track item's `anchor`**
(`{stepId, localOffsetMs[, durationMs]}`) is the *only* place a cue/narration is tied to a step.
The engine resolves "what fires at this step" by filtering the tracks on `anchor.stepId`
(`_cues_for` / `_narration_for`).

**Why:** storing the same association on both the step and the track item is a dual-source-of-truth
that drifts on every edit (the user's SSOT principle, and Report 02's "wrong abstraction"
warning). The anchor is also strictly richer — it carries `localOffset` (and `duration` for
narration) that a bare id reference cannot — so it must exist regardless; the step-side ref is pure
redundancy. Finding a step's cues is an O(n) track scan, which is irrelevant at demo sizes. If a
real need for fast reverse lookup ever appears, it is a derived index, not new SSOT.

---

## D9. Lifecycle protocol realized as a typed event stream, not named hooks — **[deviation]**

**Brief/Report 02 §B.1** describe the lifecycle as an `Observer` object with named methods
(`onStepEnter`, `beforeCommand`, `onCueBegin`, …).

**Decision:** Realize it as a stream of **typed event dataclasses** (`StepEnter`, `BeforeCommand`,
`CueBegin`, …) consumed by observer **callables** (`Observer = Callable[[Event], Awaitable|None]`).
Each event type maps 1:1 to a brief hook name, so nothing is lost; the canonical walk is the async
generator `iter_events(document, executor)`, and `play()` is a thin driver that fans events to
observers.

**Why:** it matches Thor's functional-over-OOP convention and the iterables guidance (a lazy
`yield`-based stream rather than an object with 13 optional override points). Composition is
trivial (an observer is just a function; filtering by `isinstance` selects the events you care
about), and the same event vocabulary serves both `play` (generative) and `record` (capture) —
the "one lifecycle protocol, driver inverted" the brief wants. A named-hook adapter can be layered
on later for anyone who prefers it (progressive disclosure), but it is not the core mechanism.

**Async core — [call].** The engine and ports are `async` because the real executors (acture
dispatch, Playwright) and recorders do I/O. The pure-core tests need no async plugin — they use
`asyncio.run` over fakes. `executor` and observers may be sync *or* async; the engine awaits
whatever is awaitable (`_maybe_await`).

---

## D10. Zod codegen is a self-contained `ts/` build script, not reelee-web's toolchain — **[call]**

**Open question (was PLAN §9):** where the Zod codegen lives — a `schema/` build script vs.
reusing reelee-web's codegen toolchain.

**Decision:** a self-contained `ts/scripts/codegen.mjs` that consumes the committed
`schema/demo-document.schema.json` (the Pydantic-emitted artifact) and writes
`ts/src/schema.generated.ts`. It uses the **same tools** reelee-web uses — `json-schema-to-zod` +
zod v4 — but **not** reelee's `export-schemas` CLI or `lacing` body-schema registry.

**Why:** reelee-web's `scripts/codegen.mjs` is coupled to `python -m reelee export-schemas` and a
`lacing` `index.json` registry — machinery walkthru does not have, and whose adoption PLAN §9 still
defers (the `lacing` body-schema question). Reusing the *technique* without the *coupling* keeps
the TS side runnable with no Python toolchain and preserves the core/adapter firewall: TS depends
only on the JSON contract, never on `walkthru`/`reelee`/`lacing`.

**Two gotchas handled:** (1) `json-schema-to-zod` does **not** dereference `$ref` (CLI *or* API) —
it renders Pydantic's `$defs` refs as `z.any()`; we inline them first with
`@apidevtools/json-schema-ref-parser` (the Demo Document schema is a DAG, so full dereference is
safe). (2) Drift is guarded both sides: Python pins JSON Schema ↔ Pydantic
(`test_committed_json_schema_is_up_to_date`); TS pins the committed Zod ↔ JSON Schema via
`codegen.mjs --check` (run by `ts/src/schema.codegen.test.ts`). Discriminated unions arrive as
`oneOf` → json-schema-to-zod's "exactly one variant passes" `superRefine`, which is faithful
(closed union; unknown `type`/`kind` rejected — covered by the round-trip negatives).

**Third gotcha — one schema induces two types (issue #24).** `json-schema-to-zod` emits only
`z.infer`, the **post-parse** type, in which every field carrying a `.default(...)` is required.
That is correct for a `parse()` result and wrong for a literal you are constructing, which is why
the README examples originally dropped the `: DemoDocument` annotation and lost type checking
altogether. The codegen therefore also emits the `z.input` twin, **`DemoDocumentInput`**, where
defaulted fields are optional. The alias is deliberately *not* swapped — `DemoDocument` stays the
post-parse type, since that is what `parse()` returns. `ts/src/schema.types.test.ts` pins both
directions at compile time (a `@ts-expect-error` fails the build if the two types ever collapse).

---

## D11. Inner-platform-effect guardrails: reserve the seam, don't build it — **[call]**

**The standing risk (brief §8, PLAN §7, issue #6):** walkthru's dominant failure mode is the
**inner-platform effect** — slowly re-inventing a video editor inside the schema. The governing
sentence is *walkthru owns the representation, not the pixels*: the schema models **intent and
annotation**; all compositing, easing curves, and transitions live in the **renderer**, which
receives a validated artifact and is handed off to.

**Decision:** keep this line bright by *reserving type-level seams but not building features*, and
by enforcing the machine-checkable half in CI rather than trusting prose. The reserve-don't-build
list (each shipped only on the stated trigger):

| Reserved seam | Status in code | Build trigger |
|---|---|---|
| Branching / non-linear flow (`CommandStep.next`) | typed, defaults `None`, **never traversed** by the engine | **≥3 real demos** need it |
| Parallel cue choreography, B-roll/PiP compositing, effects graphs, easing-curve DSLs | **renderer domain — never in the schema** | n/a (out of scope by design) |
| A 6th+ cue type | five proven variants (`highlight/spotlight/hotspot/callout/cursor`) | **rule-of-three** recorded here (≥3 types sharing ≥80% handler code) |
| A 3rd+ `waitFor` condition (JS predicate, boolean combinator, polling DSL) | two declarative conditions (`element`/`networkIdle`); "and settled" is `holdAfterMs`, not a condition | justify here first — an executable predicate would make the SSOT carry logic *and* assume a JS runtime |
| Self-healing locators | `Target` carries fallbacks/bbox/scrollAnchor; re-resolution is a *suggestion* | ship as **human-reviewed** suggestions when real drift appears — never a silent SSOT rewrite |
| Desktop stack (OBS/pywinauto/AX, OS-level overlays) | not present | Stage 4, only if demanded |

And the hard "do NOT"s: no vendor/ecosystem type crosses into `core/`/`ports/`; no absolute time
in the SSOT (only relative durations/offsets, global time derived by `resolve_timeline` — see
§D8); emit a validated artifact, **don't embed a renderer**.

**Why a decision entry and not just an issue:** issue #6 is the permanent human-facing reminder,
but an open issue is fragile memory — it can be closed or lost. The durable home for the *why* is
here; #6 stays open as the standing reminder and points at this entry.

**Enforcement (the prose is now partly executable):**
- `tests/test_firewall.py` — no vendor/ecosystem import reaches `core`/`ports`.
- `tests/test_guardrails.py` — exactly the five cue types, three beat kinds and two readiness
  conditions (a new one fails the test, forcing the rule-of-three conversation); no absolute-time
  field in the SSOT — `waitFor.timeoutMs` is a gate's *budget*, never composed by
  `resolve_timeline`, so it adds no second clock; and a *behavioral* guard that the engine plays in
  linear document order and never follows `next`.

A failing guardrail test is a **deliberate decision point**: if a guardrail must move, change the
assertion *and* record the justification here first — don't loosen the test to make a change pass.

---

## D12. Narration realization is vendor-free port composition; mixing is the first Synthesizer — **[call]**

**Context:** PLAN §8 step 6 calls for the narration tier (a `Synthesizer`, captions). The storyboard
work (walkthru#21; cosmo_data_prep#14 M2) needs *segmented* narration — per-beat `NarrationSegment`s
synthesized and timed separately — to replace the single monolithic blob the M1 driver carried.

**Decision:** Build narration realization as **build-time orchestration over the `Synthesizer` port**,
not as engine or vendor code:

- `walkthru/narration/` is **vendor-free** (imports only `core` + `ports`): `realize_narration`
  (synthesize each segment, measure the clip, write back `anchor.duration_ms` + `audio_ref`, returning
  a *new* immutable document), `pace_steps_to_narration` (an opt-in pure step-duration policy), and
  `narration_slots`/`assemble_narration_audio` (place clips at absolute timeline offsets via an
  **injected assembler**, default `mixing.assemble_audio_track` imported lazily). This mirrors the
  reelee render target's injected-seam idiom (§D2) exactly — the firewall stays intact and the whole
  loop is unit-testable with fakes (no TTS/ffmpeg).
- `walkthru/adapters/synth/` holds **`MixingSynthesizer`** — the *first concrete* `Synthesizer`
  (ElevenLabs via `mixing`, heavy import lazy, content-idempotent clip files) — plus the
  `mixing_duration_ms` probe. Behind the firewall; never imported by `walkthru/__init__`. New optional
  extra `synth = ["mixing"]`.

**Why "duration-from-TTS":** synthesizing and measuring each segment independently makes the measured
clip length the segment's `duration_ms`, so beat boundaries fall straight out of `resolve_timeline`
with **zero alignment math**. Narration stays an *independent* track (§D8) by default; pacing a step to
its narration is opt-in (`policy="max"`/`"narration"`), never implicit.

**No schema change, no new cue type** — this composes over the existing schema, so it is clear of the
#6 rule-of-three guardrail. `narration_to_srt` is added beside the existing `narration_to_webvtt`
(both vendor-free, in `adapters/export/`): the webvtt module deferred SRT under YAGNI, and the
storyboard work — videos consumed by editors/uploaders that expect SRT — is the real need that
triggered it.

---

## D13. `waitFor` is a runtime gate resolved through a port, not timeline time — **[call]**

**Context:** issue #18 wants a command sequence screen-recorded reliably. The failure mode is
asynchrony: a page navigates and the canvas it renders appears seconds later, so a fixed sleep
either wastes footage or films a blank screen. The issue's own sketch mentioned a JS-predicate
condition.

**Decision:** add `Timing.waitFor` as a **discriminated union of exactly two declarative
conditions** — `ElementReady{target, timeoutMs?}` and `NetworkIdle{timeoutMs?}` — resolved at run
time by a new **`ReadinessWaiter` port** (ninth), first implemented by
`walkthru/adapters/playwright/readiness.py`. The **JS predicate was deliberately not built**: an
executable condition would make the SSOT carry logic *and* assume a JS runtime — the inner-platform
effect §D11/#6 exist to stop. `tests/test_guardrails.py::test_only_the_two_readiness_conditions`
makes that a failing test rather than a promise, and §D11's table carries the build trigger.

**Three consequences worth stating:**

- **A gate is not timeline time.** `resolve_timeline` composes `durationMs`/`holdAfterMs` only. How
  long a gate happened to take is wall-clock fact about one run; the SSOT stores nominal relative
  time, so there is no second clock (§D8 stays true).
- **No timeout number in the SSOT.** `timeoutMs` is optional and `None` means "the runner's own
  default" — the runner owns that number (Playwright's own 30 s, overridable per waiter).
- **An unmet gate aborts the run.** Unlike a command error — data about one step — an unmet
  precondition means everything filmed after it is against an unknown screen. The waiter's
  exception propagates, which means the walk ends *without* `DemoEnd`: an observer holding a
  resource must be closed by the caller, not by waiting for the terminal event. Emitting a failed
  `DemoEnd` first was the alternative, left to whoever wired the first end-to-end recorder run
  (#18 items 2–3). **Settled (2026-12-01): no `DemoEnd`.** That run is `film_document` (#46) and
  `examples/filmed_wait_demo.py` (#18 item 3): the caller that owns the recorder stops it on any
  exception, so the terminal event is not needed to release it, and the abort semantics of every
  other observer stay as they are.
- **A late gate shifts the pacing, not the timeline.** Filming paces each step to its authored
  moment (`WallClockPacer`). A gate that opens after its step's authored end would otherwise eat
  the step's `holdAfterMs` and every later step's slot; the pacer instead resumes the schedule from
  the gate's opening, so the settle and the rest keep their authored lengths. The timeline is
  untouched (the first bullet stays true); only the wall clock moves, and only after a gate that
  was late. Found by filming #18's example: without it the callout step got 0.1 s.

**"Appeared **and** settled" needed no new vocabulary:** `waitFor` observes arrival, the existing
`holdAfterMs` covers the animation.

## D14. The second `RenderTarget` is a GIF, and it re-frames rather than builds — **[call]**

**Context:** PLAN §6 kept secondary render targets for "build only when real". Documenting an
*interactive* HTML report made one real: a GIF plays inline in a README on GitHub and PyPI,
where a video does not.

**Decision:** `walkthru.adapters.gif` ships `GifRenderTarget` alongside reelee's. It is a
different *kind* of target and the difference is worth naming: reelee **builds** a film from
panels, this one **re-frames** a screencast the recorder already produced. The Demo Document
supplies the camera track, the video supplies the pixels.

- **ffmpeg is a system dependency, so there is no extra.** There is nothing for pip to install,
  which would make an extra a lie. `check_ffmpeg()` raises with install commands instead of
  letting a `FileNotFoundError` surface.
- **All the meaning is pure.** `camera_segments` (time slicing), `crop_box` (geometry) and
  `gif_filtergraph` (the filter string) are pure functions; `video_to_gif` is the only part that
  shells out, and its `runner` is injected. The whole path is tested without ffmpeg installed.
- **Aspect correction happens in `crop_box`, not in ffmpeg.** Every segment must end the same
  size or `concat` refuses them, so focus rects are grown to the output aspect before cropping.
  The same constraint is why each segment carries `setsar=1` — cropping different rects yields
  different sample aspect ratios, and `concat` rejects those too. That one cost a failed render
  to find and is pinned by a test.

## D15. Playing and *seeing* a browser demo needed two adapters the Python side lacked — **[call]**

**Context:** the Playwright adapters could locate, wait and record, but nothing could **act**:
a Demo Document could describe a browser demo and walkthru could not play it without an
app-specific executor. And Playwright's screencast — like every OS-level capture — omits the
mouse pointer, so a demo whose point is *"hover this and watch"* recorded as a tooltip
appearing for no visible reason.

**Decision:** two small adapters, both duck-typed like their siblings.

- **`PlaywrightCommandPlayer`** is the `CommandPlayer` for the commonest case, driving a page
  directly. The id → handler table (`PAGE_COMMANDS`) is a keyword argument, so an app with its
  own vocabulary reuses the player and supplies its own; the default for an unknown id is to
  **raise**, because a silently skipped command produces a demo that is wrong in a way nobody
  notices until they watch the video.
- **`install_synthetic_cursor`** is the Python-side renderer for `CursorCue` — an inert
  (`pointer-events: none`) init script that follows the real pointer, so the recording shows the
  motion that caused each effect.

**The sharp edge, recorded because it cost a silent failure:** the cursor image is carried as a
**base64** data URI. A raw `utf8,<svg xmlns='http://…'>` URI terminates the surrounding
JavaScript string at its first apostrophe, and an init script that fails to parse throws where
nobody is watching — no exception reaches Python, the page renders normally, and the only
symptom is a finished video with no cursor in it. `test_playwright_cursor.py` pins the shape.

## D16. A rendered tour becomes a commentary production, and its camera follows the camera track — **[call]**

**Context:** a narrated tour of reelee-studio's Commentary screen had to be a *real commentary
film*, so that it opens and can be edited on the screen it tours
(`examples/reelee_studio_tour/`). A reelee Ken Burns film already has that shape: pictures over a
spoken recording. Two things were missing.

**Decision:**

- **The camera track drives the motion, through an injected strategy.** `render_plans` takes a
  `path_builder` (`PanelPlan -> BurnsPath`). The default, `index_path_builder`, is exactly what
  the target always rendered: one style/zoom per film, varied by position. `camera_path_builder`
  projects each step's `CameraKeyframe` onto a named burns move (`camera_move`: zoom > 1 pushes
  in, < 1 pulls out, 1 holds). It frames the move against the poster with `burns.resolve_move`,
  the resolver braidio's `video_cut.render` and the studio's move preview also call. The camera
  closes on the element a step is about (its focus rect, measured at capture). The default stays
  the old behaviour: an existing test pins it, and a changed default would silently re-frame
  every film already made with this target.
- **`to_production_manifest` writes braidio's `ProductionManifest` from the same plans.** Panel
  spans are the running sum of plan durations, moves are the plans' `CameraMove`s, and a
  narration beat starts with its panel. Nothing is re-estimated, so the records describe the film
  that was rendered. It declares `moves: "rendered"` (braidio's importer otherwise rewrites every
  move as `push_in`, a rule written for three legacy films whose recorded moves were never
  realised) and imports nothing from braidio, so it is testable wherever `reelee` imports.

**The sharp edge:** those panel records are true only if the film was rendered with
`camera_path_builder`. Render with the index builder and they describe a film nobody made. The
docstring says so. The alternative, having `to_production_manifest` render the film itself,
would merge two stages that re-run at different costs (a manifest is free, a render is minutes).

## D17. A tour can be filmed, not photographed: a timestamped screencast, cut by braidio — **[call]**

**Context:** the Commentary-screen tour (D16) was screenshots under a Ken Burns camera. What was
wanted was a video of someone clicking around. walkthru could already record (Playwright's WebM
screencast, D15's cursor), but that recording smears small interface text, and nothing tied it to
the narration: a command's latency shifts everything after it.

**Decision:**

- **`CdpScreencastRecorder`** records through Chrome DevTools' `Page.startScreencast`: JPEG
  frames at device resolution (`screencast_launch_args` forces the scale factor, so a 432×768
  phone viewport films at 1080×1920), each with a wall-clock timestamp. Video time 0 is when
  recording started. `stop()` builds a constant-rate schedule in Python (`cfr_schedule`: each
  output frame shows the latest screencast frame at or before its moment) and pipes it to
  ffmpeg.
- **`StepMarks`** (after `WallClockPacer` in the observer list) writes down when each step really
  began; `in_points` maps those into the recording; `overruns` names a step that outlasted its
  slot, whose tail a cut would lose.
- **The film is cut by braidio, not by walkthru.** Each step becomes a braidio *footage panel*
  (`Panel(footage=Footage(recording, in_s))`): it plays the recording from the step's observed
  start for exactly its narrated span. The narration is the timeline, the recording is the
  source, and a slow command costs a skipped instant between shots, never drift.
  `to_production_manifest(footage=FootageTrack(...))` records the same thing for the importer, so
  the studio's own re-render reproduces the film (checked: identical frames).
- **Gestures, not dispatches.** The screencast executor does what a person does — glide to the
  tab and click it, type the name, scroll — from a per-shot gesture list in the example, and
  falls back to the command only where no hand is visible. `install_synthetic_cursor(shape="touch")`
  draws a fingertip for phone recordings.

**The sharp edge, recorded because it cost a whole take:** the first encoder was an `ffconcat`
list with a `duration` per frame. The concat demuxer stretches an image shorter than its default
frame time, so a screencast arriving at 60 frames a second encoded ten seconds longer than it ran,
and every later cut slid off its narration. `test_the_schedule_is_exactly_as_long_as_the_recording_whatever_the_frame_rate`
and the ffmpeg duration test pin the replacement.

---

## D18. A cited source is a verified capture and a clip, not (yet) a Demo Document cue — **[call]**

[#40](https://github.com/reeleehq/walkthru/issues/40) asked for a quoted passage on a web page or PDF, highlighted in sync with narration. It ships as `walkthru.evidence`, a function API: `capture_passage(source, quote, *, out) -> Capture` and `render_highlight_clip(capture, out, *, duration, sweep)`.

- **Verification is part of the result.** `Capture.found` is true only when a check passed (`verified_by`: `dom`, `pdf-text` or `ocr`), and the type refuses rects on an unverified capture, so no caller can draw a highlight over text that was not confirmed. An unverified capture renders as a push-in with no marker.
- **Per-word boxes sit beside `rects`.** `Capture.words` is `WordBox(start, end, box)` per word, offsets into `matched`, on all three routes (a Range per word in the DOM; the PDF text layer's words; the OCR words), empty unless `found`. Offsets are into `matched` as that route builds it: the browser's `Range.toString()`, or the words joined by single spaces. `rects` stays the line bars; nothing that read `rects` changes.
- **A passage in the Demo Document is a locator strategy and a highlight shape, not a sixth cue.** `Locator.strategy` gains `passage` (`value` is the quote, `nth` the occurrence), resolved at run time by the same locate-and-verify procedure as `walkthru.evidence.html`; a passage that is hidden, covered or off screen is not found. The highlighter sweep is `HighlightCue(shape="marker")` (one bar per line of the passage; multiply on a light page, an amber wash with an underline on a dark one), because the cue-count guardrail (rule of three, issue #6) asks for three types sharing most of their handler code before a sixth exists and a marker is a highlight with a different shape; if a second kind of marker needs fields a ring does not, promote it then. Decided as recommended, unattended; reverting is one commit. Not yet in the GIF and reelee targets, which still draw only what they drew.
- **The DOM hit test is a caret test on the text itself**, at six points per box: `caretPositionFromPoint` must land in that very text node, inside the passage. An element test is too loose either way: "any element intersecting the range" accepts `body`, which is what a point over text clipped by `overflow: hidden` returns, and "the holding element or a descendant" accepts a curtain nested inside the quote's own element. A single centre point misses a bar over half a line. Tests pin each case. Text drawn invisibly inside the range (zero size, transparent) also fails: the page would read differently from the quote.
- **PDF matching is on whole words**, with hyphens dropped only where a line breaks; the window is fitted to the passage and rotated pages are mapped; a page counts as scanned when the union of its images covers it or it holds invisible text; OCR is searched only near the text layer's passage and must agree word for word, not just score high.
- **The browser half is a reusable seam** (`PASSAGE_LOCATE_JS` / `PASSAGE_VERIFY_JS` + `judge_passage`, ranges stored by key, scrolling optional), so a played demo can resolve a text target on a page it already drives, sync or async ([#41](https://github.com/reeleehq/walkthru/issues/41)).
- **Scanned PDF pages never use their text layer's boxes** (they can sit tens of pixels off the glyphs); the rendered window is re-read through an `ocr` seam (default `ocracy` + Tesseract, optional extra) and accepted only on a fuzzy match.
- **No schema change in v1.** A text-range target and a marker cue would touch the SSOT, the JSON Schema, the generated Zod and every cue renderer, for a caller that today wants a standalone clip to cut in. Deferred to [#41](https://github.com/reeleehq/walkthru/issues/41), together with deriving the sweep from narration word timings.
- **Outside the firewall, without an extra at import.** Vendors (Playwright, PyMuPDF, Pillow, ocracy) are imported inside the functions that use them, and the root re-exports `capture_passage`, `render_highlight_clip` and `Capture` lazily (PEP 562), so `import walkthru` stays pydantic-only; a subprocess test enforces it.

---

## D19. Python owns `play()`; TypeScript ships the schema and its types — **[deviation]**

**PLAN §2 originally said:** the live capture/play engine is TypeScript, over acture, and Python's `play()` is a mirror for headless runs. (The brief had a `play()` core in both languages.)

**Decision** ([#27](https://github.com/reeleehq/walkthru/issues/27)): Python's `play()`, `record()` and `iter_events()` are *the* engine. `acture-walkthru` ships the generated Zod schema and the inferred types, and no engine.

**Why:** the Python engine covers both modes and is tested, and the adapters that play and film a live browser (§D15, §D17) and draw cues on it (`walkthru/adapters/playwright/cues.py`) are built on it. A second engine would turn the event stream (`walkthru/core/events.py`) into a cross-language contract, with a spec, fixtures and a drift guard to keep.

**Consequences:**

- `events.py` stays a Python API, not a cross-language contract. The Demo Document is the only thing that crosses languages.
- `ts/` needs no core/adapter firewall of its own (§D6 planned one).
- Capture over acture (PLAN §5) is reached from Python, through the page. That adapter is not built.
- The npm package keeps its name, although it does less than the name suggests.

**Reopen if** a browser-native capture is needed: recording a person in an app that no Playwright session drives.

---

## Judgment calls deferred to issues

- Whether to register the Demo Document as a **`lacing` body schema** or stay
  ecosystem-independent — [#28](https://github.com/reeleehq/walkthru/issues/28): deferred, nothing
  is built.

These are tracked as issues — the project's permanent development memory.
