"""How each cloud is asked to think, and what it needs back when its model uses tools meanwhile."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest

from conftest import Check, World
from l_ai import providers
from l_ai.models import Ended, Image, ModelProblem, Piece, Request, Text, Thought, Tool, ToolCall, Turn, base
from l_ai.models.anthropic import Anthropic
from l_ai.models.openai import OpenAI, _pieces
from l_ai.models.responses import Responses
from test_sources import ask, connect, said

Live = Callable[[Check], None]
CLOUDS = {"openai": "gpt-6-", "google": "", "openrouter": "", "deepseek": ""}
LOOK_UP = Tool("look_up", "Looks something up", {"type": "object", "properties": {"words": {"type": "string"}}})


@pytest.fixture(autouse=True)
def nothing_was_refused_before() -> None:
    base.refused.clear()


async def with_models(world: World, kind: str, *names: str) -> str:
    source: dict[str, Any] = (await connect(world, kind=kind, key="good-key"))["source"]
    names = tuple(CLOUDS[kind] + name for name in names)
    (await world.http.patch(f"/api/sources/{source['id']}", json={"models": names})).raise_for_status()
    return f"{source['id']}/{CLOUDS[kind]}"


def cloud(world: World) -> str:
    return world.engine.sources.addresses["openai"]


def asked(world: World, at: int = -1) -> dict[str, Any]:
    """What the cloud got, in its own language."""
    entry = world.models.log[at]
    found: dict[str, Any] = entry.get("asked") or entry["body"]
    return found


@pytest.mark.parametrize("kind", CLOUDS)
def test_its_thoughts_are_shown(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        model = await with_models(world, kind, "thinking") + "thinking"
        shown = next(one for one in world.engine.sources.as_data() if one["kind"] == kind and one["name"] != "Fake")
        assert shown["models"][0]["thinks"], "the page offers the choice"
        reply = await ask(world, model)
        assert said(reply, "thought").startswith("Let me think about this. Six times seven is 42.")
        assert said(reply) == "The answer is 42."
        before = asked(world)
        await ask(world, model, think=False)
        assert asked(world) != before
        match kind:
            case "openai":
                assert before["reasoning"] == {"effort": "medium", "summary": "auto"}
                assert asked(world)["reasoning"]["effort"] == "low"
            case "google":
                assert before["extra_body"]["google"]["thinking_config"]["include_thoughts"] is True
                assert asked(world)["reasoning_effort"] == "low" and "extra_body" not in asked(world)
            case "openrouter":
                assert (before["reasoning"], asked(world)["reasoning"]) == ({"enabled": True}, {"enabled": False})
            case "deepseek":
                assert (before["thinking"], asked(world)["thinking"]) == ({"type": "enabled"}, {"type": "disabled"})

    live(check)


@pytest.mark.parametrize("kind", CLOUDS)
def test_it_can_use_tools_while_it_thinks(live: Live, kind: str) -> None:
    """The pretend clouds refuse what the real ones refuse: thoughts and signatures that don't come back."""

    async def check(world: World) -> None:
        await world.connect("tasks")
        reply = await ask(world, await with_models(world, kind, "tools") + "tools", "Roses")
        assert reply["state"] == "done", reply
        assert "The tool said: There is no tool called look_up." in said(reply)
        assert said(reply, "thought")

    live(check)


def test_openai_keeps_nothing(live: Live) -> None:
    async def check(world: World) -> None:
        await ask(world, await with_models(world, "openai", "thinking") + "thinking")
        assert asked(world)["store"] is False

    live(check)


