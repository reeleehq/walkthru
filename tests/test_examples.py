"""The ``examples/`` scripts must keep running — they are executable documentation.

Each example is run as a subprocess exactly as a reader would (``python examples/<name>.py``),
asserting a clean exit and a sentinel line of output. This guards against the examples drifting
out of sync with the public API (a renamed export or changed signature breaks them here, in CI,
rather than silently in the README). The examples are pure-core, so this needs no optional
dependency — except ``filmed_wait_demo.py`` (#18), which films a real headless Chromium and skips
itself where Playwright, its browser or ffmpeg is missing.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


@pytest.mark.parametrize(
    ("script", "sentinel"),
    [
        ("generative_demo.py", "Outcome: ok=True, steps_run=2"),
        ("capture_demo.py", "Round-trip verified"),
        # the authoring half of the studio tour is pure core; capturing it needs a live studio
        ("reelee_studio_tour/studio_tour.py", "shots in 7 sections"),
    ],
)
def test_example_runs(script: str, sentinel: str) -> None:
    path = EXAMPLES_DIR / script
    result = subprocess.run(
        [sys.executable, str(path)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, (
        f"{script} exited {result.returncode}:\n{result.stderr}"
    )
    assert sentinel in result.stdout, (
        f"{script} missing sentinel {sentinel!r}:\n{result.stdout}"
    )


def test_the_filmed_wait_example_films_the_chart_once_it_is_there(tmp_path) -> None:
    """#18's worked example on a real headless Chromium: navigate, wait for an element that
    arrives late, hold, film, export. It checks its own film (the chart is on screen when the
    step after the gate starts, and is not without the gate); where Playwright, its Chromium or
    ffmpeg is missing it says so and exits cleanly, and this test skips."""
    result = subprocess.run(
        [sys.executable, str(EXAMPLES_DIR / "filmed_wait_demo.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, f"exited {result.returncode}:\n{result.stdout}\n{result.stderr}"
    if result.stdout.startswith("skipped:"):
        pytest.skip(result.stdout.strip())
    assert "Gate verified: the film waited for the chart" in result.stdout, result.stdout
    assert (tmp_path / "gated.mp4").stat().st_size > 0 and (tmp_path / "gated.gif").exists()
