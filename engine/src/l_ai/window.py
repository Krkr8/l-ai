"""This L-Ai as a window to the one on the person's other computer.

The page, the chats and everything else then come from there, through Tailscale, and nothing of it is kept here. Only
what belongs to this computer's own desktop stays with it: the icon beside the clock, the quick box, the start with
the computer, and newer versions of the program.
"""

import asyncio
import json
import logging
import os
import re
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
from starlette.requests import ClientDisconnect, Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__, places
from .hub import Hub
from .settings import Settings
from .store import Store

log = logging.getLogger(__name__)
# Addresses that Tailscale gives. Anything else could be a stranger's page, shown as if it were L-Ai.
ADDRESS = re.compile(r"(?:https://)?((?:[a-z0-9-]+\.){2,}ts\.net)(?::(\d{2,5}))?/?", re.IGNORECASE)
# What this computer answers itself. The page that says that the other one is away needs the last three.
OWN = {
    "/login",
    "/api/desktop",
    "/api/window",
    "/api/window/search",
    "/api/microphone",
    "/away.js",
    "/away.css",
    "/icon.svg",
}
OWN_SETTINGS = ("shortcut", "keep_running", "start_with_system", "look_for_updates")
PASSED_ON = {"accept", "content-type", "content-length", "if-none-match", "last-event-id", "range", "accept-encoding"}
GIVEN_BACK = {"content-type", "content-length", "content-encoding", "etag", "last-modified", "cache-control",
              "content-disposition", "content-security-policy", "vary"}  # fmt: skip


