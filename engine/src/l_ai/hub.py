"""Tells every open page what happens, in numbered events.

A page that was away names the last number it saw and gets the rest. If that is too long ago, or the engine was
started again in between, it is told to load everything anew.
"""

import asyncio
import json
import secrets
from collections import deque
from collections.abc import AsyncIterator, Callable
from typing import Any

REMEMBERED = 5000
WAITING = 10_000
HEARTBEAT = 20
RETRY = 400  # milliseconds until a page that lost us asks again


class Hub:
    def __init__(self) -> None:
        self.run = secrets.token_hex(4)
        self.number = 0
        self._past: deque[tuple[int, str]] = deque(maxlen=REMEMBERED)
        self._pages: set[asyncio.Queue[str | None]] = set()
        self._closed = False
        self.heard: list[Callable[[str], None]] = []  # parts of the engine that want to know too

    @property
    def now(self) -> str:
        """The number of the newest event, to send along with a snapshot."""
        return f"{self.run}-{self.number}"

    def tell(self, kind: str, **data: Any) -> None:
        self.number += 1
        for one in self.heard:
            one(kind)
        said = json.dumps({"kind": kind, **data}, ensure_ascii=False).encode(errors="replace").decode()
        text = f"id: {self.now}\ndata: {said}\n\n"  # one broken letter would end the updates of every page
        self._past.append((self.number, text))
        for page in list(self._pages):
            if page.qsize() >= WAITING:  # it stopped reading; it can come back later and catch up
                self._pages.discard(page)
                page.put_nowait(None)
            else:
                page.put_nowait(text)

    def _missed(self, last: str) -> list[str] | None:
        run, _, number = last.partition("-")
        if run != self.run or not number.isdecimal() or int(number) > self.number:
            return None
        if int(number) < self.number - len(self._past):
            return None
        return [text for at, text in self._past if at > int(number)]

    async def listen(self, last: str) -> AsyncIterator[str]:
        if self._closed:
            return
        missed = self._missed(last)
        page: asyncio.Queue[str | None] = asyncio.Queue()
        self._pages.add(page)
        try:
            yield f"retry: {RETRY}\n\n"
            if missed is None:
                yield f"id: {self.now}\ndata: {json.dumps({'kind': 'anew'})}\n\n"
            else:
                yield ": hello\n\n"
                for text in missed:
                    yield text
            while True:
                try:
                    async with asyncio.timeout(HEARTBEAT):
                        found = await page.get()
                except TimeoutError:
                    yield ": still here\n\n"
                    continue
                if found is None:
                    return
                yield found
        finally:
            self._pages.discard(page)

    def close(self) -> None:
        self._closed = True
        for page in self._pages:
            page.put_nowait(None)
        self._pages.clear()
