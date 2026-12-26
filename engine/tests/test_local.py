"""Running a model file: starting, using, pausing and resting. With a stand-in for llama-server."""

import asyncio
import shutil
import sys
import tarfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from conftest import Check, Page, World
from files import gguf
from l_ai import catalog, computer, local
from l_ai.dealing import Dealing
from l_ai.downloads import Download
from l_ai.local import PROGRAM

Live = Callable[[Check], None]
FAKE = Path(__file__).parents[2] / "tests/fakes/llama_server.py"
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")


@pytest.fixture(autouse=True)
def invented_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    here = computer.Computer(16 * computer.GB, 12 * computer.GB, ())
    monkeypatch.setattr(computer, "look", lambda: here)


async def chat_with(
    world: World, folder: Path, name: str = "Robin", tools: bool = False, graphics: str = "cpu"
) -> Page:
    """A chat with a model file, and the program for it in its place."""
    world.engine.settings.change({"graphics": graphics})
    program = world.engine.store.folder / "programs" / f"llama-{catalog.BUILD}-{graphics}" / PROGRAM
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
    program.chmod(0o755)
    path = gguf(folder / f"{name}.gguf", name, tools=tools)
    model = (await world.http.post("/api/model-files", json={"path": str(path)})).json()["model"]
    return await world.follow((await world.http.post("/api/chats", json={"model": model})).json()["chat"]["id"])


def alive(pid: int) -> bool:
    return Path(f"/proc/{pid}").exists()


async def nobody_uses_it(world: World) -> None:
    """A title may still be written, and a reply is told a moment before it lets go of the model."""
    while world.engine.replies.titles or world.engine.server.users:
        await asyncio.sleep(0.01)


def started_with(world: World) -> list[str]:
    assert world.engine.server.process
    return Path(f"/proc/{world.engine.server.process.pid}/cmdline").read_text().split("\0")


