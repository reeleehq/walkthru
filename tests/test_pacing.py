"""Pacer tests: the wall-clock pacer sleeps each step to its authored absolute time.

Driven with a fake clock whose ``sleep`` is the only thing that advances time, so the pacer's
requested sleeps are exact and deterministic — no real wall time elapses.
"""

from __future__ import annotations

import asyncio

from walkthru.core.engine import play
from walkthru.observers import WallClockPacer

from tests.builders import make_minimal_demo
from tests.fakes import RecordingExecutor


class FakeClock:
    """A deterministic clock where only :meth:`sleep` advances time (recording every sleep)."""

    def __init__(self) -> None:
        self.t = 0.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


def _run(pacer: WallClockPacer, clock: FakeClock):
    # make_minimal_demo: step-1 [0,500), step-2 starts at 500 (hold 200), total_ms 1500.
    executor = RecordingExecutor()
    outcome = asyncio.run(play(make_minimal_demo(), executor, observers=[pacer]))
    return outcome, executor, clock


def test_pacer_sleeps_to_each_step_start_and_final_total():
    clock = FakeClock()
    outcome, executor, clock = _run(
        WallClockPacer(clock=clock.now, sleep=clock.sleep), clock
    )
    # step-1 starts at 0 (no sleep, elapsed already 0); step-2 at 500ms -> sleep 0.5s;
    # DemoEnd holds to total 1500ms, with 0.5s already elapsed -> sleep 1.0s.
    assert clock.slept == [0.5, 1.0]
    # Pacing does not disturb execution order/outcome.
    assert outcome.ok is True
    assert [c.id for c in executor.played] == ["app.open", "app.click"]


def test_speed_multiplier_scales_the_waits():
    clock = FakeClock()
    _run(WallClockPacer(clock=clock.now, sleep=clock.sleep, speed=2.0), clock)
    # At 2x: step-2 at 250ms -> 0.25s; final total 750ms with 0.25s elapsed -> 0.5s.
    assert clock.slept == [0.25, 0.5]


def test_non_positive_speed_is_rejected():
    for bad in (0, -1.0):
        try:
            WallClockPacer(speed=bad)
        except ValueError:
            pass
        else:  # pragma: no cover - guard
            raise AssertionError(f"speed={bad!r} should have raised ValueError")


def test_pacer_defaults_need_no_injection():
    # Constructing with defaults (time.monotonic / asyncio.sleep) must not require arguments.
    pacer = WallClockPacer()
    assert pacer is not None


def _gated_demo(*, hold_ms: int = 300):
    from walkthru.core.schema import (
        Command,
        CommandStep,
        DemoDocument,
        ElementReady,
        Locator,
        Section,
        Target,
        Timing,
    )

    chart = Target(primary=Locator(strategy="css", value="#chart"))
    return DemoDocument(
        id="gated",
        sections=[
            Section(
                id="s",
                steps=[
                    CommandStep(
                        id="open",
                        command=Command(id="app.open"),
                        timing=Timing(
                            duration_ms=500,
                            hold_after_ms=hold_ms,
                            wait_for=ElementReady(target=chart),
                        ),
                    ),
                    CommandStep(id="look", command=Command(id="app.look"), timing=Timing(duration_ms=1000)),
                ],
            )
        ],
    )


def _run_gated(gate_s: float):
    """Play the gated demo with a gate that takes ``gate_s`` of the fake clock; return the
    fake time each step's command ran at, and the time the run ended."""
    clock = FakeClock()
    ran: dict[str, float] = {}

    async def executor(command):
        ran[command.id] = clock.t

    async def waiter(condition):
        clock.t += gate_s  # the content takes this long to appear

    pacer = WallClockPacer(clock=clock.now, sleep=clock.sleep)
    asyncio.run(play(_gated_demo(), executor, observers=[pacer], waiter=waiter))
    return ran, clock.t


def test_a_late_gate_shifts_the_rest_of_the_schedule_by_its_wait():
    # #18: the gate opens 2.0 s in, 1.5 s after the step's authored end (0.5 s); the hold
    # (the settle after the content appeared) and the next step keep their lengths
    ran, end = _run_gated(2.0)
    assert ran["app.look"] == 2.0 + 0.3  # the gate's opening + the hold
    assert end == 2.0 + 0.3 + 1.0  # the last step keeps its authored length


def test_an_early_gate_changes_nothing():
    ran, end = _run_gated(0.2)  # open before the step's authored end: the authored schedule
    assert ran["app.look"] == 0.8 and end == 1.8


def _run_gated_with(gate_s: float, *, command_s: float = 0.0, fail: bool = False, speed: float = 1.0):
    clock = FakeClock()
    ran: dict[str, float] = {}

    async def executor(command):
        ran[command.id] = clock.t
        if command.id == "app.open":
            clock.t += command_s  # the gated step's command itself takes this long
        if fail and command.id == "app.open":
            raise RuntimeError("the page did not load")

    async def waiter(condition):
        clock.t += gate_s

    pacer = WallClockPacer(clock=clock.now, sleep=clock.sleep, speed=speed)
    asyncio.run(play(_gated_demo(), executor, observers=[pacer], waiter=waiter))
    return ran, clock.t


def test_a_failed_gated_command_shifts_nothing():
    # the engine skips the gate of a command that raised: no gate time, the authored schedule
    ran, end = _run_gated_with(2.0, command_s=2.0, fail=True)
    assert ran["app.look"] == 2.0 and end == 2.0  # caught up, as after any slow step


def test_only_the_gate_s_wait_shifts_not_a_slow_command():
    # a 1.0 s command (0.5 s past its slot) then a 1.0 s gate: only the gate's 1.0 s is added,
    # so the schedule runs 1.0 s late, and the command's own overrun is caught up as usual
    ran, end = _run_gated_with(1.0, command_s=1.0)
    assert ran["app.look"] == 2.0 and end == 0.8 + 1.0 + 1.0


def test_the_shift_scales_with_speed():
    ran, end = _run_gated_with(2.0, speed=2.0)  # at 2x the step ends at 0.25 s, the hold is 0.15 s
    assert ran["app.look"] == 2.0 + 0.15 and end == 2.15 + 0.5


def test_two_late_gates_each_shift_the_rest():
    from walkthru.core.schema import Command, CommandStep, DemoDocument, ElementReady, Locator, Section, Target, Timing

    gate = ElementReady(target=Target(primary=Locator(strategy="css", value="#x")))
    doc = DemoDocument(id="two", sections=[Section(id="s", steps=[
        CommandStep(id=f"s{i}", command=Command(id=f"app.{i}"), timing=Timing(duration_ms=500, wait_for=gate))
        for i in range(3)
    ])])  # fmt: skip
    clock = FakeClock()
    ran: dict[str, float] = {}

    async def executor(command):
        ran[command.id] = clock.t

    async def waiter(condition):
        clock.t += 1.0

    asyncio.run(play(doc, executor, observers=[WallClockPacer(clock=clock.now, sleep=clock.sleep)], waiter=waiter))
    assert ran == {"app.0": 0.0, "app.1": 1.0, "app.2": 2.0}  # each gate opens 0.5 s past its step
    assert clock.t == 3.0
