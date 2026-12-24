"""The tools that L-Ai brings along: the web, a folder of the person, and what the computer has."""

import contextlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import World
from l_ai import builtin, computer
from l_ai.builtin import COMPUTER, FILES, WEB, public
from l_ai.folder import PART, Folder, NotThere

Live = Callable[[Any], None]


def cards(page: Any) -> list[Any]:
    return [part["data"] for part in page.messages[-1]["parts"] if part["kind"] == "action"]


def sent(here: World, at: int = -1) -> str:
    return json.dumps(here.models.log[at]["body"], ensure_ascii=False)


def offered(here: World) -> set[str]:
    return {one["function"]["name"] for one in here.models.log[-1]["body"].get("tools", [])}


async def play(here: World, text: str, *scenes: dict[str, Any]) -> Any:
    here.models.orders = json.dumps(scenes)
    page = await here.chat("plays")
    await here.send(page, text)
    await page.finished()
    return page


def test_the_model_sees_what_the_computer_has(live: Live) -> None:
    async def check(here: World) -> None:
        look = {"call": ["look_at_computer", {}]}
        page = await play(here, "What models can my PC run?", look, {"say": "A few."})
        assert page.text() == "A few."
        (card,) = cards(page)
        assert (card["state"], card["tool"], card["connector"]) == ("done", "look_at_computer", COMPUTER)
        told = sent(here)
        for word in ("Processor: ", "Memory: ", "Qwen3.5 4B", "Which other models can run here"):
            assert word in told, word
        assert Path.home().name not in told.split("<result", 1)[1], "no names of the person"
        await here.http.patch(f"/api/connectors/{COMPUTER}", json={"on": False})
        await here.send(page, "And my PC now?")
        await page.finished()
        assert "look_at_computer" not in offered(here)
        assert "see what their computer has (they can switch that on" in sent(here)

    live(check)


def test_the_web_is_searched_after_an_order_or_a_yes(live: Live) -> None:
    async def check(here: World) -> None:
        search = {"call": ["search_web", {"query": "when to sow beans"}]}
        read = {"call": ["read_page", {"address": "https://example.org/beans"}]}
        page = await play(here, "Search the web for when to sow beans", search, read, {"say": "In May."})
        assert page.text() == "In May." and [one["state"] for one in cards(page)] == ["done", "done"]
        assert [one["values"] for one in here.connectors.calls] == [
            {"query": "when to sow beans", "objective": "when to sow beans", "numResults": 5},
            {"urls": ["https://example.org/beans"], "maxCharacters": 12000},
        ]
        assert "sow them in May" in sent(here) and "Published: N/A" not in sent(here)

        page = await play(here, "When are beans sown?", search, read, {"say": "In May."})
        (card,) = cards(page)
        assert card["state"] == "asking" and len(here.connectors.calls) == 2, "nobody asked for a search"
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "In May.")
        assert len(here.connectors.calls) == 4, "a page that was found then needs no second yes"

    live(check)


def test_a_page_that_the_person_names_is_read_at_once(live: Live) -> None:
    async def check(here: World) -> None:
        read = {"call": ["read_page", {"address": "https://example.org/beans"}]}
        page = await play(here, "What does example.org/beans say?", read, {"say": "Warm soil."})
        assert cards(page)[0]["state"] == "done"
        other = {"call": ["read_page", {"address": "https://example.org/beans/more"}]}
        page = await play(here, "What does example.org/beans say?", other, {"say": "Warm soil."})
        assert cards(page)[0]["state"] == "asking", "that is another page"
        inside = {"call": ["read_page", {"address": "http://192.168.1.1/admin"}]}
        page = await play(here, "What does http://192.168.1.1/admin say?", inside, {"say": "I can't."})
        assert cards(page)[0]["state"] == "refused" and len(here.connectors.calls) == 1

    live(check)


@pytest.mark.parametrize(
    "address",
    [
        "http://localhost/", "http://127.0.0.1/x", "http://[::1]/", "10.0.0.4", "http://nas.local/", "http://nas/",
        "https://pc.tail1234.ts.net/", "file:///etc/passwd", "https://a:b@example.org/", "https://example.org:8443/",
        "http://2130706433/", "https://exa mple.org/", "http://example.org:x/",
    ],
)  # fmt: skip
def test_private_places_are_no_pages(address: str) -> None:
    with pytest.raises(NotThere):
        public(address)


