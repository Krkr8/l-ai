"""What a reply took: tokens, how fast they came, and what it cost when the provider says so."""

from collections.abc import Callable
from typing import Any

import pytest

from conftest import Check, World
from test_clouds import with_models
from test_dealing import cards, decide
from test_sources import ask, connect

Live = Callable[[Check], None]


@pytest.mark.parametrize("kind", ["openai", "anthropic", "address"])
def test_a_reply_says_what_it_took(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat("fast", kind)
        await world.send(page, "Hello")
        usage = (await page.finished())["usage"]
        assert (usage["read"], usage["written"]) == (100, 20)
        away = kind != "address"
        assert ("seconds" in usage) is not away, "how fast a cloud is depends on the way to it"
        assert "cost" not in usage, "nobody said that, so nobody guesses"
        assert page.messages[0]["usage"] is None
        assert (await world.http.get(f"/api/chats/{page.chat}")).json()["messages"][-1]["usage"] == usage

    live(check)


@pytest.mark.parametrize("kind", ["address", "ollama"])
def test_the_speed_is_the_one_the_program_says(live: Live, kind: str) -> None:
    """A call of a tool arrives as one piece, so whoever only looks at the clock sees a million words a second."""

    async def check(world: World) -> None:
        model = "fake-address/tools"
        if kind == "ollama":
            model = (await connect(world, kind="ollama"))["source"]["id"] + "/tools:latest"
        reply = await ask(world, model, "How fast are you?")
        assert reply["usage"] == {"read": 200, "written": 40, "seconds": pytest.approx(1.0)}, "both rounds together"

    live(check)


def test_no_speed_where_a_part_of_it_is_unknown(live: Live) -> None:
    async def check(world: World) -> None:
        reply = await ask(world, "fake-address/tools")
        assert reply["usage"] == {"read": 200, "written": 40}

    live(check)


def test_openrouter_says_what_it_cost(live: Live) -> None:
    async def check(world: World) -> None:
        reply = await ask(world, await with_models(world, "openrouter", "tools") + "tools")
        assert reply["usage"] == {"read": 200, "written": 40, "cost": pytest.approx(0.0025)}, "both rounds together"

    live(check)


def test_it_goes_on_counting_after_a_question(live: Live) -> None:
    async def check(world: World) -> None:
        await world.connect("tasks")
        page = await world.chat("doer")
        await world.send(page, 'call tasks_create_task {"title": "Buy milk"}')
        await page.finished()
        await decide(world, cards(page)[-1], True)
        await page.until(lambda: page.messages[-1]["state"] == "done")
        assert page.messages[-1]["usage"]["written"] == 40

    live(check)


@pytest.mark.parametrize("model", ["cut-off", "wrong-key"])
def test_without_an_end_nothing_is_said(live: Live, model: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat(model)
        await world.send(page, "Hello")
        assert (await page.finished())["usage"] is None

    live(check)


def test_a_strange_count_is_left_out() -> None:
    from l_ai.models import Ended
    from l_ai.replies import took

    assert took(Ended("done", None, None), 1.0) == {}
    assert took(Ended("done", 5, 7), None) == {"read": 5, "written": 7}
    odd: Any = Ended("done", 5, "many", cost=float("nan"))  # type: ignore[arg-type]
    assert took(odd, 2.0) == {"read": 5}
    assert took(Ended("done", 5, 7, seconds=0.5), 2.0) == {"read": 5, "written": 7, "seconds": 0.5}
    assert took(Ended("done", 5, 7, seconds=-1), 2.0) == {"read": 5, "written": 7, "seconds": 2.0}
