"""Chats that aren't kept: nobody finds them, no backup has them, and nothing of them is left at the end."""

import asyncio
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from conftest import World, world

Live = Callable[[Any], None]
SECRET = "marzipan"


async def begin(here: World, text: str = f"Is {SECRET} healthy?", model: str = "echo", **more: Any) -> Any:
    here.keys += 1
    body = {"text": text, "key": f"temporary-{here.keys}", "temporary": True, "model": f"fake-openai/{model}", **more}
    answer = await here.http.post("/api/chats", json=body)
    assert answer.status_code == 201, answer.text
    page = await here.follow(answer.json()["chat"]["id"])
    await page.finished()
    return page


def test_nobody_finds_it(live: Live) -> None:
    async def check(here: World) -> None:
        page = await begin(here)
        about = here.engine.chats.brief(page.chat)
        assert about["temporary"] is True and about["title"] == f"Is {SECRET} healthy?"
        found = (await here.http.get("/api/search", params={"q": SECRET})).json()
        assert not any(found.values()), found
        assert here.engine.store.all("SELECT * FROM said WHERE plain LIKE ?", f"%{SECRET}%") == []

        # The assistant doesn't come upon it in another chat either.
        await here.http.patch("/api/connectors/l-ai-chats", json={"local_only": False})
        here.models.orders = json.dumps([{"call": ["search_chats", {"words": SECRET}]}, {"say": "Nothing."}])
        other, before = await here.chat("plays"), len(here.models.log)
        await here.send(other, "What did we say about sweets last time?")
        await other.finished()
        since = json.dumps([one["body"] for one in here.models.log[before:]])
        assert "Nothing found." in since and "healthy" not in since
        here.models.orders = json.dumps([{"call": ["read_chat", {"chat_id": page.chat}]}, {"say": "Nothing."}])
        await here.send(other, "Read that earlier chat.")
        await other.finished()
        since = json.dumps([one["body"] for one in here.models.log[before:]])
        assert "There is no chat with this id" in since and "healthy" not in since

        made = (await here.http.post("/api/backup")).raise_for_status().json()
        assert made["counts"]["chats"] == 1

        def inside() -> bytes:
            with zipfile.ZipFile(made["path"]) as box:
                return b"".join(box.read(name) for name in box.namelist())

        assert b"healthy" not in await asyncio.to_thread(inside)
        made = (await here.http.post("/api/export")).raise_for_status().json()
        assert made["chats"] == 1
        assert b"healthy" not in await asyncio.to_thread(inside)

    live(check)


def test_nothing_of_it_is_left(tmp_path: Path) -> None:
    async def go() -> None:
        async with world(tmp_path) as here:
            added = await here.http.post("/api/files", params={"name": "sweets.txt"}, content=b"A nougat recipe")
            file = added.json()["file"]["id"]
            page = await begin(here, files=[file])
            folder = here.engine.files.folder
            assert len(list(folder.iterdir())) == 1
            (await here.http.delete(f"/api/chats/{page.chat}")).raise_for_status()
            assert (await here.http.get(f"/api/chats/{page.chat}")).status_code == 404
            assert (await here.http.get("/api/deleted")).json()["deleted"] == [], "it can't be taken back"
            assert (await here.http.post(f"/api/chats/{page.chat}/restore")).status_code == 404
            assert list(folder.iterdir()) == []
            for table in ("messages", "parts", "turns", "files"):
                assert here.engine.store.all(f"SELECT * FROM {table}") == [], table

            def on_the_disk() -> bytes:
                return b"".join(one.read_bytes() for one in here.engine.store.folder.glob("l-ai.db*"))

            found = await asyncio.to_thread(on_the_disk)
            assert SECRET.encode() not in found and b"nougat recipe" not in found.lower()

    asyncio.run(go())


def test_it_ends_with_l_ai_and_after_a_long_silence(tmp_path: Path) -> None:
    async def go() -> None:
        async with world(tmp_path) as here:
            quiet, fresh = await begin(here), await begin(here)
            usual = await here.chat("echo")
            here.engine.store.run("UPDATE chats SET updated_at = updated_at - 13 * 3600 WHERE id != ?", fresh.chat)
            told: list[Any] = []
            usually = here.engine.hub.tell

            def tell(kind: str, **facts: Any) -> None:
                told.append((kind, facts))
                usually(kind, **facts)

            here.engine.hub.tell = tell  # type: ignore[method-assign]
            here.engine.deleted.tidy()
            assert {one["id"] for one in here.engine.chats.briefs()} == {fresh.chat, usual.chat}
            assert told == [("chat_gone", {"chat": quiet.chat})]
        async with world(tmp_path, here) as again:
            assert [one["id"] for one in again.engine.chats.briefs()] == [usual.chat]
            left = await begin(again)
            again.engine.store.run("UPDATE chats SET updated_at = 1 WHERE id = ?", usual.chat)
            # The power went off, so nobody could clear up at the end.
            again.engine.end = lambda: asyncio.sleep(0)  # type: ignore[method-assign]
        async with world(tmp_path, again) as third:
            assert [one["id"] for one in third.engine.chats.briefs()] == [usual.chat] and left

    asyncio.run(go())


def test_it_can_be_kept_after_all(live: Live) -> None:
    async def check(here: World) -> None:
        page = await begin(here)
        for wrong in ({"pinned": True}, {"archived": True}, {"project": None}, {"temporary": "no"}):
            assert (await here.http.patch(f"/api/chats/{page.chat}", json=wrong)).status_code == 400, wrong
        (await here.http.patch(f"/api/chats/{page.chat}", json={"temporary": False})).raise_for_status()
        assert here.engine.chats.brief(page.chat)["temporary"] is False
        found = (await here.http.get("/api/search", params={"q": SECRET})).json()
        assert [one["chat"] for one in found["messages"]] == [page.chat, page.chat]
        # A chat that is kept never becomes one that isn't. It would be gone without a way back.
        assert (await here.http.patch(f"/api/chats/{page.chat}", json={"temporary": True})).status_code == 400

    live(check)


def test_what_goes_on_in_it(live: Live) -> None:
    async def check(here: World) -> None:
        page = await begin(here, "What is 2 + 2?")
        assert here.engine.chats.brief(page.chat)["title"] == "What is 2 + 2?", "no model is asked for a title"
        await here.send(page, "And 3 + 3?")
        await page.finished()
        assert "What is 2 + 2?" in json.dumps(here.models.log[-1]["body"]), "it knows what was said in it"
        project = (await here.http.post("/api/projects", json={"name": "Garden"})).json()["project"]["id"]
        body = {"text": "Hi", "key": "x", "temporary": True, "project": project}
        assert (await here.http.post("/api/chats", json=body)).status_code == 400

    live(check)


def test_its_lookups_leave_the_activity_and_its_changes_stay(live: Live) -> None:
    """What was changed in another app is still changed. The person can always look up what it was."""

    async def check(here: World) -> None:
        await here.connect("tasks")
        page = await begin(here, "Which are open?\ncall tasks_list_tasks {}", "doer")
        await here.send(page, 'Add it.\ncall tasks_create_task {"title": "Water the roses"}')
        await page.finished()
        action = page.messages[-1]["parts"][-1]["data"]["action"]
        await here.http.post(f"/api/actions/{action}", json={"yes": True})
        await page.until(lambda: page.messages[-1]["state"] == "done")
        await here.http.delete(f"/api/chats/{page.chat}")
        rows = (await here.http.get("/api/activity")).json()["activity"]
        assert [(one["tool"], one["state"], one["chat"]) for one in rows] == [("create_task", "done", None)]

    live(check)
