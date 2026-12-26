"""What was deleted: how long it stays, how it comes back, and that nothing of it is left at the end."""

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World

Live = Callable[[Check], None]
DAY = 24 * 60 * 60


async def listed(world: World) -> dict[str, Any]:
    found: dict[str, Any] = (await world.http.get("/api/deleted")).raise_for_status().json()
    return found


async def chat_with_file(world: World, name: str, content: bytes) -> tuple[str, str]:
    """(chat, file)"""
    page = await world.chat("echo")
    added = (await world.http.post("/api/files", params={"name": name}, content=content)).json()["file"]["id"]
    body = {"text": f"About {name}", "key": name, "files": [added]}
    (await world.http.post(f"/api/chats/{page.chat}/messages", json=body)).raise_for_status()
    await page.until(lambda: len(page.messages) == 2)
    await page.finished()
    return page.chat, added


def later(world: World, days: float) -> None:
    """Makes all that was deleted that much older."""
    for table in ("chats", "projects"):
        world.engine.store.run(f"UPDATE {table} SET deleted_at = deleted_at - ?", days * DAY)


def test_what_was_deleted_is_listed_and_comes_back(live: Live) -> None:
    async def check(world: World) -> None:
        project = (await world.http.post("/api/projects", json={"name": "Garden"})).json()["project"]["id"]
        chat, _ = await chat_with_file(world, "roses.txt", b"red")
        await world.http.patch(f"/api/chats/{chat}", json={"title": "Roses", "project": project})
        assert await listed(world) == {"days": 7, "deleted": []}
        await world.http.delete(f"/api/chats/{chat}")
        later(world, 2.5)
        await world.http.delete(f"/api/projects/{project}")
        found = (await listed(world))["deleted"]
        assert [(one["kind"], one["id"], one["name"], one["left"]) for one in found] == [
            ("project", project, "Garden", 7), ("chat", chat, "Roses", 5),
        ]  # fmt: skip
        assert abs(found[0]["at"] - time.time()) < 5
        await world.http.post(f"/api/chats/{chat}/restore")
        assert [one["id"] for one in (await listed(world))["deleted"]] == [project]
        assert (await world.http.get(f"/api/chats/{chat}")).status_code == 200

    live(check)


def test_it_goes_for_good_also_while_the_engine_runs(live: Live) -> None:
    async def check(world: World) -> None:
        chat, file = await chat_with_file(world, "roses.txt", b"red")
        await world.http.delete(f"/api/chats/{chat}")
        later(world, 6.9)
        world.engine.deleted.tidy()
        assert [one["left"] for one in (await listed(world))["deleted"]] == [1]
        later(world, 0.2)
        world.engine.store.run("UPDATE files SET created_at = created_at - ?", 8 * DAY)
        world.engine.deleted.tidy()
        assert (await listed(world))["deleted"] == []
        assert world.engine.store.one("SELECT 1 FROM messages") is None
        assert (await world.http.get(f"/api/files/{file}")).status_code == 404
        assert not [*world.engine.files.folder.iterdir()]

    live(check)


def test_deleted_for_good_at_once(live: Live) -> None:
    async def check(world: World) -> None:
        chat, file = await chat_with_file(world, "secret.txt", b"the tulips")
        other, same = await chat_with_file(world, "shared.txt", b"the roses")
        third, _ = await chat_with_file(world, "again.txt", b"the roses")  # the same content is kept once
        for one in (chat, "nothing"):
            assert (await world.http.delete(f"/api/deleted/{one}")).json() == {"problem": "gone"}
        assert (await world.http.get(f"/api/chats/{chat}")).status_code == 200, "it wasn't deleted yet"
        for one in (chat, third):
            await world.http.delete(f"/api/chats/{one}")
            assert (await world.http.delete(f"/api/deleted/{one}")).status_code == 200
        assert (await listed(world))["deleted"] == []
        assert (await world.http.get(f"/api/files/{file}")).status_code == 404
        assert (await world.http.get(f"/api/files/{same}")).content == b"the roses"
        assert [path.read_bytes() for path in world.engine.files.folder.iterdir()] == [b"the roses"]
        assert world.engine.store.one("SELECT 1 FROM said WHERE plain LIKE '%secret%'") is None
        await world.http.delete(f"/api/chats/{other}")
        assert (await world.http.delete("/api/deleted")).status_code == 200
        assert (await listed(world))["deleted"] == [] and not [*world.engine.files.folder.iterdir()]

    live(check)


def test_a_file_that_is_being_read_goes_a_little_later(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        chat, _ = await chat_with_file(world, "roses.txt", b"red")
        await world.http.delete(f"/api/chats/{chat}")

        def refused(path: Path, missing_ok: bool = False) -> None:
            raise PermissionError("as Windows says it")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "unlink", refused)
            assert (await world.http.delete(f"/api/deleted/{chat}")).status_code == 200
            world.engine.deleted.tidy()
        assert [*world.engine.files.folder.iterdir()], "it couldn't be deleted yet"
        world.engine.deleted.tidy()
        assert not [*world.engine.files.folder.iterdir()]

    live(check)


def test_a_file_that_came_back_meanwhile_stays(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        chat, _ = await chat_with_file(world, "roses.txt", b"red")
        await world.http.delete(f"/api/chats/{chat}")

        def refused(path: Path, missing_ok: bool = False) -> None:
            raise PermissionError("as Windows says it")

        with monkeypatch.context() as patch:
            patch.setattr(Path, "unlink", refused)
            await world.http.delete(f"/api/deleted/{chat}")
        _, again = await chat_with_file(world, "roses.txt", b"red")
        world.engine.deleted.tidy()
        assert (await world.http.get(f"/api/files/{again}")).content == b"red"

    live(check)


def test_tidying_up_leaves_alone_what_is_still_in_use(live: Live) -> None:
    async def check(world: World) -> None:
        waiting = (await world.http.post("/api/files", params={"name": "a.txt"}, content=b"not sent yet")).json()[
            "file"
        ]
        half = world.engine.files.folder / "half.part"
        half.write_bytes(b"it is still being uploaded")
        old = world.engine.files.folder / "old.part"
        old.write_bytes(b"left over from a crash")
        os.utime(old, (time.time() - 8 * DAY,) * 2)
        world.engine.deleted.tidy()
        assert half.exists() and not old.exists()
        assert (await world.http.get(f"/api/files/{waiting['id']}")).content == b"not sent yet"

    live(check)
