"""Fetching large files."""

import asyncio
import hashlib
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from conftest import serving
from l_ai import downloads as module
from l_ai.catalog import File
from l_ai.downloads import Download, Downloads, Problem
from l_ai.hub import Hub
from l_ai.server import listen

CONTENT = bytes(range(256)) * 8000  # 2 MB


@dataclass
class Place:
    """Hands out one file, with the troubles a test asks for."""

    asked: list[str] = field(default_factory=list)
    break_at: int | None = None  # ends the connection there, once
    pace: float = 0.0
    status: int = 0
    content: bytes = CONTENT

    async def file(self, request: Request) -> Response:
        asked = request.headers.get("range", "")
        self.asked.append(asked)
        if self.status:
            return Response(status_code=self.status)
        start = int(asked.removeprefix("bytes=").removesuffix("-") or 0) if asked else 0

        async def parts() -> AsyncIterator[bytes]:
            for at in range(start, len(self.content), 100_000):
                if self.break_at is not None and at >= self.break_at:
                    self.break_at = None
                    raise ConnectionError("broken on purpose")
                yield self.content[at : at + 100_000]
                await asyncio.sleep(self.pace)

        return StreamingResponse(
            parts(), 206 if start else 200, headers={"Content-Length": str(len(self.content) - start)}
        )


Check = Callable[[Downloads, Download, Place], Awaitable[None]]


@asynccontextmanager
async def place() -> AsyncIterator[tuple[Place, str]]:
    here = Place()
    sock = listen(0)
    app = Starlette(routes=[Route("/file", here.file)])
    async with serving(app, sock.getsockname()[1], sock) as address:
        yield here, f"{address}/file"


@pytest.fixture
def run(tmp_path: Path) -> Callable[[Check], None]:
    def go(check: Check) -> None:
        async def inner() -> None:
            async with place() as (here, url):
                file = File("model.gguf", url, len(CONTENT), hashlib.sha256(CONTENT).hexdigest())

                async def then(_: Download) -> None:
                    pass

                all = Downloads(Hub())
                await check(all, Download("a", "A", (file,), tmp_path / "models", then), here)
                await all.end()

        asyncio.run(inner())

    return go


async def until(check: Callable[[], Any]) -> None:
    async with asyncio.timeout(10):
        while not check():
            await asyncio.sleep(0.005)


def test_a_file_arrives_whole(run: Callable[[Check], None], tmp_path: Path) -> None:
    async def check(all: Downloads, download: Download, _: Place) -> None:
        all.add(download)
        await all.finished("a")
        assert (tmp_path / "models/model.gguf").read_bytes() == CONTENT
        assert (download.state, download.got, all.all) == ("done", len(CONTENT), {})
        assert [one.name for one in (tmp_path / "models").iterdir()] == ["model.gguf"]

    run(check)


def test_it_goes_on_where_the_connection_broke(run: Callable[[Check], None], tmp_path: Path) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        here.break_at = 1_000_000
        all.add(download)
        await all.finished("a")
        assert (tmp_path / "models/model.gguf").read_bytes() == CONTENT
        assert len(here.asked) == 2
        assert here.asked[1].startswith("bytes=")

    run(check)


def test_pause_and_go_on_after_a_restart(run: Callable[[Check], None], tmp_path: Path) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        here.pace = 0.02
        all.add(download)
        part = tmp_path / "models/model.gguf.part"
        await until(lambda: part.exists() and part.stat().st_size > 300_000)
        await all.pause("a")
        assert download.state == "paused"
        have = part.stat().st_size
        assert have < len(CONTENT)

        later = Downloads(all.hub)  # as after a restart
        again = later.add(Download("a", "A", download.files, download.folder, download.then), start=False)
        assert (again.state, again.got) == ("paused", have)
        here.pace = 0
        later.resume("a")
        await later.finished("a")
        assert here.asked[-1] == f"bytes={have}-"
        assert (tmp_path / "models/model.gguf").read_bytes() == CONTENT

    run(check)


def test_a_damaged_file_is_not_kept(run: Callable[[Check], None], tmp_path: Path) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        here.content = CONTENT[:-1] + b"?"
        all.add(download)
        with pytest.raises(Problem, match="damaged"):
            await all.finished("a")
        assert list((tmp_path / "models").iterdir()) == []
        here.content = CONTENT
        all.resume("a")
        await all.finished("a")

    run(check)


def test_there_has_to_be_room(run: Callable[[Check], None], monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        monkeypatch.setattr(module, "free_space", lambda _: 1000)
        all.add(download)
        with pytest.raises(Problem, match="no_space"):
            await all.finished("a")
        assert here.asked == []
        assert download.as_data()["problem"]["free"] == 1000

    run(check)


def test_a_refusal_is_told(run: Callable[[Check], None]) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        here.status = 403
        all.add(download)
        with pytest.raises(Problem, match="refused"):
            await all.finished("a")

    run(check)


def test_dropping_leaves_nothing(run: Callable[[Check], None], tmp_path: Path) -> None:
    async def check(all: Downloads, download: Download, here: Place) -> None:
        here.pace = 0.1
        all.add(download)
        await until(lambda: download.got > 0)
        await all.drop("a")
        assert list((tmp_path / "models").iterdir()) == []
        assert all.all == {}

    run(check)
