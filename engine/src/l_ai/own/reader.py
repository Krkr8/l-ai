"""Reads a page of the web as text, from this computer and without a service in between.

The address can come from a model, and a model can be talked into things. So only public places are asked: the name is
looked up here, and the connection goes to exactly the address that was checked. A page that sends us on to the
person's router or to another program on this computer leads nowhere.
"""

import asyncio
import ipaddress
import re
import socket
import tempfile
from collections.abc import Iterable
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urljoin, urlsplit

import httpcore2
import httpx2

from . import NotThere

if TYPE_CHECKING:
    from ..files import Files

LARGEST = 6_000_000  # bytes
MOST_HOPS = 6
PATIENCE = 12.0  # seconds
ENOUGH = 400  # letters. A page with fewer probably only shows something with JavaScript
LONGEST = 14_000  # letters of a page that a model gets
WHO = {
    "User-Agent": "Mozilla/5.0 (compatible; L-Ai)",
    "Accept": "text/html,application/xhtml+xml,text/plain,application/pdf;q=0.9,*/*;q=0.5",
    "Accept-Language": "en,*;q=0.5",
}


class Unreadable(Exception):
    """Nothing useful came back. Somebody else may have more luck."""


def public(address: str) -> str:
    """An address that anybody could open. The names of the person's own network are nobody's business."""
    address = address.strip()
    if "://" not in address:
        address = f"https://{address}"
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").rstrip(".").lower()
        port = parts.port
    except ValueError as error:
        raise NotThere("This is no address of a web page.") from error
    private = (".local", ".lan", ".home", ".internal", ".intranet", ".corp", ".ts.net", ".home.arpa", ".localhost")
    if (
        parts.scheme not in ("http", "https")
        or "." not in host
        or not re.search(r"[^\d.]", host)
        or ":" in host
        or host.endswith(private)
        or parts.username
        or parts.password
        or port not in (None, 80, 443)
        or re.search(r"\s", address)
    ):
        raise NotThere("This is no public web page, so it can't be read.")
    return address


class _OnlyPublic(httpcore2.AsyncNetworkBackend):
    """Looks a name up once, refuses private addresses, and connects to what it has checked."""

    def __init__(self) -> None:
        self._inner = httpcore2.AnyIOBackend()

    async def connect_tcp(self, host: str, port: int, timeout: float | None = None,  # noqa: ASYNC109
                          local_address: str | None = None,
                          socket_options: Iterable[Any] | None = None) -> httpcore2.AsyncNetworkStream:  # fmt: skip
        try:
            found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as error:
            raise httpcore2.ConnectError(str(error)) from error
        numbers = list(dict.fromkeys(str(one[4][0]) for one in found))
        if not numbers or not all(is_public(one) for one in numbers):
            raise NotThere("This is no public web page, so it can't be read.")
        problem: Exception | None = None
        for number in sorted(numbers, key=lambda one: ":" in one)[:3]:
            try:
                return await self._inner.connect_tcp(number, port, timeout, local_address, socket_options)
            except (httpcore2.ConnectError, httpcore2.ConnectTimeout) as error:
                problem = error
        raise problem or httpcore2.ConnectError("no address")

    async def connect_unix_socket(self, path: str, timeout: float | None = None,  # noqa: ASYNC109
                                  socket_options: Iterable[Any] | None = None,
                                  ) -> httpcore2.AsyncNetworkStream:  # fmt: skip
        raise httpcore2.ConnectError("not here")

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


def is_public(number: str) -> bool:
    address = ipaddress.ip_address(number.split("%")[0])
    if isinstance(address, ipaddress.IPv6Address):
        inside = address.ipv4_mapped or address.sixtofour or (address.teredo[1] if address.teredo else None)
        if address in ipaddress.ip_network("64:ff9b::/96"):  # an old address in a new coat
            inside = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if inside:
            return is_public(str(inside))
    return address.is_global and not address.is_multicast


def client() -> httpx2.AsyncClient:
    transport = httpx2.AsyncHTTPTransport(trust_env=False)
    transport._pool = httpcore2.AsyncConnectionPool(  # the only way in for another way to connect
        ssl_context=httpx2.create_ssl_context(), max_connections=4, network_backend=_OnlyPublic()
    )
    return httpx2.AsyncClient(transport=transport, headers=WHO, timeout=PATIENCE, follow_redirects=False)


