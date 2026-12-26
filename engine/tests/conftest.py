"""The real engine and the fake model server, each on a port of its own, in this process."""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from starlette.types import ASGIApp

from connector_server import FakeConnectors
from l_ai import backup
from l_ai.engine import Engine
from l_ai.guard import Keys
from l_ai.server import listen
from model_server import THINKERS, FakeModels


@pytest.fixture(autouse=True)
def no_real_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never write into the keyring of whoever runs them."""
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", "unix:path=/nowhere/at/all")


@pytest.fixture(autouse=True)
def own_folders(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Nor into their documents and downloads."""
    monkeypatch.setenv("L_AI_DOCUMENTS", str(tmp_path / "documents"))
    monkeypatch.setenv("L_AI_MICROPHONE", "/nowhere/at/all")
    monkeypatch.setenv("L_AI_SPEAKER", "/nowhere/at/all")
    monkeypatch.setenv("L_AI_DOWNLOADS", str(tmp_path / "downloads"))


@asynccontextmanager
async def serving(app: ASGIApp, port: int, sock: Any) -> AsyncIterator[str]:
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=1))
    task = asyncio.create_task(server.serve([sock]))
    while not server.started:
        await asyncio.sleep(0.005)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


class Page:
    """A page that follows the events, as the real one does, and keeps its own copy of one chat."""

    def __init__(self, http: httpx2.AsyncClient, chat: str) -> None:
        self.http = http
        self.chat = chat
        self.messages: list[dict[str, Any]] = []
        self.last = ""
        self.events: list[dict[str, Any]] = []
        self._task: asyncio.Task[None] | None = None

    async def load(self) -> None:
        found = (await self.http.get(f"/api/chats/{self.chat}")).raise_for_status().json()
        self.messages, self.last = found["messages"], found["now"]

    async def open(self) -> "Page":
        if not self.last:
            await self.load()
        self._task = asyncio.create_task(self._follow())
        return self

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.wait([self._task])

    async def _follow(self) -> None:
        async with self.http.stream("GET", "/api/events", headers={"Last-Event-ID": self.last}) as stream:
            number = ""  # some events have none: those of a laptop that is a window to another computer
            async for line in stream.aiter_lines():
                if line.startswith("id: "):
                    number = line[4:]
                elif line.startswith("data: "):
                    await self._take(json.loads(line[6:]))
                    self.last = number or self.last
                    number = ""

    async def _take(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        if event["kind"] == "anew":
            await self.load()
        if event.get("chat") != self.chat:
            return
        if event["kind"] == "path":
            self.messages = event["messages"]
        elif event["kind"] == "message":
            self._put(self.messages, event["message"])
        elif event["kind"] in ("part", "text"):
            message = next(one for one in self.messages if one["id"] == event["message"])
            if event["kind"] == "part":
                self._put(message["parts"], event["part"])
            else:
                next(part for part in message["parts"] if part["id"] == event["part"])["text"] += event["text"]

    def _put(self, found: list[dict[str, Any]], new: dict[str, Any]) -> None:
        for index, one in enumerate(found):
            if one["id"] == new["id"]:
                found[index] = new
                return
        found.append(new)

    def text(self, index: int = -1) -> str:
        if not self.messages:
            return ""
        return "".join(part["text"] for part in self.messages[index]["parts"] if part["kind"] == "text")

    async def until(self, check: Callable[[], Any], seconds: float = 10) -> None:
        end = time.monotonic() + seconds
        while not check():
            if time.monotonic() > end:
                raise AssertionError(f"waited too long; the page shows {json.dumps(self.messages)[-1500:]}")
            await asyncio.sleep(0.005)

    async def finished(self) -> dict[str, Any]:
        # What was finished before a retry or a "no" still stands here until the page has heard of the new round.
        now = (await self.http.get(f"/api/chats/{self.chat}")).raise_for_status().json()["now"]
        await self.until(lambda: _reached(self.last, now))
        await self.until(
            lambda: (
                self.messages and self.messages[-1]["role"] == "assistant" and self.messages[-1]["state"] != "writing"
            )
        )
        return self.messages[-1]


def _reached(last: str, now: str) -> bool:
    (run, number), (run_now, number_now) = last.split("-"), now.split("-")
    return run != run_now or int(number) >= int(number_now)


@dataclass
class World:
    engine: Engine
    http: httpx2.AsyncClient
    models: FakeModels
    connectors: FakeConnectors
    connector_home: str
    opened: list[str]  # addresses that were shown in the person's browser
    noticed: list[tuple[str, str, str]]  # what was shown on the desktop
    shell: list[dict[str, Any]]  # what the desktop app was told
    keys: int = 0
    pages: list[Page] = field(default_factory=list)

    async def chat(self, model: str, kind: str = "openai") -> Page:
        answer = await self.http.post("/api/chats", json={"model": f"fake-{kind}/{model}"})
        return await self.follow(answer.json()["chat"]["id"])

    async def follow(self, chat: str) -> Page:
        page = await Page(self.http, chat).open()
        self.pages.append(page)
        return page

    async def connect(self, kind: str, name: str = "", **more: Any) -> dict[str, Any]:
        """Adds a connector and agrees to all its tools as they were sorted."""
        wanted = {"address": f"{self.connector_home}/{kind}/mcp", "name": name or kind}
        found = (await self.http.post("/api/connectors", json=wanted)).raise_for_status().json()["connector"]
        if more:
            (await self.http.patch(f"/api/connectors/{found['id']}", json=more)).raise_for_status()
        return await self.agree(found)

    async def without_the_web(self) -> None:
        """Switches off the search that L-Ai brings along."""
        (await self.http.patch("/api/connectors/l-ai-web", json={"on": False})).raise_for_status()

    async def agree(self, found: dict[str, Any]) -> dict[str, Any]:
        tools = {one["name"]: {"print": one["print"], "changes": one["changes"], "on": True} for one in found["tools"]}
        answer = await self.http.put(f"/api/connectors/{found['id']}/tools", json={"tools": tools})
        agreed: dict[str, Any] = answer.raise_for_status().json()["connector"]
        return agreed

    async def send(self, page: Page, text: str, **more: Any) -> httpx2.Response:
        self.keys += 1
        answer = await self.http.post(
            f"/api/chats/{page.chat}/messages", json={"text": text, "key": f"key-{self.keys}", **more}
        )
        if answer.status_code == 201:
            # The page hears about it a moment later. Until then it must not take an older reply for the new one.
            sent = answer.json()["message"]
            await page.until(lambda: any(one["id"] == sent for one in page.messages))
        return answer


MODELS = ["echo", "slow", "fast", "bursts", "thinking", "waits", "tools", "bad-tools", "broken-json", "cut-off", "doer", "speaks", "ponders", "plays", "boaster",
          "error-inside", "too-short", "empty", "suggests", "quiet", "wrong-key", "no-credit", "rate-limit", "overloaded"]  # fmt: skip


def sources(address: str) -> list[dict[str, Any]]:
    return [
        {
            "id": f"fake-{kind}",
            "kind": kind,
            "name": "Fake",
            "address": f"{address}/v1",
            "models": [
                {
                    "name": name,
                    "label": name,
                    "limit": 4096 if name == "small" else 32_000,
                    "sees": True,
                    "away": False,
                    "thinks": name in THINKERS,
                }
                for name in [*MODELS, "small"]
            ],
        }
        for kind in ("openai", "anthropic", "address")
    ]


def _can_be_restored(engine: Engine, folder: Path) -> None:
    """Whatever a test has made: a backup of it is one that L-Ai takes back."""
    target = folder / "everything.zip"
    backup.write(engine.store.folder, target, "", {}, "the tests")
    backup.read(target)
    target.unlink()


@asynccontextmanager
async def world(folder: Path, before: World | None = None) -> AsyncIterator[World]:
    """[before] is the world that ended, to start again with the same folder and the same connectors."""
    page = folder / "page"
    page.mkdir(exist_ok=True)
    (page / "index.html").write_text('<html lang="en"><p>hello</p></html>')
    data = folder / "data"
    data.mkdir(exist_ok=True)
    fake = FakeModels()
    fake_socket = listen(0)
    fake_home = f"http://127.0.0.1:{fake_socket.getsockname()[1]}"
    connectors = before.connectors if before else FakeConnectors()
    connector_socket = listen(int(before.connector_home.rsplit(":")[-1]) if before else 0)
    others = f"http://127.0.0.1:{connector_socket.getsockname()[1]}"
    opened: list[str] = []
    noticed: list[tuple[str, str, str]] = []
    shell: list[dict[str, Any]] = []
    engine = Engine(
        data,
        {
            **dict.fromkeys(("ollama", "lmstudio"), fake_home),
            **dict.fromkeys(("openai", "anthropic", "deepseek"), f"{fake_home}/v1"),
            "google": f"{fake_home}/v1beta",
            "openrouter": f"{fake_home}/many/v1",
            "files": f"{fake_home}/files",
            "web": f"{others}/exa/mcp",
            "parallel": f"{others}/parallel/mcp",
            "pages": f"{others}/pages",
            "weather": f"{others}/weather",
        },
        opened.append,
        lambda title, text, chat: noticed.append((title, text, chat)),
        lambda **said: shell.append(said),
    )
    sock = listen(0)
    port = sock.getsockname()[1]
    async with (
        serving(fake.app(), fake_socket.getsockname()[1], fake_socket) as fake_address,
        serving(connectors.app(), connector_socket.getsockname()[1], connector_socket) as connector_home,
        serving(engine.app(Keys("secret"), port, page), port, sock) as address,
        httpx2.AsyncClient(
            base_url=address, headers={"Cookie": f"l-ai-{port}=secret", "Origin": address}, timeout=20
        ) as http,
    ):
        engine.store.set("sources", sources(fake_address))
        engine.store.set("model", "fake-openai/echo")
        here = World(engine, http, fake, connectors, connector_home, opened, noticed, shell)
        try:
            yield here
            _can_be_restored(engine, folder)
        finally:
            for open_page in here.pages:
                await open_page.close()
            await engine.end()
    engine.close()


Check = Callable[[World], Awaitable[None]]


@pytest.fixture
def live(tmp_path: Path) -> Callable[[Check], None]:
    """Runs a check against a fresh world."""

    def run(check: Check) -> None:
        async def go() -> None:
            async with world(tmp_path) as here:
                await check(here)

        asyncio.run(go())

    return run