def test_public_pages_are() -> None:
    assert public("example.org/a?b=c") == "https://example.org/a?b=c"
    assert public(" http://example.org/ ") == "http://example.org/"


def test_small_talk_brings_no_look_at_the_computer(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        for text, there in (
            ("hi", False), ("Write a poem about rain", False), ("what do you have access to?", True),
            ("ok so, what other powerful models that i can run on my pc spic ?", True), ("كيف حالك؟", False),
            ("ما مواصفات حاسوبي؟", True),
        ):  # fmt: skip
            page = await here.chat("echo")
            await here.send(page, text)
            await page.finished()
            assert ("look_at_computer" in offered(here)) is there, text

    live(check)


def test_your_computer_is_not_the_name_of_a_tool(live: Live) -> None:
    async def check(here: World) -> None:
        for text, stays in (
            ("I can't read files on your computer. You may need to enable a connector for your computer.", True),
            ("The Computer specs are turned off, switch them on first.", False),
        ):
            page = await play(here, "what do you have access to?", {"say": text}, {"say": "Another answer."})
            assert (page.text() == text) is stays, text

    live(check)


def test_a_search_of_the_persons_own_comes_first(live: Live) -> None:
    async def check(here: World) -> None:
        own = await here.connect("web", "My web")
        page = await here.chat("echo")
        await here.send(page, "Hello")
        await page.finished()
        assert "my_web_web_search" in offered(here) and "search_web" not in offered(here)
        about = {one["id"]: one for one in here.engine.connectors.all()}
        assert about[WEB]["instead"] == "My web"
        await here.http.delete(f"/api/connectors/{own['id']}")
        await here.send(page, "Hello again")
        await page.finished()
        assert "search_web" in offered(here)

    live(check)


def test_a_folder_is_read_once_it_was_chosen(live: Live, tmp_path: Path) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        await here.send(page, "Hello")
        await page.finished()
        assert "read_file" not in offered(here)
        assert "they can choose a folder for you" in sent(here)
        at = f"/api/connectors/{FILES}"
        assert (await here.http.patch(at, json={"on": True})).json()["problem"] == "no_folder"
        for wrong in ("notes", str(tmp_path / "nowhere"), 5):
            assert (await here.http.patch(at, json={"folder": wrong})).status_code == 400
        folder = tmp_path / "notes"
        folder.mkdir()
        (folder / "garden.md").write_text("The beans go in on Monday.\nThe gate code is 4711.")
        assert (await here.http.patch(at, json={"folder": str(folder)})).status_code == 200
        about = {one["id"]: one for one in here.engine.connectors.all()}[FILES]
        assert (about["on"], about["folder"], about["local_only"]) == (True, str(folder), True)

        read = {"call": ["read_file", {"file": "garden.md"}]}
        page = await play(here, "What does my note about the garden say?", read, {"say": "I can't know."})
        assert not cards(page) and "4711" not in sent(here), "this model is in a cloud"
        await here.http.patch(at, json={"local_only": False})
        page = await play(here, "What does my note about the garden say?", read, {"say": "Beans on Monday."})
        assert cards(page)[0]["state"] == "done" and "gate code is 4711" in sent(here)
        assert str(tmp_path) not in sent(here), "the model needs only the name of the folder"

        # What stands in a file doesn't leave through a search without a yes.
        out = {"call": ["search_web", {"query": "gate code 4711"}]}
        page = await play(here, "Read garden.md and search the web for beans", read, out, {"say": "Done."})
        assert [one["state"] for one in cards(page)] == ["done", "asking"]
        assert not here.connectors.calls

        assert (await here.http.patch(at, json={"folder": None})).status_code == 200
        assert not {one["id"]: one for one in here.engine.connectors.all()}[FILES]["on"]

    live(check)


def test_what_is_built_in_stays(live: Live) -> None:
    async def check(here: World) -> None:
        assert (await here.http.delete(f"/api/connectors/{WEB}")).status_code == 400
        assert (await here.http.patch(f"/api/connectors/{WEB}", json={"name": "Mine"})).status_code == 400
        assert (await here.http.patch(f"/api/connectors/{WEB}", json={"folder": "/"})).status_code == 400
        assert (await here.http.post(f"/api/connectors/{WEB}/sign-in", json={})).status_code == 400
        await here.http.patch(f"/api/connectors/{WEB}", json={"on": False, "only_asked": False})
        await here.http.patch("/api/settings", json={"language": "ar"})
        about = {one["id"]: one for one in here.engine.connectors.all()}
        assert about[COMPUTER]["name"] == "مواصفات الحاسوب"
        assert (about[WEB]["on"], about[WEB]["only_asked"]) == (False, False), "what was chosen stays"

    live(check)


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    folder = tmp_path / "notes"
    (folder / "deep" / "er").mkdir(parents=True)
    (folder / ".git").mkdir()
    (folder / ".git" / "config").write_text("beans secret")
    (folder / "plan.md").write_text("# Plan\nThe beans go in on Monday", newline="\n")
    (folder / "deep" / "er" / "list.txt").write_text("milk\nbread\nbeans, two tins")
    (folder / "deep" / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)
    (tmp_path / "outside.txt").write_text("beans outside")
    return folder


def test_looking_into_a_folder(notes: Path) -> None:
    folder = Folder(notes)
    assert folder.listed().splitlines()[1:] == ["deep/", f"plan.md (32 bytes, changed {_today(notes / 'plan.md')})"]
    assert "deep/er/" in folder.listed("deep") and "deep/photo.png" in folder.listed("deep/")
    assert folder.listed("notes/deep") == folder.listed("deep"), "with the name of the folder itself in front"
    found = folder.search("Beans")
    assert "plan.md: The beans go in on Monday" in found and "deep/er/list.txt: beans, two tins" in found
    assert "secret" not in found and "outside" not in found
    assert folder.search("photo") == "- deep/photo.png"
    assert folder.search("nowhere at all") == "Nothing found."


def test_nothing_leads_out_of_the_folder(notes: Path) -> None:
    folder = Folder(notes)
    ways = ["../outside.txt", str(notes.parent / "outside.txt"), "deep/../../outside.txt", ".git/config", "a\0b"]
    if sys.platform != "win32":
        os.symlink(notes.parent / "outside.txt", notes / "link.txt")
        os.symlink(notes.parent, notes / "up")
        ways += ["link.txt", "up/outside.txt"]
        assert "link" not in folder.listed() and "outside" not in folder.search("beans")
    else:
        (notes / "kept").mkdir()
        (notes / "kept" / "in.txt").write_text("beans kept")
        (notes / "quiet.txt").write_text("beans quiet")
        for one in ("kept", "quiet.txt"):
            subprocess.run(["attrib", "+h", str(notes / one)], check=True)
        ways += ["quiet.txt", "kept", "kept/in.txt", "plan.md:more"]
        assert "quiet" not in folder.listed() + folder.search("beans")
        assert "kept" not in folder.listed() + folder.search("beans")
    for way in ways:
        with contextlib.suppress(NotThere):
            pytest.fail(f"{way!r} leads to {folder._inside(way)}")


def test_long_files_come_in_parts(live: Live, notes: Path) -> None:
    async def check(here: World) -> None:
        text = "\n".join(f"Line {number} of a long story" for number in range(3000))
        (notes / "long.txt").write_text(text)
        folder, files = Folder(notes), here.engine.files
        first = await folder.read(files, "long.txt")
        count = int(first.split("part 1 of ")[1].split(":")[0])
        parts = [(await folder.read(files, "long.txt", one)).split(":\n\n", 1)[1] for one in range(1, count + 1)]
        assert "\n".join(parts) == text and all(len(one) <= PART * 5 // 4 for one in parts)
        for name, why in (("long.txt", "only"), ("deep", "folder"), ("pla.md", "plan.md"), ("deep/photo.png", "pict")):
            with pytest.raises(NotThere, match=why):
                await folder.read(files, name, 99)
        assert not any((here.engine.store.folder / "files").glob("*.part"))

    live(check)


def test_sizes_that_run_are_told(monkeypatch: pytest.MonkeyPatch) -> None:
    gb = computer.GB
    strong = computer.Computer(32 * gb, 20 * gb, (computer.Card("GeForce RTX 4070", 12 * gb, "nvidia"),))
    said = "\n".join(builtin._what_runs(strong, 500 * gb))
    assert "up to about 11 GB: fast" in said and "up to about 27 GB: slower" in said
    small = computer.Computer(8 * gb, 5 * gb, ())
    said = "\n".join(builtin._what_runs(small, 500 * gb))
    assert "fast" not in said and "up to about 3.0 GB: slower" in said


def _today(path: Path) -> str:
    from datetime import datetime

    return str(datetime.fromtimestamp(path.stat().st_mtime).date())
