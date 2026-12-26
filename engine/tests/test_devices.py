"""L-Ai's own way between two computers. Both are real engines with the real program between them, over a relay here."""

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest

from conftest import serving
from l_ai import devices
from l_ai.devices import Far, program, read_code, write_code
from l_ai.engine import Engine
from l_ai.guard import Keys
from l_ai.server import listen

EXAMPLES = Path(__file__).parents[2] / "link" / "target" / "debug" / "examples"
RELAY = EXAMPLES / ("relay.exe" if sys.platform == "win32" else "relay")
FAR = Far("ab" * 32, "https://relay.example.org/", True)
SAME = "AQGrq6urq6urq6urq6urq6urq6urq6urq6urq6urq6urqzAxMjM0NTY3ODlhYmNkZWZodHRwczovL3JlbGF5LmV4YW1wbGUub3JnLw"


def test_a_code_holds_what_the_other_computer_needs() -> None:
    code = write_code(FAR, b"0123456789abcdef")
    assert read_code(code) == (FAR, b"0123456789abcdef".hex())
    assert code == SAME, "the page on the phone reads the same one: code.test.ts"
    assert read_code(f" https://example.org/l-ai/#{code}\n") == (FAR, b"0123456789abcdef".hex())
    assert read_code(write_code(Far("cd" * 32, "", False), bytes(16))) == (Far("cd" * 32, "", False), "00" * 16)
    for other in ("", "hello", code[:40], "https://kim-pc.tail0000.ts.net", "x" * 100, code[:-3] + "é"):
        assert read_code(other) is None
    assert read_code(write_code(Far("ab" * 32, "http://10.0.0.1/", True), bytes(16))) is None


@pytest.fixture(scope="module")
def relay() -> Iterator[str]:
    if not program() or not (exe := Path(os.environ.get("L_AI_TEST_RELAY", RELAY))).is_file():
        if os.environ.get("CI"):
            pytest.fail("the program or the relay isn't built")
        pytest.skip("needs `cargo build` and the example `relay` in link/")
    process = subprocess.Popen([exe], stdout=subprocess.PIPE, text=True)
    assert process.stdout
    yield process.stdout.readline().strip()
    process.kill()
    process.wait()


def prepare(folder: Path) -> None:
    (folder / "page").mkdir(parents=True, exist_ok=True)
    (folder / "page" / "index.html").write_text(f"<html ><p>{folder.name}")
    (folder / "page" / "away.html").write_text("away")


@asynccontextmanager
async def computer(folder: Path) -> AsyncIterator[tuple[Engine, httpx2.AsyncClient]]:
    prepare(folder)
    engine = Engine(folder)
    sock = listen(0)
    port = sock.getsockname()[1]
    async with serving(engine.app(Keys("secret"), port, folder / "page"), port, sock) as address:
        about = {"Origin": address, "Cookie": f"l-ai-{port}=secret"}
        async with httpx2.AsyncClient(base_url=address, headers=about, timeout=40) as http:
            try:
                yield engine, http
            finally:
                await engine.end()
    engine.close()


async def ask(http: httpx2.AsyncClient, method: str, path: str, values: Any = None) -> tuple[int, Any]:
    answer = await http.request(method, f"/api{path}", json=values if method != "GET" else None)
    return answer.status_code, answer.json()


async def until(what: Any, seconds: float = 15) -> None:
    async with asyncio.timeout(seconds):
        while not what():
            await asyncio.sleep(0.02)


