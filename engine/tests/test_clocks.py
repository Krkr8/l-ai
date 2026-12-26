"""The clocks of reminders and scheduled messages run as long as L-Ai does, whatever goes wrong on the way."""

import asyncio
from collections.abc import Callable

import pytest

from conftest import Check, World

Live = Callable[[Check], None]


@pytest.mark.parametrize("which", ["reminders", "scheduled"])
@pytest.mark.parametrize("fails", ["look", "_pause"])
def test_a_clock_goes_on_after_a_mistake(
    live: Live, which: str, fails: str, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def check(world: World) -> None:
        clock = getattr(world.engine, which)
        tries = 0

        def broken() -> None:
            nonlocal tries
            tries += 1
            raise OSError("the disk is full")

        with monkeypatch.context() as broke:
            broke.setattr(clock, "_pause", lambda: 0.05)  # something is due
            broke.setattr(clock, fails, broken)
            clock._changed.set()
            await asyncio.sleep(0.5)
        assert tries == 1, "it doesn't try again at once: that would only fill the log"
        assert "the disk is full" in caplog.text
        looked = asyncio.Event()
        monkeypatch.setattr(clock, "look", looked.set)
        clock._changed.set()
        await asyncio.wait_for(looked.wait(), 2)

    live(check)


@pytest.mark.parametrize("which", ["reminders", "scheduled"])
def test_a_clock_that_sleeps_only_looks_now_and_then(live: Live, which: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Something may be due here while the window shows another computer."""

    async def check(world: World) -> None:
        clock = getattr(world.engine, which)
        asked = 0

        def asleep() -> bool:
            nonlocal asked
            asked += 1
            return True

        monkeypatch.setattr(clock, "_pause", lambda: 0.05)
        monkeypatch.setattr(clock, "asleep", asleep)
        clock._changed.set()
        await asyncio.sleep(0.5)
        assert asked == 1

    live(check)