def test_models_that_were_added_before_are_known_by_their_names() -> None:
    def thinks(kind: str, *names: str) -> list[bool]:
        return [providers.thinks(kind, {"name": name}) for name in names]

    assert all(thinks("openai", "gpt-5", "gpt-5.2-mini", "gpt-6-sol", "gpt-6.1", "o3", "o4-mini", "gpt-10"))
    assert not any(thinks("openai", "gpt-4.1", "gpt-4o", "gpt-5-chat-latest", "chatgpt-4o-latest", "echo"))
    assert all(thinks("google", "gemini-2.5-flash", "gemini-3-pro-preview", "gemini-4-flash"))
    assert not any(thinks("google", "gemini-2.0-flash", "gemma-4-27b-it"))
    assert thinks("deepseek", "deepseek-chat") == [True]
    assert thinks("openrouter", "maker/model") == thinks("address", "gpt-6") == [False]
    assert not providers.thinks("google", {"name": "gemini-3-pro", "thinks": False}), "the list knows better"


def test_a_model_that_always_thinks_is_told_to_do_little_of_it() -> None:
    about = {"name": "a/b", "thinks": True, "always": True, "least": "minimal"}
    assert providers.thinking("openrouter", about).off[0] == {"reasoning": {"effort": "minimal"}}
    assert providers.thinking("openrouter", {**about, "always": False}).off[0] == {"reasoning": {"enabled": False}}


def test_the_facts_about_a_model_are_renewed_with_the_list(live: Live) -> None:
    async def check(world: World) -> None:
        await with_models(world, "openrouter", "tools")
        source = next(one for one in world.engine.sources.all() if one["kind"] == "openrouter")
        old = {"name": "tools", "label": "Tools", "limit": 1000, "sees": True, "away": True}
        world.engine.sources._change(source["id"], models=[old, {**old, "name": "gone"}])
        await world.http.get(f"/api/sources/{source['id']}/models")
        tools, gone = world.engine.sources._source(source["id"])["models"]
        assert (tools["thinks"], tools["always"], tools["least"], tools["most"]) == (True, True, "low", 20_000)
        assert gone["name"] == "gone", "what isn't in the list any more isn't taken away"

    live(check)


# --- room for the thoughts


async def everything(pieces: AsyncIterator[Piece]) -> list[Piece]:
    return [piece async for piece in pieces]


def request(**more: Any) -> Request:
    return Request("Be kind.", (Turn("person", "Hello"),), **more)


def test_thoughts_get_room_of_their_own(live: Live) -> None:
    """They count as part of the answer. Without this, a short title would end before its first word."""

    async def check(world: World) -> None:
        at, room = cloud(world), providers.ROOM_TO_THINK
        title = request(most=300, think=False)
        for name, most in (("gpt-6-echo", 300 + room), ("echo", 300)):
            await everything(
                Responses(at, name, 128_000, "k", providers.thinking("openai", {"name": name})).answer(title)
            )
            assert (asked(world)["max_output_tokens"], "reasoning" in asked(world)) == (most, most > 300)
        claude = Anthropic("echo", 200_000, "k", most=64_000, address=at, room=room)
        await everything(claude.answer(title))
        assert asked(world)["max_tokens"] == 300 + room
        seek = OpenAI(at, "echo", 128_000, "k", 10_000, providers.thinking("deepseek", {"name": "echo"}))
        for think, most in ((True, 10_000), (False, 300)):
            await everything(seek.answer(request(most=300, think=think)))
            assert asked(world)["max_tokens"] == most, "never more than it can"

    live(check)


def test_the_room_is_kept_free_when_a_chat_grows_long(live: Live) -> None:
    async def check(world: World) -> None:
        model = await with_models(world, "openai", "thinking") + "thinking"
        assert world.engine.sources.find(model).limit == 8192 * 3 // 4, "the pretend cloud has little of it"
        assert providers.thinking("openai", {"name": "gpt-6", "limit": 128_000}).room == providers.ROOM_TO_THINK
        assert world.engine.sources.find("fake-address/echo").limit == 32_000

    live(check)


# --- when a cloud refuses


