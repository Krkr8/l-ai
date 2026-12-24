"""The local web server: the page and its API."""

import socket
import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .guard import Door, Guard, Keys, Link
from .settings import Settings
from .window import Elsewhere, Window

DEFAULT_PORT = 8750
YEAR = 365 * 24 * 60 * 60
ENTER = '<!doctype html><meta name="color-scheme" content="light dark"><script src="/enter.js"></script>'


class Smaller(GZipMiddleware):
    """What goes over L-Ai's own way is packed, because a relay can be slow."""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await (super().__call__ if "device" in scope else self.app)(scope, receive, send)


def listen(port: int) -> socket.socket:
    """A socket on this computer only: [port] when it is free, another one otherwise."""
    for wanted in (port, 0):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if sys.platform == "win32":
            # Without this, Windows lets two programs listen on the same port.
            server.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(("127.0.0.1", wanted))
            server.listen(128)
        except OSError:
            server.close()
            if wanted == 0:
                raise
            continue
        server.setblocking(False)
        return server
    raise AssertionError("unreachable")


def build(
    keys: Keys,
    port: int,
    page: Path,
    settings: Settings,
    routes: list[Route],
    begin: Callable[[], Awaitable[None]],
    door: Door = lambda *_: None,
    window: Window | None = None,
    link: Link = lambda *_: False,
) -> ASGIApp:
    @asynccontextmanager
    async def life(_: Starlette) -> AsyncIterator[None]:
        await begin()
        yield

    async def start(_: Request) -> Response:
        """The page, already in the chosen style, so that no other colour flashes up first."""
        html = (page / "index.html").read_text("utf-8")
        chosen = "".join(f'{name}="{value}" ' for name, value in settings.look().items())
        return HTMLResponse(html.replace("<html ", f"<html {chosen}", 1), headers={"Cache-Control": "no-cache"})

    async def login(request: Request) -> Response:
        if not keys.redeem(request.query_params.get("ticket", "")):
            return PlainTextResponse(settings.say("door.used"), 403)
        response: Response = RedirectResponse("/", 303)
        if "outside" in request.query_params:
            # After a page that isn't ours, a browser holds the new cookie back while it is only sent on.
            response = HTMLResponse(ENTER)
        response.set_cookie(f"l-ai-{port}", keys.secret, max_age=YEAR, path="/", httponly=True, samesite="strict")
        return response

    async def about(_: Request) -> Response:
        return JSONResponse({"version": __version__, "port": port, "default_port": DEFAULT_PORT})

    return Starlette(
        lifespan=life,
        routes=[
            Route("/login", login),
            Route("/api/about", about),
            *routes,
            Route("/", start),
            Mount("/", StaticFiles(directory=page, html=True)),
        ],
        middleware=[
            Middleware(
                Guard,
                keys=keys,
                port=port,
                open_paths=("/login", "/callback", "/callback/"),
                say=settings.say,
                door=door,
                link=link,
            ),
            Middleware(Smaller, compresslevel=6),
            *([Middleware(Elsewhere, window=window)] if window else []),
        ],
    )
