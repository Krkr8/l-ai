"""The first call of a tool after a start: nothing stands still while the MCP library is loaded."""

import asyncio
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import Check, World
from l_ai.outcomes import loaded
from test_dealing import cards, decide

Live = Callable[[Check], None]


def test_what_comes_with_l_ai_works_without_the_library(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("l_ai.link", "l_ai.signing", "mcp"):
        monkeypatch.setitem(sys.modules, name, None)  # whoever asks for it fails

    async def check(world: World) -> None:
        page = await world.chat("doer")
        await world.send(page, 'call set_reminder {"text": "Water the plants", "in_minutes": 60}')
        reply = await page.finished()
        if waiting := cards(page):
            await decide(world, waiting[-1], True)
            await page.until(lambda: page.messages[-1]["state"] == "done")
            reply = page.messages[-1]
        assert [one["text"] for one in world.engine.reminders.all()] == ["Water the plants"], reply

    live(check)


def test_others_go_on_while_it_is_loaded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """From a slow disk it takes seconds."""
    (tmp_path / "large_library.py").write_text("import time\ntime.sleep(0.4)\n")
    monkeypatch.syspath_prepend(tmp_path)

    async def run() -> None:
        longest, last = 0.0, time.monotonic()

        async def watch() -> None:
            nonlocal longest, last
            while True:
                await asyncio.sleep(0.01)
                now = time.monotonic()
                longest, last = max(longest, now - last), now

        watching = asyncio.create_task(watch())
        await asyncio.gather(loaded("large_library"), loaded("large_library"))
        assert "large_library" in sys.modules
        assert longest < 0.2
        watching.cancel()

    asyncio.run(run())


def test_two_that_sign_in_at_once_share_what_they_know(live: Live) -> None:
    async def check(world: World) -> None:
        connectors = world.engine.connectors
        one, other = await asyncio.gather(connectors._sign(), connectors._sign())
        assert one is other

    live(check)