def test_a_laptop_looks_into_the_other_computer(relay: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L_AI_PAGE", str(tmp_path / "laptop" / "page"))

    async def run() -> None:
        async with computer(tmp_path / "pc") as (pc, there), computer(tmp_path / "laptop") as (laptop, here):
            assert (await ask(there, "POST", "/link", {"do": "relay", "relay": relay}))[0] == 200
            assert pc.devices._process is None, "nothing runs before somebody wants it"
            status, found = await ask(there, "POST", "/link", {"do": "code"})
            assert status == 200, found
            code = found["code"]
            chat = pc.chats.create(None, None)

            wrong = write_code(read_code(code)[0], bytes(16))  # type: ignore[index]
            assert await ask(here, "POST", "/window", {"to": wrong}) == (400, {"problem": "window_code_used"})
            assert not laptop.devices._process and not pc.devices.all()

            assert await ask(here, "POST", "/window", {"to": code}) == (200, {})
            state = (await ask(here, "GET", "/state"))[1]
            assert state["here"] is False and state["window"]["to"]
            assert [one["id"] for one in state["chats"]] == [chat] and not laptop.chats.briefs()
            assert (await here.get("/")).text.endswith("<p>pc")
            [device] = state["devices"]["all"]
            await until(lambda: pc.devices.all()[0]["straight"])
            assert await ask(here, "POST", "/window", {"to": code}) == (400, {"problem": "window_code_used"})

            # What belongs to the other computer itself isn't done from here.
            assert (await ask(here, "POST", "/link", {"do": "code"}))[0] == 403
            assert (await ask(here, "DELETE", f"/link/{device['id']}"))[0] == 403
            assert (await ask(here, "PATCH", "/settings", {"models_folder": "/"}))[0] == 403
            pc.sources._save([{"id": "cloud", "kind": "openai", "name": "OpenAI", "address": "", "models": []}])
            for method, path in (("DELETE", "/sources/cloud"), ("POST", "/downloads/qwen3.5-2b")):
                assert await ask(here, method, path) == (403, {"problem": "only_there"})
            assert pc.sources.all() and not pc.sources.downloads.all

            large = os.urandom(3_000_000)
            sent = await here.post("/api/files?name=noise.bin", content=large)
            assert sent.status_code in (400, 415, 422), "it arrived whole, and isn't a file that L-Ai can read"

            async with here.stream("GET", "/api/events") as events:
                lines = events.aiter_lines()
                assert await anext(lines)
                began = time.monotonic()
                pc.hub.tell("test", word="مرحبًا")
                async for line in lines:
                    if "مرحبًا" in line:
                        break
                assert time.monotonic() - began < 1
                # Removed over there: it is out at once, also with what was still open.
                assert (await ask(there, "DELETE", f"/link/{device['id']}"))[0] == 200
                async with asyncio.timeout(5):
                    async for _ in lines:
                        pass
            assert (await ask(here, "GET", "/state"))[0] == 502
            assert (await here.get("/")).text == "away"
            await until(lambda: pc.devices._process is None)
            assert await ask(here, "POST", "/window", {"to": None}) == (200, {})
            assert (await ask(here, "GET", "/state"))[1]["here"] is True

    asyncio.run(run())


def test_it_comes_back_by_itself(relay: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("L_AI_PAGE", str(tmp_path / "laptop" / "page"))

    async def run() -> None:
        async with computer(tmp_path / "laptop") as (laptop, here):
            async with computer(tmp_path / "pc") as (pc, there):
                await ask(there, "POST", "/link", {"do": "relay", "relay": relay})
                code = (await ask(there, "POST", "/link", {"do": "code"}))[1]["code"]
                assert (await ask(here, "POST", "/window", {"to": code}))[0] == 200
                id = pc.devices.id
            assert (await ask(here, "GET", "/state"))[0] == 502, "the other computer is off"
            async with computer(tmp_path / "pc") as (pc, there):
                await until(lambda: pc.devices._found_at)
                assert pc.devices.id == id, "the key stays the same"
                began = time.monotonic()
                assert (await ask(here, "GET", "/state"))[0] == 200
                print("came back in", time.monotonic() - began)
                assert laptop.devices._process
                laptop.devices._process.kill()
                await until(lambda: not laptop.devices._at)
                assert (await ask(here, "GET", "/state"))[0] == 200
                assert await ask(here, "POST", "/window", {"to": None}) == (200, {})
                assert not pc.devices.all(), "it said goodbye"

    asyncio.run(run())


def test_the_code_is_worth_nothing_after_some_wrong_ones(
    relay: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        async with computer(tmp_path / "pc") as (pc, there), computer(tmp_path / "laptop") as (_, here):
            await ask(there, "POST", "/link", {"do": "relay", "relay": relay})
            code = (await ask(there, "POST", "/link", {"do": "code"}))[1]["code"]
            found = read_code(code)
            assert found
            for _ in range(devices.TRIES):
                await ask(here, "POST", "/window", {"to": write_code(found[0], bytes(16))})
            assert not pc.devices.awaiting
            assert (await ask(here, "POST", "/window", {"to": code}))[0] == 400
            assert not pc.devices.all()

            # Nobody gets in by saying the right names to the engine itself.
            for headers in ({"L-Ai-Link": "x", "L-Ai-Device": "ab"}, {"L-Ai-Link": pc.devices.secret}):
                assert (await there.get("/api/state", headers=headers)).status_code == 403
            headers = {"L-Ai-Link": pc.devices.secret, "L-Ai-Device": "ab"}
            assert (await there.get("/api/state", headers=headers)).status_code == 403
            assert (await ask(there, "POST", "/link", {"do": "relay", "relay": "ftp://x"}))[0] == 400

    asyncio.run(run())
