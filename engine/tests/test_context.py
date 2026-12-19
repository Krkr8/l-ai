import asyncio
from collections.abc import Callable

from conftest import Check, World
from l_ai.context import CUT, shorten, tokens

Live = Callable[[Check], None]
FILLER = "We talked about many ordinary things that day, and some of them mattered. " * 12


def test_a_chat_longer_than_the_model_still_works(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("small")
        # As if it had been written with a larger model: about ten times what this one holds.
        parent = None
        for number in range(60):
            parent = world.engine.chats.add(
                page.chat, parent, "person", "done", [("text", f"Remember secret-{number}. {FILLER}", None)]
            )
            parent = world.engine.chats.add(page.chat, parent, "assistant", "done", [("text", "I will.", None)])
        await page.load()
        assert len(page.messages) == 120
        await world.send(page, "Which secrets do you know?")
        await page.until(lambda: len(page.messages) == 122)
        reply = await page.finished()
        assert reply["state"] == "done", reply
        for number in (0, 31, 59):
            assert f"secret-{number}" in page.text()
        assert reply["parts"][0]["data"] == {"what": "summing_up", "state": "done"}
        assert len(page.messages) == 122  # the chat itself stays complete
        assert all(len(str(entry["body"])) / 3.4 < 4096 * 1.1 for entry in world.models.log)

        asked = len(world.models.log)
        await world.send(page, "And now?")
        await page.until(lambda: len(page.messages) == 124)
        reply = await page.finished()
        assert "secret-0" in page.text()
        assert len(world.models.log) == asked + 1  # the summary is used again, not made again
        assert [part["kind"] for part in reply["parts"]] == ["text"]

    live(check)


def test_one_huge_message_is_used_in_part(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("small")
        await world.send(page, f"secret-1 {FILLER * 40} secret-2")
        assert (await page.finished())["state"] == "done"
        assert page.text() == "I can see secret-1, secret-2."

    live(check)


def test_a_model_that_holds_less_than_we_think(live: Live) -> None:
    async def check(world: World) -> None:
        sources = world.engine.store.setting("sources")
        for source in sources:
            source["models"][-1]["limit"] = 60_000
        world.engine.store.set("sources", sources)
        page = await world.chat("small")
        await world.send(page, f"secret-1 {FILLER * 60} secret-2")
        assert (await page.finished())["state"] == "done"
        assert page.text() == "I can see secret-1, secret-2."

    live(check)


def test_shortening_keeps_both_ends() -> None:
    text = "start " + "word " * 5000 + "end"
    short = shorten(text, 500)
    assert tokens(short) <= 520
    assert short.startswith("start")
    assert short.endswith("end")
    assert CUT in short
    assert shorten("short", 500) == "short"
    assert tokens("مرحبا كيف حالك اليوم") > tokens("hello how are you today")


def test_asyncio_is_not_blocked_by_counting() -> None:
    async def go() -> float:
        loop = asyncio.get_running_loop()
        start = loop.time()
        tokens("x" * 1_000_000)
        return loop.time() - start

    assert asyncio.run(go()) < 0.5
