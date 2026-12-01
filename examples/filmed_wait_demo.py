"""Film a page whose content arrives late: navigate, wait for it, hold, record, export (issue #18).

The milestone's worked example. A page draws its chart a few seconds after it loads (later than the step that opens it lasts), then
animates it before it settles: a fixed sleep either wastes footage or films a blank screen. The
Demo Document says what the film needs instead — the ``open`` step's ``waitFor`` is an
:class:`~walkthru.ElementReady` gate on the chart, and its ``holdAfterMs`` covers the settle —
and :func:`~walkthru.adapters.playwright.film_document` plays it on a real headless Chromium,
paced in real time, with the default ``PlaywrightCommandPlayer`` (act), ``PlaywrightReadinessWaiter``
(wait) and ``CdpScreencastRecorder`` (record). The recording is then exported through a
``RenderTarget`` (:class:`~walkthru.adapters.gif.GifRenderTarget`, which re-frames it along the
document's camera track).

The script checks its own film, as ``capture_demo.py`` checks its round trip: at the in-point
of the step after the gate, the frame shows the chart (its colour is on screen). It films the
same document once more without the gate, to show what the gate is for: there the chart is not
yet on screen at that moment.

Needs the ``playwright`` extra, a Playwright Chromium (``playwright install chromium``) and
``ffmpeg``/``ffprobe``; without them it says what is missing and exits cleanly. Run it::

    python examples/filmed_wait_demo.py [out_dir]
"""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from walkthru import (
    Anchor,
    CalloutCue,
    Command,
    CommandStep,
    DemoDocument,
    ElementReady,
    Locator,
    Section,
    Target,
    Timing,
    Tracks,
)

#: How long after load the page draws its chart, and how long it then animates (ms).
CHART_DELAY_MS = 2500
CHART_SETTLE_MS = 600
#: The chart's colour, looked for in the filmed frame.
CHART_RGB = (220, 40, 40)

PAGE = f"""<!doctype html><html><body style="margin:0;font:20px sans-serif;background:#fff">
<h1 style="margin:16px">Quarterly report</h1>
<script>
setTimeout(() => {{
  const c = document.createElement('div');
  c.id = 'chart';
  c.style.cssText = 'margin:16px;height:120px;width:20px;transition:width {CHART_SETTLE_MS}ms ease-out;'
    + 'background:rgb({CHART_RGB[0]},{CHART_RGB[1]},{CHART_RGB[2]})';
  document.body.appendChild(c);
  requestAnimationFrame(() => requestAnimationFrame(() => {{ c.style.width = '400px'; }}));
}}, {CHART_DELAY_MS});
</script></body></html>"""

CHART = Locator(strategy="css", value="#chart")
#: What Playwright says when its browser is not installed, or cannot start on this host.
BROWSER_MISSING = ("Executable doesn't exist", "playwright install", "missing dependencies")


def demo_document(url: str, *, gated: bool = True) -> DemoDocument:
    """Open the page and point at its chart; ``gated``: wait for the chart before going on."""
    open_timing = Timing(
        duration_ms=300,
        wait_for=ElementReady(target=Target(primary=CHART), timeout_ms=10_000) if gated else None,
        hold_after_ms=CHART_SETTLE_MS + 200,  # "appeared" is the gate; the settle is a hold
    )
    return DemoDocument(
        id="filmed-wait",
        sections=[
            Section(
                id="report",
                steps=[
                    CommandStep(
                        id="open",
                        command=Command(id="page.goto", params={"url": url}),
                        timing=open_timing,
                    ),
                    CommandStep(
                        id="look",
                        command=Command(id="page.hover", params={"selector": "h1"}),
                        timing=Timing(duration_ms=1200),
                    ),
                ],
            )
        ],
        tracks=Tracks(
            cues=[
                CalloutCue(
                    id="chart-callout",
                    anchor=Anchor(step_id="look"),
                    text="Revenue is up",
                    target=Target(primary=CHART),
                )
            ]
        ),
    )


async def film(document: DemoDocument, out: Path):
    """Film ``document`` in headless Chromium into ``out`` (an mp4)."""
    from playwright.async_api import async_playwright

    from walkthru.adapters.playwright import film_document, screencast_launch_args

    async with async_playwright() as pw:
        # muted: headless means no window, not no sound
        browser = await pw.chromium.launch(args=[*screencast_launch_args(1.0), "--mute-audio"])
        page = await browser.new_page(viewport={"width": 640, "height": 360})
        try:
            return await film_document(document, page, out, fps=10, stop_on_error=False)
        finally:
            await browser.close()


def chart_on_screen(video: Path, at_s: float) -> bool:
    """Whether the frame ``at_s`` seconds into ``video`` shows the chart's colour."""
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{at_s:.3f}", "-i", str(video), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    r0, g0, b0 = CHART_RGB
    hits = sum(
        1
        for i in range(0, len(raw) - 2, 3)
        if abs(raw[i] - r0) < 40 and abs(raw[i + 1] - g0) < 40 and abs(raw[i + 2] - b0) < 40
    )
    return hits > 200  # a few hundred pixels of the bar, not a stray anti-aliased edge


def missing_requirements() -> list[str]:
    missing = [tool for tool in ("ffmpeg", "ffprobe") if shutil.which(tool) is None]
    try:
        import playwright.async_api  # noqa: F401
    except ImportError:
        missing.append("the playwright extra (pip install 'walkthru[playwright]')")
    return missing


async def main(out_dir: Path) -> int:
    from walkthru.adapters.gif import GifRenderTarget

    missing = missing_requirements()
    if missing:
        print(f"skipped: needs {', '.join(missing)}")
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    page = out_dir / "report.html"
    page.write_text(PAGE)
    try:
        gated = await film(demo_document(page.as_uri()), out_dir / "gated.mp4")
    except Exception as e:  # noqa: BLE001 - a browser that cannot start is the common case
        if any(s in str(e) for s in BROWSER_MISSING):
            print(f"skipped: needs a Playwright Chromium that starts ({str(e).splitlines()[0][:120]})")
            return 0
        raise
    ungated = await film(demo_document(page.as_uri(), gated=False), out_dir / "ungated.mp4")

    look_gated, look_ungated = gated.in_points["look"], ungated.in_points["look"]
    shown = chart_on_screen(gated.recording.uri, look_gated + 0.1)
    shown_ungated = chart_on_screen(ungated.recording.uri, look_ungated + 0.1)
    print(f"gated:   'look' starts {look_gated:.2f} s in; chart on screen: {shown}")
    print(f"ungated: 'look' starts {look_ungated:.2f} s in; chart on screen: {shown_ungated}")
    gif = await GifRenderTarget(gated.recording.uri, out_dir / "gated.gif", fps=10).export(
        demo_document(page.as_uri())
    )
    print(f"exported: {Path(gif.uri).name} ({Path(gif.uri).stat().st_size} bytes)")
    if not (gated.outcome.ok and shown and not shown_ungated and gated.missed_cues == ()):
        print("FAILED: the gate did not hold the film until the chart was on screen")
        return 1
    print(f"films in {out_dir}")
    print("Gate verified: the film waited for the chart")
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="walkthru-film-"))
    sys.exit(asyncio.run(main(target)))