def test_the_first_message_starts_the_model(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        page = await chat_with(world, tmp_path)
        await world.send(page, "Hello")
        reply = await page.finished()
        assert page.text() == "You said: Hello", reply
        assert [part["data"]["what"] for part in reply["parts"] if part["kind"] == "step"] == ["starting_model"]
        local = (await world.http.get("/api/state")).json()["local"]
        assert (local["state"], local["on_card"], local["limit"]) == ("ready", "all", 16_384)
        first = world.engine.server.process
        await world.send(page, "Again")
        await page.until(lambda: page.text() == "You said: Again")
        assert world.engine.server.process is first

        other = await chat_with(world, tmp_path, "Wren")
        await world.send(other, "Hi")
        await other.finished()
        assert other.text() == "You said: Hi"
        assert first
        assert not alive(first.pid)
        assert "--mmproj" not in started_with(world)

        gguf(tmp_path / "seeing" / "mmproj-F16.gguf", kind="clip")
        seeing = await chat_with(world, tmp_path / "seeing", "Finch")
        await world.send(seeing, "Hi")
        await seeing.finished()
        words = started_with(world)
        assert words[words.index("--mmproj") + 1].endswith("mmproj-F16.gguf")
        assert words[words.index("--image-max-tokens") + 1] == "1024"

    live(check)


@pytest.mark.parametrize("when", ["writing", "starting"])
def test_pausing_frees_the_memory_at_once(live: Live, tmp_path: Path, when: str) -> None:
    async def check(world: World) -> None:
        page = await chat_with(world, tmp_path, "Robin" if when == "writing" else "lazy")
        await world.send(page, "Tell me slowly")
        if when == "writing":
            await page.until(page.text)
        else:
            await page.until(lambda: world.engine.server.process)
        assert world.engine.server.process
        pid = world.engine.server.process.pid
        start = time.monotonic()
        await world.http.post("/api/pause", json={"on": True})
        assert not alive(pid)
        assert time.monotonic() - start < 2
        reply = await page.finished()
        assert (reply["state"], reply["problem"]["kind"]) == ("failed", "paused")
        await page.until(lambda: world.engine.server.state == "off")

        await world.http.post("/api/pause", json={"on": False})
        await world.http.post(f"/api/messages/{reply['id']}/retry")
        await page.until(page.text)
        await world.http.post(f"/api/chats/{page.chat}/stop")

    live(check)


def test_a_model_starts_when_it_is_chosen(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        server = world.engine.server
        page = await chat_with(world, tmp_path / "a", "Wren")
        other = await chat_with(world, tmp_path / "b", "Finch")
        chats = [(await world.http.get(f"/api/chats/{one.chat}")).json()["chat"] for one in (page, other)]
        wren, finch = [{"model": one["model"]} for one in chats]
        (await world.http.post("/api/soon", json=wren)).raise_for_status()
        (await world.http.post("/api/soon", json=finch)).raise_for_status()
        await other.until(lambda: server.state == "ready")
        assert server.file
        assert server.file.name == "Finch", "only the last one that was looked at"
        first = server.process
        await world.send(other, "Hello")
        reply = await other.finished()
        assert [part["kind"] for part in reply["parts"]] == ["text"], "it was there already"
        assert server.process is first

        # Somebody asks the other model while this one only starts.
        await world.http.post("/api/soon", json=wren)
        await page.until(lambda: server.state == "starting")
        await world.send(other, "Again")
        assert (await other.finished())["state"] == "done"
        assert server.file.name == "Finch"
        assert (await world.http.post("/api/soon", json={"model": "here/gone"})).status_code == 409

        # The program is fetched for a question, not for a look at the list.
        await other.until(lambda: not world.engine.replies.titles and not server.users)  # it still names the chat
        shutil.rmtree(server.programs / f"llama-{catalog.BUILD}-cpu")
        await server.rest()
        await world.http.post("/api/soon", json=wren)
        await asyncio.sleep(1)
        assert (server.state, server.downloads.all) == ("off", {})

    live(check)


def test_the_eyes_leave_a_card_that_got_full(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        card = computer.Card("Example 9000", 8 * computer.GB, "nvidia")
        monkeypatch.setattr(computer, "look", lambda: computer.Computer(16 * computer.GB, 12 * computer.GB, (card,)))
        taken = [0.0]
        monkeypatch.setattr(computer, "card_taken", lambda: int(taken[0] * computer.GB))
        gguf(tmp_path / "mmproj-F16.gguf", kind="clip")
        page = await chat_with(world, tmp_path)
        said = []
        for taken[0] in (1.0, 6.0, 7.8, 7.8):
            await nobody_uses_it(world)
            await world.send(page, "Hello")
            assert (await page.finished())["state"] == "done"
            assert world.engine.server.process
            said.append((world.engine.server.process.pid, "--no-mmproj-offload" in started_with(world)))
        assert said[0] == said[1], "there is room"
        assert not said[1][1]
        assert said[2][1], "another program took it"
        assert said[2] == said[3], "and that happens once"

    live(check)


@pytest.mark.parametrize(
    ("room", "taken", "beside", "small", "margin"),
    [
        (8, 0, True, False, 640),
        (5, 0, False, False, 640),
        (4, 0, False, True, 640),
        (0, 0, True, False, 0),
        (8, 2, True, False, 2240),
        (8, 4, False, False, 4288),
        (8, 5, False, True, 5312),
    ],
)
def test_a_model_gets_the_room_there_is_on_the_card(
    live: Live,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    room: int,
    taken: int,
    beside: bool,
    small: bool,
    margin: int,
) -> None:
    async def check(world: World) -> None:
        card = computer.Card("Example 9000", room * computer.GB, "nvidia")
        monkeypatch.setattr(computer, "look", lambda: computer.Computer(16 * computer.GB, 12 * computer.GB, (card,)))
        monkeypatch.setattr(computer, "card_taken", lambda: taken * computer.GB)
        with gguf(tmp_path / "large" / "mmproj-F16.gguf", kind="clip").open("ab") as eyes:
            eyes.truncate(computer.GB)  # nothing is written, it only counts as so large
        tables = (("per_layer_token_embd.weight", 3 * computer.GB), ("blk.0.ffn_up.weight", 2 * computer.GB))
        gguf(tmp_path / "large" / "Robin.gguf", tables=tables)
        page = await chat_with(world, tmp_path, "Wren")
        path = str(tmp_path / "large" / "Robin.gguf")
        model_id = (await world.http.post("/api/model-files", json={"path": path})).json()["model"]
        await world.http.patch(f"/api/chats/{page.chat}", json={"model": model_id})
        await world.send(page, "Hello")
        assert (await page.finished())["state"] == "done"
        words = started_with(world)
        assert ("--no-mmproj-offload" not in words) is beside
        assert ("q8_0" in words) is small
        if room:
            assert words[words.index("--fit-target") + 1] == str(margin), (
                "what other programs hold isn't counted as free"
            )
        else:
            assert "--fit-target" not in words, "graphics without memory of its own need nothing of that"

    live(check)


NOTES: dict[str, int | list[int]] = {  # 32 KiB for each token
    "block_count": 8, "embedding_length": 2560, "attention.head_count": 16, "attention.head_count_kv": 4,
    "attention.key_length": 256, "attention.value_length": 256,
}  # fmt: skip


async def with_notes(
    world: World, monkeypatch: pytest.MonkeyPatch, folder: Path, card: float, taken: float = 0, name: str = "Robin"
) -> Page:
    """A chat with a model of 2 GB that says how large its notes are."""
    GB = computer.GB
    cards = (computer.Card("Example 9000", int(card * GB), "nvidia"),) if card else ()
    monkeypatch.setattr(computer, "look", lambda: computer.Computer(32 * GB, 24 * GB, cards))
    monkeypatch.setattr(computer, "card_taken", lambda: int(taken * GB))
    page = await chat_with(world, folder, "Wren", graphics="vulkan")
    path = gguf(folder / "large" / f"{name}.gguf", name, 262_144, tables=(("blk.0.x", 2 * GB),), more=NOTES)
    model = (await world.http.post("/api/model-files", json={"path": str(path)})).json()["model"]
    await world.http.patch(f"/api/chats/{page.chat}", json={"model": model})
    return page


async def room(world: World, page: Page) -> int:
    await nobody_uses_it(world)
    await world.send(page, "Hello")
    reply = await page.finished()
    assert reply["state"] == "done", reply
    words = started_with(world)
    return int(words[words.index("--ctx-size") + 1])


@pytest.mark.parametrize(
    ("card", "taken", "expected"),
    [(16, 0, 65_536), (6, 0, 65_536), (5, 0, 32_768), (4, 0, 16_384), (8, 5, 16_384), (0, 0, 16_384)],
)
def test_a_strong_card_holds_longer_chats(
    live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, card: float, taken: float, expected: int
) -> None:
    async def check(world: World) -> None:
        page = await with_notes(world, monkeypatch, tmp_path, card, taken)
        assert await room(world, page) == expected
        assert ("q8_0" in started_with(world)) == (0 < card - max(taken, 1) < 3.3), "notes are halved only without room"
        assert world.engine.server.limit == expected
        await world.http.patch("/api/settings", json={"graphics": "cpu"})
        await chat_with(world, tmp_path / "small", "Finch")
        assert await room(world, page) == 16_384, "the processor would read it for minutes"

    live(check)


def test_the_eyes_keep_their_place_beside_a_long_chat(tmp_path: Path) -> None:
    eyes = gguf(tmp_path / "mmproj-F16.gguf", kind="clip")
    with eyes.open("ab") as file:
        file.truncate(1024**3)
    model, note = local.ModelFile("a", "A", tmp_path / "a.gguf", eyes, 262_144), 32 * 1024
    beside, more = 1024**3 + local.SEEING, 48 * 1024 * note
    assert local._fitting(model, beside + more, note) == 65_536
    assert local._fitting(model, beside + more - 1, note) == 32_768
    assert local._fitting(model, beside, note) == 0
    assert local._fitting(model, beside - 1, note) == 32_768, "they don't fit anyway"
    assert local._fitting(model, 100 * 1024**3, 0) == 0, "nobody knows what it would take"


def test_the_person_can_choose_the_room(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        page = await with_notes(world, monkeypatch, tmp_path, 0)
        assert await room(world, page) == 16_384
        for wanted in (32_768, 8192, 0):
            assert (await world.http.patch("/api/settings", json={"room": wanted})).status_code == 200
            assert await room(world, page) == (wanted or 16_384), "it starts again for the next message"
        assert (await world.http.patch("/api/settings", json={"room": 1000})).status_code == 400
        # While it writes, it isn't thrown out. The message after that gets the new room.
        await world.send(page, "Tell me slowly")
        await page.until(lambda: "Here is" in page.text())
        await world.http.patch("/api/settings", json={"room": 32_768})
        await world.http.post(f"/api/chats/{page.chat}/stop")
        assert (await page.finished())["state"] == "stopped"
        assert await room(world, page) == 32_768

    live(check)


def test_with_more_room_than_there_is_it_goes_on_with_less(
    live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def check(world: World) -> None:
        page = await with_notes(world, monkeypatch, tmp_path, 0, name="narrow")
        await world.http.patch("/api/settings", json={"room": 131_072})
        assert await room(world, page) == 16_384

    live(check)


def test_more_room_isnt_filled_with_tools(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        found = []
        choose = Dealing.choose
        monkeypatch.setattr(Dealing, "choose", lambda self, room: found.append(room) or choose(self, room))  # type: ignore[func-returns-value]
        page = await with_notes(world, monkeypatch, tmp_path, 16)
        path = tmp_path / "large" / "able.gguf"
        gguf(path, "able", 262_144, tools=True, tables=(("blk.0.x", 1000),), more=NOTES)
        model = (await world.http.post("/api/model-files", json={"path": str(path)})).json()["model"]
        await world.http.patch(f"/api/chats/{page.chat}", json={"model": model})
        assert await room(world, page) == 65_536
        assert found[-1] == 16_384 // 5, "a small model gets confused by many of them"

    live(check)


def test_a_model_that_ends_says_why(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        page = await chat_with(world, tmp_path, "dies")
        await world.send(page, "Hello")
        problem = (await page.finished())["problem"]
        assert problem["kind"] == "model_ended"
        assert "unknown model architecture" in problem["detail"]
        assert world.engine.server.state == "off"

        page = await chat_with(world, tmp_path, "Robin")
        await world.send(page, "Tell me slowly, then crash now")
        assert (await page.finished())["problem"]["kind"] == "model_ended"
        await world.send(page, "Hello")
        await page.until(lambda: page.text() == "You said: Hello")

    live(check)


def test_a_file_that_is_gone_is_marked(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        page = await chat_with(world, tmp_path)
        file = tmp_path / "Robin.gguf"
        file.rename(tmp_path / "away.gguf")
        await world.send(page, "Hello")
        assert (await page.finished())["problem"]["kind"] == "no_file"
        here = next(one for one in page.events if one["kind"] == "sources")["sources"][0]
        assert here["models"][0]["missing"] is True

    live(check)


def test_an_unused_model_rests(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        page = await chat_with(world, tmp_path)
        await world.send(page, "Hello")
        await page.finished()
        server = world.engine.server
        while world.engine.replies.titles:  # it still looks for a title
            await asyncio.sleep(0.01)
        assert server._sleep
        assert 890 < server._sleep.when() - asyncio.get_running_loop().time() < 901
        await world.http.patch("/api/settings", json={"rest_after": 0})
        assert server._sleep is None
        process = server.process
        assert process
        await server.rest()
        assert (server.state, alive(process.pid)) == ("off", False)

    live(check)


def test_two_chats_share_one_model(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        pages: list[Page] = [await chat_with(world, tmp_path) for _ in range(2)]
        await asyncio.gather(*(world.send(page, "Hello") for page in pages))
        replies: list[dict[str, Any]] = [await page.finished() for page in pages]
        assert [reply["state"] for reply in replies] == ["done", "done"]

        await world.send(pages[0], "Tell me slowly")
        await pages[0].until(pages[0].text)
        first = pages[0].messages[-1]["id"]
        await world.send(pages[1], "And me")
        await asyncio.sleep(0.1)
        local = (await world.http.get("/api/state")).json()["local"]
        assert local["answering"] == first and not pages[1].text(), "so the page can say who waits"
        await world.http.post(f"/api/chats/{pages[0].chat}/stop")
        await pages[1].until(lambda: pages[1].text() == "You said: And me")
        while world.engine.replies.titles:
            await asyncio.sleep(0.01)
        assert (await world.http.get("/api/state")).json()["local"]["answering"] is None

    live(check)


def loads(world: World) -> list[str]:
    """Which models were put into the memory, one after the other."""
    found: list[str] = []
    really = world.engine.server._launch

    async def launch(program: Path, file: Any, chosen: int) -> None:
        found.append(file.path.stem)
        await really(program, file, chosen)

    world.engine.server._launch = launch  # type: ignore[method-assign]
    return found


def test_two_models_take_turns_and_not_after_every_step(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        first, second = [await chat_with(world, tmp_path, name, tools=True) for name in ("Robin", "Wren")]
        loaded = loads(world)
        await world.connect("tasks")
        steps = "\n".join(["call tasks_list_tasks {}"] * 3)
        await world.send(first, f"Which are open?\n{steps}")
        await first.until(lambda: [one for one in first.messages[-1]["parts"] if one["kind"] == "action"])
        await world.send(second, "And me")
        local = (await world.http.get("/api/state")).json()["local"]
        assert local["answering"] == first.messages[-1]["id"], "so the page can say who waits, also between two steps"
        assert (await first.finished())["state"] == "done"
        assert (await second.finished())["state"] == "done"
        assert second.text() == "You said: And me"
        while world.engine.replies.titles:
            await asyncio.sleep(0.01)
        assert loaded == ["Robin", "Wren"], "the title of the first chat is written by whoever is there"
        for page in (first, second):
            assert (await world.http.get(f"/api/chats/{page.chat}")).json()["chat"]["title"] != "What"
        assert (await world.http.get("/api/state")).json()["local"]["answering"] is None

    live(check)


def test_another_model_goes_on_with_the_chat(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        page, other = [await chat_with(world, tmp_path, name) for name in ("Robin", "Wren")]
        robin, wren = [
            (await world.http.get(f"/api/chats/{one.chat}")).json()["chat"]["model"] for one in (page, other)
        ]
        loaded = loads(world)

        async def switch(model: str) -> None:
            (await world.http.patch(f"/api/chats/{page.chat}", json={"model": model})).raise_for_status()

        await world.send(page, "One")
        await page.finished()
        await switch(wren)
        await world.send(page, "Two")
        reply = await page.finished()
        assert (page.text(), reply["model"]) == ("You said: Two", wren)
        # While it writes, the choice counts for the next answer.
        await world.send(page, "Tell me slowly")
        await page.until(page.text)
        await switch(robin)
        assert page.messages[-1]["model"] == wren
        await world.http.post(f"/api/chats/{page.chat}/stop")
        await page.finished()
        await world.send(page, "Three")
        assert (await page.finished())["model"] == robin
        assert loaded == ["Robin", "Wren", "Robin"]

    live(check)


def test_a_newer_program_takes_the_place_of_older_ones_only(live: Live) -> None:
    async def check(here: World) -> None:
        server = here.engine.server
        for name in ("llama-b1-cpu", "python-3.14", "made"):
            (server.programs / name).mkdir(parents=True)
        (server.programs / "made" / PROGRAM).touch()
        with tarfile.open(server.programs / "new.tar.gz", "w:gz") as file:
            file.add(server.programs / "made", "build")
        folder = server.programs / f"llama-{catalog.BUILD}-cpu"
        new = catalog.File("new.tar.gz", "", 1, "")
        await server._unpack(Download("llama.cpp", "llama.cpp", (new,), server.programs, AsyncMock()), folder)
        assert {one.name for one in server.programs.iterdir()} == {folder.name, "python-3.14", "made"}

    live(check)
