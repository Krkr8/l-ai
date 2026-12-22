import asyncio
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from l_ai.guard import Keys
from l_ai.hub import Hub
from l_ai.server import build
from l_ai.settings import Settings
from l_ai.store import Store

HERE = "http://127.0.0.1:8750"


async def nothing() -> None:
    pass


class Visitor:
    """Sends requests straight into the app, the way a browser or a hostile program would."""

    def __init__(self, page: Path) -> None:
        self.keys = Keys("the-secret")
        settings = Settings(Store(page.parent), Hub())
        self.app = build(self.keys, 8750, page, settings, [], nothing)

    def ask(self, path: str, method: str = "GET", **headers: str) -> httpx2.Response:
        async def go() -> httpx2.Response:
            transport = httpx2.ASGITransport(app=self.app)
            async with httpx2.AsyncClient(transport=transport, base_url=HERE) as client:
                return await client.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})

        return asyncio.run(go())


@pytest.fixture
def visitor(tmp_path: Path) -> Iterator[Visitor]:
    (tmp_path / "index.html").write_text("<p>hello</p>")
    yield Visitor(tmp_path)


COOKIE = "l-ai-8750=the-secret"


def test_the_own_page_gets_in(visitor: Visitor) -> None:
    assert visitor.ask("/", cookie=COOKIE).text == "<p>hello</p>"
    assert visitor.ask("/api/about", cookie=COOKIE, sec_fetch_site="same-origin").status_code == 200


@pytest.mark.parametrize("path", ["/", "/api/about", "/index.html"])
def test_nobody_gets_in_without_the_cookie(visitor: Visitor, path: str) -> None:
    assert visitor.ask(path).status_code == 403
    assert visitor.ask(path, cookie="l-ai-8750=wrong").status_code == 403
    assert visitor.ask(path, cookie='l-ai-8750="bro ken; x').status_code == 403


@pytest.mark.parametrize("host", ["evil.example", "127.0.0.1", "127.0.0.1:1", "localhost:8750"])
def test_a_wrong_host_is_refused(visitor: Visitor, host: str) -> None:
    assert visitor.ask("/", cookie=COOKIE, host=host).status_code == 403


def test_another_page_is_refused(visitor: Visitor) -> None:
    assert visitor.ask("/api/about", cookie=COOKIE, origin="https://evil.example").status_code == 403
    assert visitor.ask("/api/about", cookie=COOKIE, origin="null").status_code == 403
    assert visitor.ask("/api/about", cookie=COOKIE, sec_fetch_site="cross-site").status_code == 403


def test_a_change_must_say_where_it_comes_from(visitor: Visitor) -> None:
    assert visitor.ask("/api/about", "POST", cookie=COOKIE).status_code == 403
    assert visitor.ask("/api/about", "POST", cookie=COOKIE, origin=HERE).status_code == 405


def test_a_ticket_works_once(visitor: Visitor) -> None:
    ticket = visitor.keys.ticket()
    first = visitor.ask(f"/login?ticket={ticket}")
    assert first.status_code == 303
    cookie = first.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert visitor.ask(f"/login?ticket={ticket}").status_code == 403
    assert visitor.ask("/login").status_code == 403


def test_the_way_in_from_a_page_that_isnt_ours(visitor: Visitor) -> None:
    """Browsers hold a strict cookie back on a redirect that began elsewhere, so our own page does the last step."""
    ticket = visitor.keys.ticket()
    first = visitor.ask(f"/login?ticket={ticket}&outside=1")
    assert first.status_code == 200 and "samesite=strict" in first.headers["set-cookie"].lower()
    assert '<script src="/enter.js">' in first.text and ticket not in first.text
    assert visitor.ask(f"/login?ticket={ticket}&outside=1").status_code == 403


def test_an_old_ticket_is_refused(visitor: Visitor, monkeypatch: pytest.MonkeyPatch) -> None:
    ticket = visitor.keys.ticket()
    now = __import__("time").monotonic()
    monkeypatch.setattr("l_ai.guard.time.monotonic", lambda: now + 61)
    assert visitor.ask(f"/login?ticket={ticket}").status_code == 403


def test_every_answer_is_locked_down(visitor: Visitor) -> None:
    for answer in (visitor.ask("/", cookie=COOKIE), visitor.ask("/")):
        assert "default-src 'none'" in answer.headers["content-security-policy"]
        assert answer.headers["x-content-type-options"] == "nosniff"
        assert not any(name.startswith("access-control-") for name in answer.headers)