def test_an_account_that_may_not_see_thoughts_gets_its_answer(live: Live) -> None:
    async def check(world: World) -> None:
        about = providers.thinking("openai", {"name": "gpt-6-x"})
        model = Responses(cloud(world), "gpt-6-unverified-thinking", 128_000, "k", about)
        found = await everything(model.answer(request()))
        assert "".join(one.text for one in found if isinstance(one, Text)) == "The answer is 42."
        assert [one["asked"]["reasoning"] for one in world.models.log] == [
            {"effort": "medium", "summary": "auto"},
            {"effort": "medium"},
        ]
        await everything(model.answer(request(think=False)))
        assert len(world.models.log) == 3, "it is remembered what was refused"

    live(check)


def test_other_complaints_are_not_tried_again(live: Live) -> None:
    async def check(world: World) -> None:
        about = providers.thinking("openai", {"name": "gpt-6-x"})
        for name, kind in (("wrong-key", "wrong_key"), ("no-credit", "no_credit"), ("overloaded", "overloaded")):
            before = len(world.models.log)
            with pytest.raises(ModelProblem) as problem:
                await everything(Responses(cloud(world), f"gpt-6-{name}", 128_000, "k", about).answer(request()))
            assert (problem.value.kind, len(world.models.log)) == (kind, before + 1)

    live(check)


def test_ways_one_after_the_other() -> None:
    tried: list[str] = []

    async def ask(way: str) -> AsyncIterator[Piece]:
        tried.append(way)
        if way in ("a", "b"):
            raise ModelProblem("no_credit", "You requested up to 33192 tokens. Try fewer max_tokens.")
        yield Text("It begins")
        raise ModelProblem("failed", "The reasoning broke off")

    async def check() -> None:
        found = []
        with pytest.raises(ModelProblem):
            async for piece in base.first_that_works(("here", "it"), ["a", "b", "c", "d"], ask):
                found.append(piece)
        assert (found, tried) == ([Text("It begins")], ["a", "b", "c"]), "nothing is said twice"

    asyncio.run(check())


# --- the language of OpenAI's responses


@pytest.mark.parametrize(
    ("name", "kind"),
    [("cut-off", "cut_off"), ("error-inside", "failed"), ("broken-json", "broken"), ("rate-limit", "too_fast")],
)
def test_what_can_go_wrong_there(live: Live, name: str, kind: str) -> None:
    async def check(world: World) -> None:
        with pytest.raises(ModelProblem) as problem:
            await everything(Responses(cloud(world), name, 128_000, "k", base.Thinking()).answer(request()))
        assert problem.value.kind == kind

    live(check)


def test_everything_that_is_said_there(live: Live) -> None:
    async def check(world: World) -> None:
        about = providers.thinking("openai", {"name": "gpt-6-x"})
        model = Responses(cloud(world), "gpt-6-tools", 128_000, "k", about)
        picture = Image("image/png", "aGk=")
        turns = (Turn("person", "Before"), Turn("assistant", "Yes?"), Turn("person", "Look: \ufffc", (picture,)))
        first = await everything(model.answer(Request("Be kind.", turns, (LOOK_UP,))))
        call = next(one for one in first if isinstance(one, ToolCall))
        ended = first[-1]
        assert isinstance(ended, Ended)
        assert (call.name, ended.why, ended.read, ended.written) == ("look_up", "tools", 100, 20)
        sent = asked(world)
        assert sent["instructions"] == "Be kind."
        assert sent["input"] == [
            {"role": "user", "content": [{"type": "input_text", "text": "Before"}]},
            {"role": "assistant", "content": "Yes?"},
            {"role": "user", "content": [{"type": "input_text", "text": "Look:"},
                                         {"type": "input_image", "image_url": "data:image/png;base64,aGk="}]},
        ]  # fmt: skip
        assert sent["tools"][0]["strict"] is False
        # The ids of calls are made different from each other when they aren't. What goes back follows them.
        used = Turn("assistant", "I will look that up. ", calls=(ToolCall("other", call.name, call.raw),), replay=ended.replay)  # fmt: skip
        again = (*turns, used, Turn("tool", "Red", answers="other"))
        await everything(model.answer(Request("Be kind.", again, (LOOK_UP,))))
        back = asked(world)["input"][3:]
        assert [one.get("type") for one in back] == ["reasoning", "message", "function_call", "function_call_output"]
        assert back[0]["encrypted_content"] and back[1]["phase"] == "commentary"
        assert back[2]["call_id"] == back[3]["call_id"] == "other"
        # Without what it said before, as in a later reply.
        plain = (*turns, Turn("assistant", "I will look.", calls=(call,)), Turn("tool", "Red", answers=call.id))
        await everything(model.answer(Request("", plain, (LOOK_UP,))))
        assert asked(world)["input"][3:] == [
            {"role": "assistant", "content": "I will look."},
            {"type": "function_call", "call_id": call.id, "name": "look_up", "arguments": call.raw},
            {"type": "function_call_output", "call_id": call.id, "output": "Red"},
        ]
        assert "instructions" not in asked(world)

    live(check)


