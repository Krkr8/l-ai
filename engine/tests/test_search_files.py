"""Files are found by what they say, in messages and in projects."""

import asyncio
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from l_ai.files import INDEXED, SLICE
from l_ai.store import Store, migrations
from test_backup import restore
from test_notes import ask_with
from test_project_files import add, book, project_with

Live = Callable[[Check], None]


async def upload(world: World, name: str, content: str) -> str:
    answer = await world.http.post("/api/files", params={"name": name}, content=content.encode())
    return str(answer.raise_for_status().json()["file"]["id"])


async def search(world: World, words: str) -> dict[str, Any]:
    return (await world.http.get("/api/search", params={"q": words})).raise_for_status().json()  # type: ignore[no-any-return]


async def files(world: World, words: str) -> list[dict[str, Any]]:
    found = (await search(world, words))["files"]
    return [{**one, "said": "".join(text for text, _ in one["pieces"])} for one in found]


def test_a_file_of_a_message_is_found_by_its_words(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("quiet")
        diary = await upload(world, "diary.txt", book({2500: "the Kéeper hides the silver compass."}))
        reply = await ask_with(world, page, "Please read this", diary)
        (found,) = await files(world, "SILVER keeper")
        assert "Kéeper hides the silver compass" in found["said"] and len(found["said"]) < 250
        assert [text for text, hit in found["pieces"] if hit] == ["Kéeper", "silver"]
        assert (found["file"], found["name"]) == (diary, "diary.txt")
        assert (found["chat"], found["message"]) == (page.chat, reply["parent"])
        assert len(await files(world, "silver diary")) == 1, "one word of the name, one of the text"
        assert await files(world, "silver zebra") == []
        assert await files(world, "diary.txt") == [] and len((await search(world, "diary.txt"))["messages"]) >= 1
        await world.http.delete(f"/api/chats/{page.chat}")
        assert await files(world, "silver") == []
        world.engine.deleted.forget()
        assert world.engine.store.one("SELECT count(*) AS n FROM file_pieces")["n"] == 0  # type: ignore[index]
        rows = world.engine.store.all("SELECT rowid FROM files_index WHERE files_index MATCH 'silver'")
        assert rows == [], "nothing of it is left"

    live(check)


def test_the_newest_place_is_shown_and_the_same_file_only_once(live: Live) -> None:
    async def check(world: World) -> None:
        for _ in range(2):
            page = await world.chat("quiet")
            reply = await ask_with(world, page, "Hello", await upload(world, "plan.txt", "Water the tulips"))
        await world.http.post(f"/api/messages/{reply['parent']}/edit", json={"text": "Hello again"})
        await page.until(lambda: page.messages[0]["id"] != reply["parent"])
        await page.finished()
        (found,) = await files(world, "tulips")
        assert (found["chat"], found["message"]) == (page.chat, page.messages[0]["id"])

    live(check)


def test_a_file_of_a_project_leads_to_the_project(live: Live) -> None:
    async def check(world: World) -> None:
        project = await project_with(world, prices="fern,4.50\nhosta,7.90", plan="Tulips")
        (found,) = await files(world, "hosta")
        assert (found["project"], found["title"], found["chat"]) == (project["id"], "Balcony", None)
        assert [one["name"] for one in await files(world, "prices")] == ["prices.txt"], "nothing else leads there"
        await world.http.delete(f"/api/projects/{project['id']}/files/{found['file']}")
        assert await files(world, "hosta") == []
        await world.http.delete(f"/api/projects/{project['id']}")
        assert await files(world, "tulips") == []

    live(check)


def test_words_are_found_wherever_they_stand(live: Live) -> None:
    async def check(world: World) -> None:
        before = "x " * (SLICE // 2 - 4)
        text = f"{before}marigold {'y ' * SLICE}الكِتَابُ الأزرق\nplan B"
        project = await project_with(world, long=text)
        assert "marigold" in (await files(world, "marigold"))[0]["said"], "between two slices"
        assert [text for text, hit in (await files(world, "كتاب ازرق"))[0]["pieces"] if hit]
        assert len(await files(world, "marigold كتاب")) == 1, "far from each other"
        assert len(await files(world, "plan B")) == 1 and await files(world, "plan C") == []
        assert await files(world, "B") == [], "one letter is in every file"
        await add(world, project["id"], "endless.txt", "word " * (INDEXED // 5) + "marmalade")
        assert await files(world, "marmalade") == [], "not everything of an endless file"

    live(check)


def test_restored_files_are_found(live: Live) -> None:
    async def check(world: World) -> None:
        project = await project_with(world, plan="Tulips")
        made = (await world.http.post("/api/backup")).raise_for_status().json()
        content = await asyncio.to_thread(Path(made["path"]).read_bytes)
        await world.http.delete(f"/api/projects/{project['id']}")
        world.engine.deleted.forget()
        assert await files(world, "tulips") == []
        assert (await restore(world, content))[0] == 200
        assert len(await files(world, "tulips")) == 1

    live(check)


def test_files_from_before_are_found_too(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = "a " * SLICE + "Márigold " + "b " * SLICE
    with monkeypatch.context() as patch:
        patch.setattr("l_ai.store.migrations", lambda: migrations()[:11])
        store = Store(tmp_path)
    store.run(
        "INSERT INTO files (id, name, type, size, hash, text, about, created_at) "
        "VALUES ('f', 'old.txt', 'text/plain', 9, 'h', ?, '{}', 0), ('p', 'cat.png', 'image/png', 9, 'g', '', '{}', 0)",
        text,
    )
    store.close()
    store = Store(tmp_path)
    rows = store.all(
        "SELECT file, at FROM file_pieces WHERE id IN (SELECT rowid FROM files_index WHERE files_index MATCH 'marigold')"
    )
    assert [(row["file"], row["at"]) for row in rows] == [("f", SLICE), ("f", 2 * SLICE)], "in both"
    names = store.all("SELECT file FROM file_pieces WHERE at < 0")
    assert [row["file"] for row in names] == ["f"]
    store.close()


def test_many_files_are_searched_quickly(live: Live) -> None:
    async def check(world: World) -> None:
        project = await project_with(world)
        for number in range(12):
            lines = {n: f"entry {number} speaks of gardens and rain" for n in range(0, 4000, 7)}
            await add(world, project["id"], f"book{number}.txt", book(lines | {3990: f"the gem number{number}"}))
        for words in ("gardens rain", "the", "number7 gem"):
            times = []
            for _ in range(5):
                start = time.perf_counter()
                found = await files(world, words)
                times.append(time.perf_counter() - start)
            assert found and min(times) < 0.25, (words, times)
        assert [one["name"] for one in await files(world, "number7 gem")] == ["book7.txt"]

    live(check)
