# walkthru examples

Two runnable scripts, one per mode, sharing one data model and one engine. Both are
**pure core** — they import only `walkthru` (which depends only on Pydantic), so they run
straight after `pip install walkthru` (or `pip install -e .` in this repo) with no optional
adapters and no ffmpeg.

```bash
python examples/generative_demo.py
python examples/capture_demo.py
```

## `generative_demo.py` — author a document, play it

The author supplies a Demo Document (commands + cues + narration); [`play()`](../walkthru/core/engine.py)
walks it, calls an `executor` for each command, and emits a lifecycle event stream that
observers subscribe to. The script then shows the **renderer hand-off**: the frozen JSON
projection a renderer consumes, and WebVTT captions derived from the narration track.

Demonstrates: authoring from the top-level `walkthru` facade · a command/beat mix · highlight
and callout cues anchored by `(stepId, localOffsetMs)` · a logging observer ·
`to_json` + `narration_to_webvtt`.

## `capture_demo.py` — record a human, replay it

Capture mode inverts the driver: a human operates the app, each command is observed *after the
fact* as a `CommandInvocation`, and [`record()`](../walkthru/core/engine.py) assembles those
into the **same** Demo Document — emitting the **same** lifecycle events, so observers behave
identically. The script then replays the captured document through `play()` and asserts the
replay reproduces the captured commands exactly.

Demonstrates: the two modes are **inverses over one data model** — capture → document → play
round-trips losslessly.

## `filmed_wait_demo.py` — film a page whose content arrives late (issue #18)

The generative path end to end, on a real headless Chromium: a Demo Document that **navigates**,
**waits** for an element that appears seconds later (`timing.waitFor: ElementReady`), **holds**
while it settles (`holdAfterMs`), is **filmed** by `film_document` (the Playwright command player,
readiness waiter and CDP screencast recorder) and **exported** as a GIF by `GifRenderTarget`. It
checks its own film: the chart is on screen when the next step starts, and is not when the same
document is filmed without the gate.

```bash
# needs the playwright extra, a Playwright Chromium (`playwright install chromium`) and ffmpeg
python examples/filmed_wait_demo.py out/
```

Without Playwright, its Chromium or ffmpeg it says what is missing and exits cleanly.

## Where the real adapters plug in

These examples use an in-memory `executor` and a fixed invocation stream so they stay
dependency-free. In a live run those seams are for adapters behind the
[ports](../walkthru/ports/__init__.py): the executor by `acture`'s `registry.dispatch` or a
Playwright `page`; the capture stream by an `ActionRecorder` tapping the live command bus (none ships yet); the
JSON hand-off by the [`reelee` render target](../walkthru/ecosystem/reelee/render_target.py)
for an actual Ken Burns video. Swapping any of them requires no change to the core or to these
documents — that is the whole point of the firewall (see [`PLAN.md`](../PLAN.md) §2, §3.4).

## `reelee_studio_tour/` — a real tour, rendered as a commentary film

Not pure core: it drives a live reelee-studio in Chrome through the studio's acture commands, voices
the narration with ElevenLabs, renders with the reelee Ken Burns target (the camera closing on what
each step is about), and packages the result as a commentary production that opens in the studio it
tours. Its authoring half, `studio_tour.py`, is pure core and runs in the test suite. See its
[README](./reelee_studio_tour/README.md).