def test_it_stops_when_nobody_listens(live: Live) -> None:
    async def check(world: World) -> None:
        pieces = Responses(cloud(world), "slow", 128_000, "k", base.Thinking()).answer(request())
        await anext(pieces)
        await pieces.aclose()
        async with asyncio.timeout(5):
            while not world.models.log[-1]["left_early"]:
                await asyncio.sleep(0.02)

    live(check)


# --- calls and thoughts in pieces


def test_calls_in_pieces_find_each_other() -> None:
    def together(*pieces: tuple[int | None, str, str, str]) -> list[tuple[str, str, str]]:
        calls = base.Calls()
        for index, id, name, raw in pieces:
            calls.add(index, id, name, raw)
        return [(one.id, one.name, one.raw) for one in calls.finished()]

    both = [("a", "one", "12"), ("b", "two", "34")]
    assert together((0, "a", "one", "1"), (0, "", "", "2"), (1, "b", "two", "3"), (1, "", "", "4")) == both
    assert together((1, "a", "one", "1"), (0, "a", "one", "2"), (1, "b", "two", "3"), (0, "b", "two", "4")) == both
    assert together((None, "a", "one", "12"), (None, "b", "two", "34")) == both
    assert together((None, "a", "one", "1"), (None, "", "", "2"), (None, "b", "two", "34")) == both
    assert together((1, "a", "one", "1"), (0, "", "", "2")) == both[:1], "it goes on under another number"
    assert together((0, "a", "one", "12"), (0, "b", "two", "34")) == both, "a server that always says 0"
    assert together((0, "a", "one", "1"), (0, "x", "", "2"), (0, "y", "", "")) == [("a", "one", "12")]
    assert together((0, "", "one", "1"), (0, "", "one", "2")) == [("call_0", "one", "12")]


def test_thoughts_that_stand_in_the_text() -> None:
    def pieces(*texts: str) -> tuple[str, str]:
        async def lines() -> AsyncIterator[str]:
            for text in texts:
                yield f"data: {json.dumps({'choices': [{'delta': {'content': text}}]})}"
                yield ""
            yield 'data: {"choices": [{"delta": {}, "finish_reason": "stop"}]}'
            yield ""

        found = asyncio.run(everything(_pieces(lines())))
        return (
            "".join(one.text for one in found if isinstance(one, Thought)),
            "".join(one.text for one in found if isinstance(one, Text)),
        )

    assert pieces("<thought>Hm.</thought>Yes.") == ("Hm.", "Yes.")
    assert pieces("<th", "ink>\nHm. <", "b></thi", "nk>\n\nYes", ".") == ("Hm. <b>", "Yes.")
    assert pieces("<thought>Hm") == ("Hm", ""), "it ended while it was thinking"
    assert pieces("Use <think>", " in HTML") == ("", "Use <think> in HTML")
    assert pieces("<", "table>") == ("", "<table>")
    assert pieces("<thou") == ("", "<thou")
