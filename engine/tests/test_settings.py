"""Choices for the whole app, and chats that are deleted and taken back."""

from collections.abc import Callable

import pytest

from conftest import Check, World

Live = Callable[[Check], None]


def test_choices_are_kept_and_told_to_every_page(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        answer = await world.http.patch("/api/settings", json={"style": "emerald", "mode": "dark", "name": "Robin"})
        assert answer.status_code == 200
        chosen = {"style": "emerald", "mode": "dark", "name": "Robin"}
        assert (await world.http.get("/api/state")).json()["settings"].items() >= chosen.items()
        await page.until(lambda: any(event["kind"] == "settings" for event in page.events))
        assert page.events[-1]["settings"].items() >= chosen.items()

    live(check)


def test_the_page_arrives_in_the_chosen_style(live: Live) -> None:
    async def check(world: World) -> None:
        first = (await world.http.get("/")).text
        assert '<html data-style="graphite" data-mode="system" ' in first
        assert ' data-first="yes"' in first
        await world.http.patch("/api/settings", json={"style": "onyx", "mode": "light", "welcomed": True})
        then = (await world.http.get("/")).text
        assert '<html data-style="onyx" data-mode="light" ' in then
        assert "data-first" not in then

    live(check)


@pytest.mark.parametrize(
    "values",
    [{"style": "plaid"}, {"mode": 1}, {"name": ""}, {"name": " x"}, {"name": "a\nb"}, {"name": "x" * 41}, {"else": 1}],
)
def test_other_values_are_refused(live: Live, values: dict[str, object]) -> None:
    async def check(world: World) -> None:
        answer = await world.http.patch("/api/settings", json={"style": "onyx", **values})
        assert answer.status_code == 400
        assert (await world.http.get("/api/state")).json()["settings"]["style"] == "graphite"

    live(check)


def test_a_deleted_chat_can_be_taken_back(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        await world.send(page, "Hello")
        await page.finished()
        path = f"/api/chats/{page.chat}"
        assert (await world.http.delete(path)).status_code == 200
        assert (await world.http.get(path)).status_code == 404
        assert (await world.http.get("/api/state")).json()["chats"] == []
        assert (await world.http.post(f"{path}/restore")).status_code == 200
        assert len((await world.http.get(path)).json()["messages"]) == 2

    live(check)


def test_deleting_ends_a_reply_that_is_still_being_written(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("slow")
        await world.send(page, "Hello")
        await page.until(lambda: page.text())
        await world.http.delete(f"/api/chats/{page.chat}")
        assert world.engine.replies.jobs == {}

    live(check)


def test_pinned_chats_come_first(live: Live) -> None:
    async def check(world: World) -> None:
        first, second = await world.chat("echo"), await world.chat("echo")
        await world.http.patch(f"/api/chats/{first.chat}", json={"pinned": True})
        chats = (await world.http.get("/api/state")).json()["chats"]
        assert [(chat["id"], chat["pinned"]) for chat in chats] == [(first.chat, True), (second.chat, False)]
        await world.http.patch(f"/api/chats/{first.chat}", json={"pinned": False})
        assert (await world.http.get("/api/state")).json()["chats"][0]["pinned"] is False

    live(check)