class CantLookIn(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def address_of(text: str) -> str:
    found = ADDRESS.fullmatch(text.strip())
    if not found:
        raise CantLookIn("not_an_address")
    port = found[2]
    return f"https://{found[1].lower()}" + (f":{port}" if port and port != "443" else "")


class Window:
    def __init__(self, store: Store, hub: Hub, settings: Settings, desktop: Callable[[], dict[str, Any]]) -> None:
        self.store = store
        self.hub = hub
        self.settings = settings
        self.desktop = desktop
        self.paused = False  # the model over there
        self.changed: Callable[[], None] = lambda: None
        self._http: httpx2.AsyncClient | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def to(self) -> str | None:
        found = self.store.setting("window_to")
        return found if isinstance(found, str) else None

    def as_data(self) -> dict[str, Any]:
        return {"to": self.to, "version": __version__}

    # --- opening and closing it

    async def open(self, text: str) -> None:
        address = address_of(text)
        await self.check(address)
        self.store.set("window_to", address)
        log.info("this is a window now")
        self._switched()

    async def close(self) -> None:
        self.store.set("window_to", None)
        self.paused = False
        log.info("this is an L-Ai of its own again")
        self._switched()

    def _switched(self) -> None:
        self.changed()
        self.hub.tell("reload")

    async def check(self, address: str) -> None:
        """Whether there is an L-Ai that lets us in."""
        try:
            answer = await self._client().get(
                f"{self._way(address)}/api/state", headers=self._names(address), timeout=15
            )
        except (httpx2.HTTPError, OSError) as error:
            log.info("the other computer: %r", error)
            raise CantLookIn("unreachable") from error
        if answer.status_code == 403:
            raise CantLookIn("not_let_in")
        try:
            found = answer.json()
            fits = answer.status_code == 200 and found["here"] is False and found["version"]
        except (ValueError, KeyError, TypeError):
            fits = False
        if not fits:
            raise CantLookIn("not_l_ai")

    async def search(self, names: list[str]) -> list[dict[str, str]]:
        """The computers among [names] that have an L-Ai which lets us in."""

        async def ask(name: str) -> dict[str, str] | None:
            for address in (f"https://{name}", f"https://{name}:8443"):
                try:
                    answer = await self._client().get(
                        f"{self._way(address)}/api/about", headers=self._names(address), timeout=6
                    )
                    if answer.status_code == 200 and "default_port" in answer.json():
                        return {"name": name.partition(".")[0], "address": address}
                except (httpx2.HTTPError, OSError, ValueError, TypeError):
                    continue
            return None

        return [one for one in await asyncio.gather(*map(ask, names)) if one]

    async def pause(self, on: bool) -> None:
        """From the icon beside the clock. The model is over there."""
        if to := self.to:
            try:
                await self._client().post(f"{self._way(to)}/api/pause", json={"on": on}, headers=self._names(to))
            except (httpx2.HTTPError, OSError) as error:
                log.info("couldn't pause: %r", error)

    def pause_soon(self, on: bool) -> None:
        task = asyncio.create_task(self.pause(on))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def end(self) -> None:
        if self._http:
            await self._http.aclose()

    # --- talking to it

    def _client(self) -> httpx2.AsyncClient:
        if not self._http:
            self._http = httpx2.AsyncClient(timeout=httpx2.Timeout(30, connect=8, read=90), trust_env=False)
        return self._http

    def _way(self, address: str) -> str:
        """Tests have no Tailscale network, so there it goes to a stand-in for it. It still hears the real name."""
        return os.environ.get("L_AI_WINDOW_WAY") or address

    def _names(self, address: str) -> dict[str, str]:
        return {"Host": address.removeprefix("https://"), "Origin": address}

    async def ask(self, request: Request) -> Response:
        """Passes a request of this computer's page on, and what comes back too."""
        to = self.to
        assert to
        path = request.url.path
        values: bytes | AsyncIterator[bytes] = request.stream() if request.method not in ("GET", "HEAD") else b""
        if path == "/api/settings":
            values = await request.body()
            if answer := self._own_settings(values):
                return answer
        headers = {name: value for name, value in request.headers.items() if name in PASSED_ON} | self._names(to)
        if path in ("/api/state", "/api/events"):
            headers["accept-encoding"] = "identity"
        question = f"?{request.url.query}" if request.url.query else ""
        try:
            sent = self._client().build_request(
                request.method, f"{self._way(to)}{path}{question}", headers=headers, content=values or None
            )
            answer_there = await self._client().send(sent, stream=True)
        except (httpx2.HTTPError, OSError) as error:
            log.info("the other computer: %r", error)
            return self._away(path)
        kept = {name: value for name, value in answer_there.headers.items() if name in GIVEN_BACK}
        if path == "/api/state" and answer_there.status_code == 200:
            try:
                return JSONResponse(self._state(json.loads(await answer_there.aread())))
            except (httpx2.HTTPError, OSError, ValueError, KeyError, TypeError):
                return self._away(path)
            finally:
                await answer_there.aclose()
        if path == "/" and answer_there.status_code >= 400:  # Tailscale runs there, but L-Ai doesn't, or not for us
            await answer_there.aclose()
            return self._away(path)
        coming = self._events(answer_there) if path == "/api/events" else _all(answer_there)
        return StreamingResponse(coming, answer_there.status_code, kept)

    def _away(self, path: str) -> Response:
        if path == "/":
            return FileResponse(places.page_folder() / "away.html", headers={"Cache-Control": "no-store"})
        return JSONResponse({"problem": "engine_away"}, 502)

    # --- what stays with this computer

    def _own_settings(self, content: bytes) -> Response | None:
        try:
            values = json.loads(content)
        except ValueError:
            return None
        if not isinstance(values, dict) or not values.keys() & set(OWN_SETTINGS):
            return None
        if values.keys() - set(OWN_SETTINGS):
            return JSONResponse({"problem": "not_understood"}, 400)
        self.settings.change(values)
        return JSONResponse({})

    def _with_own(self, settings: dict[str, Any]) -> dict[str, Any]:
        return {**settings, **{name: self.settings[name] for name in OWN_SETTINGS}}

    def _state(self, state: dict[str, Any]) -> dict[str, Any]:
        self._pausing(state["local"])
        return {
            **state, "here": False, "settings": self._with_own(state["settings"]),
            "desktop": self.desktop(), "window": self.as_data(),
        }  # fmt: skip

    def _pausing(self, local: dict[str, Any]) -> None:
        if self.paused != local.get("paused", False):
            self.paused = not self.paused
            self.changed()

    async def _events(self, answer: httpx2.Response) -> AsyncIterator[bytes]:
        """The events from over there, with those of this computer's own desktop among them."""
        waiting: asyncio.Queue[bytes | None] = asyncio.Queue(1000)

        async def there() -> None:
            try:
                block: list[str] = []
                async for line in answer.aiter_lines():
                    if line:
                        block.append(line)
                    else:
                        await waiting.put(self._event(block))
                        block = []
            except (httpx2.HTTPError, OSError) as error:
                log.info("lost the other computer: %r", error)
            finally:
                await waiting.put(None)

        async def own() -> None:
            listening = self.hub.listen(self.hub.now)
            # How it stands now: what happened while nobody was listening can't be asked for by its number.
            now: list[dict[str, Any]] = [
                {"kind": "settings", "settings": self.settings.all()},
                {"kind": "desktop", "desktop": self.desktop()},
            ]
            for one in now:
                await waiting.put(self._of_ours(f"data: {json.dumps(one)}"))
            async for text in listening:
                if said := self._of_ours(text):
                    await waiting.put(said)
            await waiting.put(None)  # L-Ai ends here

        tasks = [asyncio.create_task(there()), asyncio.create_task(own())]
        try:
            while (found := await waiting.get()) is not None:
                yield found
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await answer.aclose()

    def _event(self, block: list[str]) -> bytes:
        for at, line in enumerate(block):
            # Looked at only when it can matter: most of these are words of a reply.
            if not line.startswith(('data: {"kind": "settings"', 'data: {"kind": "desktop"', 'data: {"kind": "local"')):
                continue
            said = json.loads(line[6:])
            if said["kind"] == "settings":
                said["settings"] = self._with_own(said["settings"])
            elif said["kind"] == "local":
                self._pausing(said["local"])
            else:
                said = {"kind": "desktop", "desktop": self.desktop()}  # that one is about the other computer
            block[at] = f"data: {json.dumps(said, ensure_ascii=False)}"
        return ("\n".join(block) + "\n\n").encode()

    def _of_ours(self, text: str) -> bytes | None:
        data = next((line[6:] for line in text.splitlines() if line.startswith("data: ")), None)
        said = json.loads(data) if data else {}
        kind = said.get("kind")
        if kind == "settings":
            said = {"kind": "own_settings", "settings": {name: said["settings"][name] for name in OWN_SETTINGS}}
        elif kind not in ("desktop", "reload"):
            return None
        # Without a number: the numbers are those of the other computer.
        return f"data: {json.dumps(said, ensure_ascii=False)}\n\n".encode()


async def _all(answer: httpx2.Response) -> AsyncIterator[bytes]:
    try:
        async for part in answer.aiter_raw():
            yield part
    finally:
        await answer.aclose()


class Elsewhere:
    """While this is a window, everything but a few things of its own is asked over there."""

    def __init__(self, app: ASGIApp, window: Window) -> None:
        self.app = app
        self.window = window

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] in OWN or not self.window.to:
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive)
        try:
            response = await self.window.ask(request)
        except ClientDisconnect:
            response = Response(status_code=499)
        await response(scope, receive, send)
