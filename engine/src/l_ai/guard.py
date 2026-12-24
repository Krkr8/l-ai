"""Keeps other programs, web pages and people out of the local server.

Being on 127.0.0.1 is not enough: any web page can send requests there, and a hostile name can be pointed at
it. So every request must name this server in `Host`, must not come from another page, and must carry the
secret cookie. The cookie is handed over once, for a ticket that works a single time.

The person's other devices come in by two other doors, and need no cookie there: through Tailscale, which says who they
are, see `remote.py`, or through L-Ai's own way, where they prove it with a key, see `devices.py`. What they ask for is
marked, and some things can only be done at the computer itself.
"""

import hmac
import secrets
import time
from collections.abc import Callable
from http.cookies import CookieError, SimpleCookie

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

TICKET_SECONDS = 60

PAGE_RULES = "; ".join(
    [
        "default-src 'none'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self'",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ]
)

HEADERS = {
    "Content-Security-Policy": PAGE_RULES,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(self), geolocation=()",
}


class Keys:
    """The secret of this install, and the tickets that can be exchanged for it."""

    def __init__(self, secret: str) -> None:
        self.secret = secret
        self._tickets: dict[str, float] = {}

    def ticket(self) -> str:
        now = time.monotonic()
        self._tickets = {name: until for name, until in self._tickets.items() if until > now}
        ticket = secrets.token_urlsafe(32)
        self._tickets[ticket] = now + TICKET_SECONDS
        return ticket

    def redeem(self, ticket: str) -> bool:
        until = self._tickets.pop(ticket, None)
        return until is not None and until > time.monotonic()

    def opens(self, secret: str) -> bool:
        return hmac.compare_digest(secret.encode(), self.secret.encode())


# Gets the host, the path and who it is from, and gives back the path to go to, if this one may come in.
Door = Callable[[str, str, list[str]], str | None]
# Gets what the program for other devices says about itself and about the device, and the path. Says who may come in.
Link = Callable[[list[str], list[str], str], bool]


class Guard:
    """Refuses everything that is not this app's own page."""

    def __init__(
        self,
        app: ASGIApp,
        keys: Keys,
        port: int,
        open_paths: tuple[str, ...],
        say: Callable[[str], str],
        door: Door = lambda *_: None,
        link: Link = lambda *_: False,
    ) -> None:
        self.app = app
        self.say = say
        self.door = door
        self.link = link
        self.keys = keys
        self.host = f"127.0.0.1:{port}"
        self.cookie = f"l-ai-{port}"  # cookies are shared between ports, so the name tells them apart
        self.open_paths = open_paths  # those that end with a slash stand for everything below them

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return  # no WebSockets here; the server closes the connection

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        headers = Headers(scope=scope)
        if "l-ai-link" in headers:
            devices = headers.getlist("l-ai-device")
            if ".." in scope["path"] or not self.link(headers.getlist("l-ai-link"), devices, scope["path"]):
                await PlainTextResponse(self.say("door.closed"), 403)(scope, receive, send_with_headers)
                return
            await self.app({**scope, "from_afar": True, "device": devices[0]}, receive, send_with_headers)
            return
        found = self.from_afar(scope)
        if found:
            scope = {**scope, "path": found, "raw_path": found.encode(), "from_afar": True}
        if problem := self.problem(scope, bool(found)):
            await PlainTextResponse(self.say(f"door.{problem}"), 403)(scope, receive, send_with_headers)
            return
        await self.app(scope, receive, send_with_headers)

    def from_afar(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if len(hosts) != 1 or hosts == [self.host] or "tailscale-funnel-request" in headers:
            return None
        return self.door(hosts[0], scope["path"], headers.getlist("tailscale-user-login"))

    def problem(self, scope: Scope, from_afar: bool) -> str | None:
        """Why this isn't let in, as a name among the texts."""
        headers = Headers(scope=scope)
        if headers.getlist("host") != [self.host] and not from_afar:
            return "address"
        here = f"https://{headers['host']}" if from_afar else f"http://{self.host}"
        origin = headers.get("origin")
        changes = scope["method"] not in ("GET", "HEAD")
        if (origin is not None or changes) and origin != here:
            return "other_page"
        path = scope["path"]
        if ".." in path:
            return "no_place"
        if any(path == one or (one.endswith("/") and path.startswith(one)) for one in self.open_paths):
            return "only_here" if from_afar else None
        # On the phone, a link may lead here. What it opens is the empty page, as a page of its own and never inside of
        # another one; everything that stands in it is asked for later.
        opens = from_afar and scope["method"] == "GET" and path == "/" and headers.get("sec-fetch-dest") == "document"
        if headers.get("sec-fetch-site") not in (None, "same-origin", "none") and not opens:
            return "other_page"
        if not from_afar and not self.keys.opens(self._secret(headers)):
            return "closed"
        return None

    def _secret(self, headers: Headers) -> str:
        try:
            morsel = SimpleCookie(headers.get("cookie", "")).get(self.cookie)
        except CookieError:
            return ""
        return morsel.value if morsel else ""