async def fetch(http: httpx2.AsyncClient, address: str, stand_in: str = "") -> tuple[str, str, bytes]:
    """(last address, type, content). Every step of the way is checked anew."""
    for _ in range(MOST_HOPS):
        address = public(address)
        async with http.stream("GET", f"{stand_in}/{address.split('://', 1)[1]}" if stand_in else address) as answer:
            if answer.is_redirect and (to := answer.headers.get("location")):
                address = urljoin(address, to)
                continue
            if answer.status_code != 200:
                raise Unreadable(f"status {answer.status_code}")
            parts, size = [], 0
            async for part in answer.aiter_bytes():
                parts.append(part)
                size += len(part)
                if size > LARGEST:
                    raise Unreadable("too large")
            return address, answer.headers.get("content-type", "").lower(), b"".join(parts)
    raise Unreadable("sent on too often")


async def read(address: str, files: "Files", stand_in: str = "") -> str:
    """The title, the address and the text of a page. [stand_in] is asked instead of the real web, by the tests."""
    from ..files import CantRead, as_text

    try:
        async with asyncio.timeout(PATIENCE * 1.5), httpx2.AsyncClient(headers=WHO) if stand_in else client() as http:
            address, kind, content = await fetch(http, address, stand_in)
    except (httpx2.HTTPError, httpcore2.NetworkError, httpcore2.TimeoutException, TimeoutError, ValueError) as error:
        raise Unreadable(type(error).__name__) from error
    title = ""
    if "pdf" in kind or content.startswith(b"%PDF-"):
        with tempfile.TemporaryDirectory(prefix="l-ai-page-") as folder:
            path = Path(folder) / "page.pdf"
            path.write_bytes(content)
            try:
                text = await files.text_of(path)
            except CantRead as error:
                raise Unreadable("a file without text") from error
    elif "html" in kind or re.match(rb"\s*<(?:!doctype|html)", content[:200], re.I):
        title, text = await asyncio.to_thread(as_words, _decoded(content, kind), address)
        if len(text) < ENOUGH:
            raise Unreadable("hardly any text")
    elif kind.startswith(("image/", "audio/", "video/", "font/")) or (found := as_text(content)) is None:
        raise NotThere("This is no page with text, so it can't be read.")
    else:
        text = found
    text, cut = clipped(text)
    head = f"Title: {title}\nAddress: {address}" if title else f"Address: {address}"
    return f"{head}\n\n{text}" + ("\n\n[The page goes on. This is its first part.]" if cut else "")


