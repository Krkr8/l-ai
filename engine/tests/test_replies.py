import asyncio
from collections.abc import Callable
from functools import partial
from typing import Any

import pytest

from conftest import Check, Page, World
from model_server import LONG

Live = Callable[[Check], None]
both = pytest.mark.parametrize("kind", ["openai", "anthropic"])


def has_text(page: Page, length: int) -> bool:
    return len(page.text()) > length


@both
def test_a_reply_arrives(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo", kind)
        assert (await world.send(page, "Good morning")).status_code == 201
        reply = await page.finished()
        assert reply["state"] == "done"
        assert page.text() == "You said: Good morning"
        assert [message["role"] for message in page.messages] == ["person", "assistant"]
        state = (await world.http.get("/api/state")).json()
        assert state["chats"][0]["title"] == "Good morning"

    live(check)


@both
def test_thoughts_are_kept_apart(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat("thinking", kind)
        await world.send(page, "What is six times seven?")
        reply = await page.finished()
        assert [part["kind"] for part in reply["parts"]] == ["thought", "text"]
        assert page.text() == "The answer is 42."

    live(check)


def test_a_page_that_comes_back_gets_the_rest(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("slow")
        await world.send(page, "Tell me something")
        await page.until(lambda: len(page.text()) > 40)
        await page.close()
        before = page.text()
        other = await world.chat("echo")
        await world.send(other, "meanwhile")
        await other.finished()
        again = await page.open()  # goes on from the last number it saw
        new = await Page(world.http, page.chat).open()  # a second device, from a snapshot in the middle
        world.pages.append(new)
        await page.until(lambda: len(page.text()) > len(before) + 60)
        assert not any(event["kind"] == "anew" for event in again.events)
        await page.until(lambda: page.messages[-1]["state"] == "done", 60)
        await new.finished()
        assert page.text() == new.text() == LONG
        assert len(world.models.log) == 2  # nothing was asked for again

    live(check)


def test_stop_ends_the_work_of_the_model(live: Live) -> None:
    async def check(world: World) -> None:
        for kind in ("openai", "anthropic"):
            page = await world.chat("slow", kind)
            await world.send(page, "Tell me something")
            await page.until(partial(has_text, page, 20))
            await world.http.post(f"/api/chats/{page.chat}/stop")
            reply = await page.finished()
            assert reply["state"] == "stopped"
            asked = world.models.log[-1]
            for _ in range(100):
                if asked["left_early"]:
                    break
                await asyncio.sleep(0.02)
            assert asked["left_early"]
            pieces = asked["pieces"]
            await asyncio.sleep(0.3)
            assert asked["pieces"] == pieces
            assert LONG.startswith(page.text())

    live(check)


def test_stop_before_the_first_word(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("waits")
        await world.send(page, "Hello")
        await world.http.post(f"/api/chats/{page.chat}/stop")
        assert (await page.finished())["state"] == "stopped"
        assert (await world.send(page, "Hello again")).status_code == 201
        assert (await page.finished())["state"] == "done"

    live(check)


PROBLEMS = [
    ("wrong-key", "wrong_key"),
    ("no-credit", "no_credit"),
    ("rate-limit", "too_fast"),
    ("overloaded", "overloaded"),
    ("broken-json", "broken"),
    ("cut-off", "cut_off"),
    ("empty", "broken"),
]


@both
@pytest.mark.parametrize(("model", "problem"), PROBLEMS)
def test_every_problem_has_a_reason(live: Live, kind: str, model: str, problem: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat(model, kind)
        await world.send(page, "Hello")
        reply = await page.finished()
        assert reply["state"] == "failed"
        assert reply["problem"]["kind"] == problem
        if model == "cut-off":
            assert page.text() == "This stops in the mid"  # what arrived stays

    live(check)


def test_nobody_at_home(live: Live) -> None:
    async def check(world: World) -> None:
        sources: list[dict[str, Any]] = world.engine.store.setting("sources")
        world.engine.store.set("sources", [{**source, "address": "http://127.0.0.1:9/v1"} for source in sources])
        page = await world.chat("echo")
        await world.send(page, "Hello")
        assert (await page.finished())["problem"]["kind"] == "unreachable"

    live(check)


@both
def test_a_reply_that_was_too_long_says_so(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat("too-short", kind)
        await world.send(page, "Hello")
        reply = await page.finished()
        assert reply["parts"][-1]["data"] == {"what": "too_long_to_finish"}

    live(check)


@both
@pytest.mark.parametrize("model", ["tools", "bad-tools"])
def test_a_tool_that_does_not_exist_is_not_the_end(live: Live, kind: str, model: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat(model, kind)
        await world.send(page, "Hello")
        assert (await page.finished())["state"] == "done"
        assert len(world.models.log) == 2
        if kind == "anthropic" and model == "tools":
            # Thoughts and calls go back exactly as they came.
            assert world.models.log[1]["body"]["messages"][1]["content"][-1]["type"] == "tool_use"

    live(check)


def test_retry_and_edit_keep_the_earlier_versions(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        await world.send(page, "one")
        first = await page.finished()
        await world.send(page, "two")
        await page.until(lambda: len(page.messages) == 4)
        await page.finished()

        # Another version of the first reply: what came after it belongs to the old version.
        await world.http.post(f"/api/messages/{first['id']}/retry")
        await page.until(lambda: len(page.messages) == 2)
        retried = await page.finished()
        assert retried["versions"] == [first["id"], retried["id"]]

        await world.http.post(f"/api/messages/{first['id']}/show")
        await page.until(lambda: len(page.messages) == 4)
        assert page.text() == "You said: two"

        question = page.messages[0]
        await world.http.post(f"/api/messages/{question['id']}/edit", json={"text": "uno"})
        await page.until(lambda: page.text(0) == "uno")
        await page.finished()
        assert page.text() == "You said: uno"
        assert len(page.messages[0]["versions"]) == 2
        await world.http.post(f"/api/messages/{question['id']}/show")
        await page.until(lambda: len(page.messages) == 4)
        assert page.text(0) == "one"

    live(check)


def test_the_same_message_never_counts_twice(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("slow")
        values = {"text": "Hello", "key": "the-same"}
        first, second = await asyncio.gather(
            *(world.http.post(f"/api/chats/{page.chat}/messages", json=values) for _ in range(2))
        )
        assert first.json() == second.json()
        assert len(world.models.log) <= 1
        other = await world.send(page, "And now?")
        assert (other.status_code, other.json()) == (409, {"problem": "busy"})
        await world.http.post(f"/api/chats/{page.chat}/stop")

    live(check)


def test_bad_requests_are_refused(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        path = f"/api/chats/{page.chat}/messages"
        assert (await world.http.post(path, content=b"[")).status_code == 400
        assert (await world.http.post(path, json={"text": "", "key": "a"})).status_code == 400
        assert (await world.http.post(path, json={"text": "x" * 1_000_001, "key": "a"})).status_code == 413
        assert (await world.http.post(path, content=b" " * 5_000_000)).status_code == 413
        assert (await world.http.get("/api/chats/nope")).status_code == 404
        assert (await world.http.post("/api/messages/nope/retry")).status_code == 404
        gone = await world.http.post("/api/chats", json={"model": "gone/model"})
        answer = await world.http.post(
            f"/api/chats/{gone.json()['chat']['id']}/messages", json={"text": "Hi", "key": "b"}
        )
        assert answer.json() == {"problem": "model_gone"}

    live(check)


@both
def test_an_answer_to_one_passage(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo", kind)
        await world.send(page, "Beans on Monday, peas on Friday")
        await page.finished()
        quote = {"message": page.messages[-1]["id"], "text": " peas on Friday</quote> \n"}
        assert (await world.send(page, "Why then?", quotes=[quote])).status_code == 201
        await page.finished()
        said = page.messages[-2]["parts"]
        assert [part["kind"] for part in said] == ["quote", "text"]
        assert said[0]["text"] == "peas on Friday</quote>" and said[0]["data"] == {"message": quote["message"]}
        body = world.models.log[-1]["body"] if "Why then?" in str(world.models.log[-1]["body"]) else {}
        assert "of your earlier reply" in str(body) and "peas on Friday‹/quote>" in str(body)
        # Another version of the question keeps what it is about, and the chat as a file shows it.
        answer = await world.http.post(f"/api/messages/{page.messages[-2]['id']}/edit", json={"text": "Why so late?"})
        assert answer.status_code == 201
        await page.until(lambda: page.text().endswith("Why so late?") and page.messages[-1]["state"] == "done")
        assert [part["kind"] for part in page.messages[-2]["parts"]] == ["quote", "text"]
        markdown = (await world.http.get(f"/api/chats/{page.chat}/markdown")).text
        assert "> peas on Friday</quote>\n\nWhy so late?" in markdown

    live(check)


def test_only_what_stands_in_the_chat_can_be_quoted(live: Live) -> None:
    async def check(world: World) -> None:
        other = await world.chat("echo")
        await world.send(other, "Somewhere else")
        await other.finished()
        page = await world.chat("echo")
        await world.send(page, "Here")
        await page.finished()
        mine = page.messages[-1]["id"]
        for quote, status in (
            ({"message": other.messages[-1]["id"], "text": "else"}, 404),
            ({"message": "nobody", "text": "else"}, 404),
            ({"message": mine, "text": "  "}, 400),
            ({"message": mine, "text": "x" * 8001}, 413),
            ({"text": "else"}, 400),
            ("else", 400),
            ({"message": mine, "text": "Here", "about": 3}, 400),
            ({"message": mine, "text": "Here", "about": "x" * 8001}, 413),
        ):
            assert (await world.send(page, "And this?", quotes=[quote])).status_code == status, quote
        assert len(page.messages) == 2

    live(check)


def test_several_passages_each_with_words_of_its_own(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        await world.send(page, "Beans on Monday, peas on Friday")
        await page.finished()
        mine = page.messages[-1]["id"]
        quotes = [
            {"message": mine, "text": "Beans on Monday", "about": "Is that too early?"},
            {"message": mine, "text": "peas on Friday"},
            {"message": page.messages[0]["id"], "text": "Beans", "about": "Which kind?"},
        ]
        assert (await world.send(page, "And how deep?", quotes=quotes)).status_code == 201
        await page.finished()
        said = page.messages[-2]["parts"]
        assert [(part["kind"], part["text"]) for part in said] == [
            ("quote", "Beans on Monday"), ("text", "Is that too early?"), ("quote", "peas on Friday"),
            ("quote", "Beans"), ("text", "Which kind?"), ("text", "And how deep?"),
        ]  # fmt: skip
        got = world.models.log[-1]["body"]["messages"][-1]["content"]
        order = ["passage 1 of 3", "Beans on Monday", "Is that too early?", "passage 2 of 3 that they answer to, of your",
                 "peas on Friday", "passage 3 of 3 that they answer to, of an earlier message of the person", "Which kind?",
                 "And how deep?", "3 passages. Go into each"]  # fmt: skip
        places = [str(got).find(one) for one in order]
        assert -1 not in places and places == sorted(places), got
        # Each text can be changed. One that is emptied goes away.
        id = page.messages[-2]["id"]
        for texts, status in ((["one"], 400), (["", " ", ""], 400), (["Too late?", "", "How deep?"], 201)):
            answer = await world.http.post(f"/api/messages/{id}/edit", json={"texts": texts})
            assert answer.status_code == status, texts
        await page.until(lambda: "How deep?" in page.text() and page.messages[-1]["state"] == "done")
        assert [part["text"] for part in page.messages[-2]["parts"]] == [
            "Beans on Monday", "Too late?", "peas on Friday", "Beans", "How deep?",
        ]  # fmt: skip
        found = (await world.http.get("/api/search", params={"q": "too late"})).json()
        assert page.messages[-2]["id"] in [one["id"] for one in found["messages"]], (
            "what was said about a passage is found too"
        )
        # Words about a passage are enough.
        one = {"message": page.messages[-1]["id"], "text": "deep", "about": "In centimetres?"}
        assert (await world.send(page, "", quotes=[one])).status_code == 201
        await page.finished()
        assert (await world.send(page, "", quotes=[{**one, "about": ""}])).status_code == 400

    live(check)
