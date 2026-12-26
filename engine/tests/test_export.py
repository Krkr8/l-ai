"""All chats at once, as Markdown files that anybody can read without L-Ai."""

import asyncio
import re
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import World
from l_ai import export, places

Live = Callable[[Any], None]


async def said(here: World, title: str, text: str, project: str | None = None) -> str:
    page = await here.chat("echo")
    await here.send(page, text)
    await page.finished()
    (await here.http.patch(f"/api/chats/{page.chat}", json={"title": title, "project": project})).raise_for_status()
    return str(page.chat)


def read(path: str) -> dict[str, str]:
    with zipfile.ZipFile(path) as file:
        assert file.testzip() is None
        return {one.filename: file.read(one).decode() for one in file.infolist()}


def test_all_chats_lie_sorted_in_one_file(live: Live) -> None:
    async def check(here: World) -> None:
        async def project(name: str) -> str:
            return str((await here.http.post("/api/projects", json={"name": name})).json()["project"]["id"])

        garden, other, empty = await project("Garden: 2026"), await project("garden? 2026"), await project("Empty")
        await said(here, "Beans: when?", "When do I plant beans?", garden)
        await said(here, "beans when", "And peas?", garden)
        await said(here, "Roses", "Do roses like sun?", other)
        await said(here, "موعد الطبيب", "متى الموعد؟")
        gone = await said(here, "Gone", "This was deleted.")
        await here.http.delete(f"/api/chats/{gone}")
        await here.chat("echo")  # nobody wrote anything in it

        answer = await here.http.post("/api/export")
        assert answer.status_code == 200, answer.text
        made = answer.json()
        assert made["chats"] == 4 and made["name"].startswith("L-Ai chats 20") and made["name"].endswith(".zip")
        assert Path(made["path"]).parent == places.downloads()
        found = await asyncio.to_thread(read, made["path"])
        top = made["name"].removesuffix(".zip")
        assert all(name.startswith(f"{top}/") for name in found)
        names = [name.removeprefix(f"{top}/") for name in found]
        days = [re.search(r"(?:^|/)(\d{4}-\d\d-\d\d) ", name) for name in names]
        assert all(days)
        # The older one keeps its name. Windows sees no difference between capitals and others.
        assert [name.replace(f"{day and day[1]} ", "") for name, day in zip(names, days, strict=True)] == [
            "Garden 2026/Beans when.md", "Garden 2026/beans when (2).md", "garden 2026 (2)/Roses.md", "موعد الطبيب.md",
        ]  # fmt: skip
        text = "\n".join(found.values())
        assert "# Beans: when?" in text and "When do I plant beans?" in text and "متى الموعد؟" in text
        assert "This was deleted." not in text
        assert empty and not [one for one in places.downloads().iterdir() if one.suffix == ".part"]

    live(check)


def test_nothing_to_save(live: Live) -> None:
    async def check(here: World) -> None:
        answer = await here.http.post("/api/export")
        assert (answer.status_code, answer.json()["problem"]) == (409, "no_chats")
        assert not places.downloads().exists() or not list(places.downloads().iterdir())

    live(check)


def test_a_disk_that_is_full_leaves_nothing_behind(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(here: World) -> None:
        await said(here, "Beans", "When?")

        def full(*_: Any, **__: Any) -> None:
            raise OSError(28, "No space left on device")

        with monkeypatch.context() as patch:
            patch.setattr(zipfile.ZipFile, "writestr", full)
            answer = await here.http.post("/api/export")
        assert (answer.status_code, answer.json()["problem"]) == (507, "no_room")
        assert not list(places.downloads().iterdir())

    live(check)


@pytest.mark.parametrize(
    ("title", "name"),
    [
        ("Beans: when?", "Beans when"), ("  ", "Chat"), ("...", "Chat"), ("../../etc/passwd", "etc passwd"),
        ("a\nb\tc", "a b c"), ("CON", "CON_"), ("nul.txt", "nul_.txt"), ("Console", "Console"), ("x" * 300, "x" * 60),
        ("😀" * 100, "😀" * 45), ("موعد", "موعد"),
    ],
)  # fmt: skip
def test_names_that_every_system_takes(title: str, name: str) -> None:
    assert export.safe(title, "Chat", 60) == name
    assert len(export.safe(title, "Chat", 60).encode()) <= 180
