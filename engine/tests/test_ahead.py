"""The next message, written while a reply is still being written."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from conftest import Page, World, world
from test_dealing import cards, decide

Live = Callable[[Any], None]


async def write(here: World, page: Page, text: str, key: str, **more: Any) -> Any:
    return await here.http.post(
        f"/api/chats/{page.chat}/messages", json={"text": text, "key": key, "ahead": True, **more}
    )


async def ahead(here: World, page: Page) -> Any:
    return (await here.http.get(f"/api/chats/{page.chat}")).raise_for_status().json()["ahead"]


def said(page: Page) -> list[str]:
    return ["".join(part["text"] for part in one["parts"] if part["kind"] == "text") for one in page.messages]


def test_it_goes_when_the_reply_is_done(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("waits")
        await here.send(page, "One")
        answer = await write(here, page, "Two", "a")
        assert answer.status_code == 202 and answer.json() == {"message": None}
        assert (await write(here, page, "Three", "b")).status_code == 202
        assert (await write(here, page, "Three", "b")).status_code == 202  # sent twice because the answer got lost
        assert (await ahead(here, page))["text"] == "Two\n\nThree"
        assert page.events[-1] == {"kind": "ahead", "chat": page.chat, "ahead": await ahead(here, page)}
        assert len(page.messages) == 2
        await page.until(lambda: len(page.messages) == 4)
        assert said(page)[:3] == ["One", "I had to load first.", "Two\n\nThree"]
        assert [one["kind"] for one in page.events if one["kind"] == "ahead"] == ["ahead"] * 3
        assert await ahead(here, page) is None
        await page.finished()
        assert (await write(here, page, "Three", "b")).status_code == 201 and len(page.messages) == 4
        # Nothing is written now, so there is nothing to wait for.
        assert (await write(here, page, "Four", "c")).status_code == 201
        assert await ahead(here, page) is None

    live(check)


def test_it_waits_for_the_person_when_the_reply_was_stopped_or_failed(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("slow")
        await here.send(page, "One")
        await write(here, page, "Two", "a")
        await here.http.post(f"/api/chats/{page.chat}/stop")
        assert (await page.finished())["state"] == "stopped"
        assert (await ahead(here, page))["text"] == "Two" and len(page.messages) == 2
        assert (await here.http.post(f"/api/chats/{page.chat}/ahead")).status_code == 201
        await page.until(lambda: len(page.messages) == 4)
        assert said(page)[2] == "Two" and await ahead(here, page) is None

        # The same while a reply is written: it stops, because the person wants to go on now.
        await write(here, page, "Three", "b")
        assert (await here.http.post(f"/api/chats/{page.chat}/ahead")).status_code == 201
        await page.until(lambda: len(page.messages) == 6)
        assert page.messages[3]["state"] == "stopped" and said(page)[4] == "Three"
        await here.http.post(f"/api/chats/{page.chat}/stop")
        assert (await here.http.post(f"/api/chats/{page.chat}/ahead")).status_code == 404

        wrong = await here.chat("error-inside")
        await here.send(wrong, "One")
        first = await write(here, wrong, "Two", "c")
        await wrong.finished()
        if first.status_code == 202:  # it can fail faster than the second message arrives
            assert (await ahead(here, wrong))["text"] == "Two" and len(wrong.messages) == 2

    live(check)


def test_it_can_be_taken_back(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("slow")
        await here.send(page, "Tell me about tides")
        asked = page.messages[0]["id"]
        file = (await here.http.post("/api/files", params={"name": "a.txt"}, content=b"Salt.")).json()["file"]
        quote = {"message": asked, "text": "tides", "about": "which ones?"}
        await write(here, page, "", "a", files=[file["id"]], quotes=[quote])
        await write(here, page, "And this", "b")
        here.engine.store.run("UPDATE files SET created_at = 0")
        kept = {"text": "And this", "files": [file], "quotes": [quote]}
        assert await ahead(here, page) == kept
        assert (await here.http.delete(f"/api/chats/{page.chat}/ahead")).json() == {"ahead": kept}
        assert await ahead(here, page) is None
        assert (await here.http.delete(f"/api/chats/{page.chat}/ahead")).json() == {"ahead": None}
        here.engine.deleted.tidy()
        assert here.engine.files.brief(file["id"]) == file, "it can still be sent"
        await here.http.post(f"/api/chats/{page.chat}/stop")
        assert len(page.messages) == 2

    live(check)


def test_a_card_is_answered_first(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("tasks")

        async def answered(yes: bool) -> None:
            page = await here.chat("doer")
            await here.send(page, 'Add it.\ncall tasks_create_task {"title": "Water the roses"}')
            await page.until(lambda: page.messages[-1]["state"] == "waiting")
            here.engine.replies.ahead.add(page.chat, "Thanks", [], [], f"after {yes}")  # written before the card came
            await decide(here, cards(page)[0], yes)
            await page.until(lambda: len(page.messages) == 4)
            assert said(page)[2] == "Thanks" and cards(page, 1)[0]["state"] == ("done" if yes else "no")
            await page.finished()

        await answered(True)
        await answered(False)

    live(check)


def test_it_is_still_there_after_a_restart(tmp_path: Path) -> None:
    async def check() -> None:
        async with world(tmp_path) as here:
            page = await here.chat("slow")
            await here.send(page, "One")
            file = (await here.http.post("/api/files", params={"name": "a.txt"}, content=b"Salt.")).json()["file"]
            await write(here, page, "Two", "a", files=[file["id"]])
        async with world(tmp_path, here) as here:
            page = await here.follow(page.chat)
            assert page.messages[-1]["state"] == "interrupted" and len(page.messages) == 2
            here.engine.store.run("UPDATE files SET created_at = 0")
            here.engine.deleted.tidy()  # a file that waits is no file that nobody wants
            assert (await ahead(here, page))["files"] == [file]
            assert (await here.http.post(f"/api/chats/{page.chat}/ahead")).status_code == 201
            await page.until(lambda: len(page.messages) == 4)
            assert page.messages[2]["parts"][0]["data"]["id"] == file["id"]

            # What waits goes with its chat.
            await write(here, page, "Three", "b", files=[file["id"]])
            await here.http.delete(f"/api/chats/{page.chat}")
            await here.http.delete(f"/api/deleted/{page.chat}")
            assert here.engine.store.all("SELECT * FROM ahead") == []
            assert here.engine.store.all("SELECT id FROM files") == []

    asyncio.run(check())


def test_only_so_much_can_wait(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("slow")
        await here.send(page, "One")
        assert (await write(here, page, "a" * 600_000, "a")).status_code == 202
        answer = await write(here, page, "b" * 600_000, "b")
        assert (answer.status_code, answer.json()["problem"]) == (413, "too_much_waits")
        assert (await ahead(here, page))["text"] == "a" * 600_000
        await here.http.post(f"/api/chats/{page.chat}/stop")

    live(check)


def test_it_ends_with_a_temporary_chat(live: Live) -> None:
    async def check(here: World) -> None:
        body = {"text": "One", "key": "x", "temporary": True, "model": "fake-openai/slow"}
        opened = (await here.http.post("/api/chats", json=body)).raise_for_status().json()
        assert opened["ahead"] is None
        page = await here.follow(opened["chat"]["id"])
        file = (await here.http.post("/api/files?name=list.txt", content=b"Walnuts")).raise_for_status().json()["file"]
        assert (await write(here, page, "Two", "a", files=[file["id"]])).status_code == 202
        (await here.http.delete(f"/api/chats/{page.chat}")).raise_for_status()
        store = here.engine.store
        for table in ("chats", "messages", "ahead", "files"):
            assert store.all(f"SELECT * FROM {table}") == [], table
        assert not any((store.folder / "files").iterdir())

    live(check)
