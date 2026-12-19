"""Fetches large files: with progress, pause and resume, a look at the free space, and a checksum at the end."""

import asyncio
import errno
import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2

from .catalog import File
from .computer import free_space
from .hub import Hub

log = logging.getLogger(__name__)

SPARE = 500_000_000  # bytes that stay free on the disk
TELL_EVERY = 0.25  # seconds
TRIES = 6


class Problem(Exception):
    def __init__(self, kind: str, **facts: Any) -> None:
        super().__init__(kind)
        self.kind = kind
        self.facts = facts


@dataclass(eq=False)
class Download:
    id: str
    name: str
    files: tuple[File, ...]
    folder: Path
    then: Callable[["Download"], Awaitable[None]]
    state: str = "waiting"  # waiting, running, checking, paused, failed, done
    got: int = 0
    problem: dict[str, Any] | None = None
    speed: float = 0  # bytes in a second
    task: asyncio.Task[None] | None = None

    @property
    def size(self) -> int:
        return sum(file.size for file in self.files)

    def as_data(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "state": self.state, "got": self.got, "size": self.size,
            "speed": round(self.speed), "problem": self.problem, "folder": str(self.folder),
        }  # fmt: skip

    def part(self, file: File) -> Path:
        return self.folder / f"{file.name}.part"


class Downloads:
    """One at a time, in the order they were asked for."""

    def __init__(self, hub: Hub, mirror: str | None = None) -> None:
        """[mirror] is asked instead of the real places, by the tests."""
        self.hub = hub
        self.mirror = mirror
        self.all: dict[str, Download] = {}
        self._turn = asyncio.Lock()

    def add(self, download: Download, start: bool = True) -> Download:
        if known := self.all.get(download.id):
            return known
        self.all[download.id] = download
        download.got = self._already(download)
        if start:
            self.resume(download.id)
        else:
            download.state = "paused"
            self._tell(download)
        return download

    def resume(self, id: str) -> None:
        download = self.all[id]
        if download.task is None:
            download.problem = None
            download.state = "waiting"
            download.task = asyncio.create_task(self._run(download))
            self._tell(download)

    async def pause(self, id: str) -> None:
        await self._halt(self.all[id], "paused")

    async def drop(self, id: str) -> None:
        """Ends it and removes what was fetched so far."""
        download = self.all[id]
        await self._halt(download, "gone")
        if download.state == "done":
            return  # it was faster
        del self.all[id]
        for file in download.files:
            download.part(file).unlink(missing_ok=True)

    async def finished(self, id: str) -> None:
        """Waits for it. Complains when it doesn't work out."""
        download = self.all.get(id)
        if download and download.task:
            await asyncio.wait([download.task])
            if download.state != "done":
                raise Problem(**(download.problem or {"kind": "paused"}))

    async def end(self) -> None:
        for download in self.all.values():
            if download.task:
                download.task.cancel()
                await asyncio.wait([download.task])

    async def _halt(self, download: Download, state: str) -> None:
        if download.task:
            download.task.cancel()
            await asyncio.wait([download.task])
        if download.state != "done":
            download.state = state
            self._tell(download)

    def _tell(self, download: Download) -> None:
        self.hub.tell("download", download=download.as_data())

    def _already(self, download: Download) -> int:
        got = 0
        for file in download.files:
            if _size(download.folder / file.name) == file.size:
                got += file.size
            else:
                got += min(_size(download.part(file)), file.size)
        return got

    async def _run(self, download: Download) -> None:
        try:
            async with self._turn:
                download.state = "running"
                self._tell(download)
                await self._fetch(download)
                await download.then(download)
            download.state = "done"
            del self.all[download.id]
        except asyncio.CancelledError:
            download.state = "paused"
        except Problem as problem:
            download.state, download.problem = "failed", {"kind": problem.kind, **problem.facts}
        except OSError as error:
            log.warning("a download failed: %s", error)
            full = error.errno == errno.ENOSPC
            download.state, download.problem = "failed", {"kind": "no_space" if full else "cant_write"}
        except Exception:
            log.exception("a download failed")
            download.state, download.problem = "failed", {"kind": "failed"}
        finally:
            download.task, download.speed = None, 0
        self._tell(download)

    async def _fetch(self, download: Download) -> None:
        download.folder.mkdir(parents=True, exist_ok=True)
        download.got = self._already(download)
        need, free = download.size - download.got + SPARE, free_space(download.folder)
        if need > free:
            raise Problem("no_space", need=need, free=free)
        before = 0
        for file in download.files:
            if _size(download.folder / file.name) != file.size:
                await self._one(download, file, before)
            before += file.size
            download.got = before

    async def _one(self, download: Download, file: File, before: int) -> None:
        part = download.part(file)
        tries = 0
        while (have := _size(part)) < file.size:
            try:
                await self._stream(download, file, part, before)
            except httpx2.HTTPError as error:
                # It goes on where it stopped. Only several failures without any progress end it.
                tries = 0 if _size(part) > have else tries + 1
                log.info("download of %s: %s", file.name, type(error).__name__)
                if tries >= TRIES:
                    raise Problem("unreachable") from error
                await asyncio.sleep(min(2**tries, 20) / 2)
        download.state = "checking"
        self._tell(download)
        if _size(part) != file.size or await asyncio.to_thread(_sha256, part) != file.sha256:
            part.unlink(missing_ok=True)
            raise Problem("damaged")
        part.replace(download.folder / file.name)
        download.state = "running"

    async def _stream(self, download: Download, file: File, part: Path, before: int) -> None:
        have = _size(part)
        headers = {"Range": f"bytes={have}-"} if have else {}
        url = f"{self.mirror}/{file.name}" if self.mirror else file.url
        timeout = httpx2.Timeout(30, connect=15)
        async with (
            httpx2.AsyncClient(follow_redirects=True, timeout=timeout) as http,
            http.stream("GET", url, headers=headers) as response,
        ):
            if response.status_code not in (200, 206):
                raise Problem("refused", status=response.status_code)
            if response.status_code == 200:
                have = 0  # it doesn't know how to go on, so it starts again
            told = time.monotonic()
            since, at = told, have
            with part.open("ab" if have else "wb") as out:
                async for chunk in response.aiter_raw():
                    out.write(chunk)
                    have += len(chunk)
                    if have > file.size:
                        break  # not the file we asked for; the checksum says so
                    now = time.monotonic()
                    if now - told >= TELL_EVERY:
                        told = now
                        if now - since >= 2:
                            pace = (have - at) / (now - since)
                            download.speed = pace if not download.speed else 0.6 * download.speed + 0.4 * pace
                            since, at = now, have
                        download.got = before + have
                        self._tell(download)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()