def clipped(text: str) -> tuple[str, bool]:
    if len(text) <= LONGEST:
        return text, False
    end = text.rfind("\n", LONGEST // 2, LONGEST)
    return text[: end if end > 0 else LONGEST].rstrip(), True


def _decoded(content: bytes, kind: str) -> str:
    named = re.search(r"charset=[\"']?([\w-]+)", kind) or re.search(
        r"charset=[\"']?([\w-]+)", content[:3000].decode("ascii", "ignore"), re.I
    )
    for name in (named[1] if named else "utf-8", "utf-8"):
        try:
            return content.decode(name)
        except (LookupError, UnicodeDecodeError):
            continue
    return content.decode("utf-8", "replace")


# --- from HTML to words

SILENT = frozenset(
    [
        "script",
        "style",
        "noscript",
        "template",
        "svg",
        "math",
        "iframe",
        "object",
        "canvas",
        "video",
        "audio",
        "select",
        "button",
        "form",
        "dialog",
        "nav",
        "footer",
        "aside",
        "menu",
        "datalist",
        "head",
    ]
)
ALONE = frozenset(
    ["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]
)  # these are never closed
BLOCKS = frozenset(
    [
        "p",
        "div",
        "section",
        "article",
        "main",
        "header",
        "ul",
        "ol",
        "dl",
        "dt",
        "dd",
        "table",
        "tr",
        "blockquote",
        "pre",
        "figure",
        "figcaption",
        "address",
        "hr",
        "details",
        "summary",
    ]
)
NOT_TEXT = re.compile(
    r"(?:^|[\s_-])(?:cookie|consent|newsletter|subscribe|breadcrumbs?|sidebar|share|social|related|advert\w*|ads?|"
    r"promo|popup|modal|skip-link|sr-only|visually-hidden|comments?|footer|navbar|menu)(?:$|[\s_-])",
    re.I,
)
KEPT = frozenset(["html", "body", "main", "article"])  # whatever their class says


class _Words(HTMLParser):
    def __init__(self, address: str) -> None:
        super().__init__(convert_charrefs=True)
        self.address = address
        self.title = ""
        self.out: list[str] = []
        self.open: list[tuple[str, bool]] = []  # the tags around, and whether they are silent
        self.quiet = 0
        self.main: list[tuple[int, int]] = []  # where <main> or <article> begin and end
        self._begun: list[tuple[int, int]] = []
        self._in_title = self._in_pre = False
        self._link = ("", 0)

    def handle_starttag(self, tag: str, given: list[tuple[str, str | None]]) -> None:
        if tag == "title" and not self.title and not any(one == "svg" for one, _ in self.open):
            self._in_title = True
        if tag in ALONE:
            if tag == "br" and not self.quiet:
                self.out.append("\n")
            return
        about = {name: value or "" for name, value in given}
        silent = tag in SILENT or (
            tag not in KEPT
            and (
                "hidden" in about
                or about.get("aria-hidden") == "true"
                or about.get("role") in ("navigation", "banner", "contentinfo", "complementary", "search", "dialog")
                or bool(NOT_TEXT.search(f"{about.get('class', '')} {about.get('id', '')}"))
            )
        )
        self.open.append((tag, silent))
        self.quiet += silent
        if self.quiet:
            return
        if tag in ("main", "article"):
            self._begun.append((len(self.open), len(self.out)))
        if re.fullmatch("h[1-6]", tag):
            self.out.append(f"\n\n{'#' * int(tag[1])} ")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in ("td", "th"):
            self.out.append(" | ")
        elif tag in BLOCKS:
            self.out.append("\n" if tag in ("tr", "div", "dt", "dd") else "\n\n")
        elif tag == "a":
            self._link = (about.get("href", ""), len(self.out))
        self._in_pre = self._in_pre or tag == "pre"

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        if not any(one == tag for one, _ in self.open):
            return  # closed twice, or never opened
        while self.open:
            one, silent = self.open.pop()
            self.quiet -= silent
            if self._begun and self._begun[-1][0] > len(self.open):
                self.main.append((self._begun.pop()[1], len(self.out)))
            if one == tag:
                break
        if tag == "pre":
            self._in_pre = False
        if self.quiet:
            return
        if tag == "a":
            self._end_link()
        elif tag in BLOCKS or re.fullmatch("h[1-6]", tag):
            self.out.append("\n" if tag in ("tr", "div", "dt", "dd") else "\n\n")

    def _end_link(self) -> None:
        """Only a link with some words around it is worth its address."""
        href, at = self._link
        self._link = ("", 0)
        words = " ".join("".join(self.out[at:]).split())
        if href.startswith(("http", "/")) and 12 <= len(words) <= 120 and "\n" not in "".join(self.out[at:]).strip():
            self.out[at:] = [f"[{words}]({urljoin(self.address, href)})"]

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self.quiet:
            self.out.append(data if self._in_pre else re.sub(r"\s+", " ", data))


def as_words(page: str, address: str = "") -> tuple[str, str]:
    """(title, text) of a page, without its menus."""
    reader = _Words(address)
    reader.feed(page)
    reader.close()
    whole = _tidy("".join(reader.out))
    mains = [_tidy("".join(reader.out[first:last])) for first, last in reader.main]
    best = max(mains, key=len, default="")
    title = " ".join(reader.title.split())
    return title, best if len(best) > max(ENOUGH, len(whole) // 3) else whole


def _tidy(text: str) -> str:
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n-\s*\n+(?=[^\s\-#|])", "\n- ", text)  # the words of an entry stand in a block of their own
    text = re.sub(r"\n(?:-|\||#{1,6})[ ]*(?=\n)", "\n", text)  # an entry without words
    text = re.sub(r"(?m)^(.+)$(?:\n+\1$)+", r"\1", text)  # said twice, for small and for large screens
    return re.sub(r"\n{3,}", "\n\n", text).strip()
