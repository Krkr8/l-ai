"""The person's other devices, through a pretend Tailscale."""

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

import fake_tailscale
from conftest import World, serving, world
from l_ai.server import listen

KIM, ROBIN = "kim@example.com", "robin@example.com"
HOST = "kim-pc.tail0000.ts.net"


class Net:
    """The pretend Tailscale, and devices that come through it."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.file = folder / "tailscale.json"
        monkeypatch.setenv("L_AI_TAILSCALE", str(fake_tailscale.command(folder)))
        self.set()

    def set(self, **changes: Any) -> None:
        self.file.write_text(json.dumps({**fake_tailscale.read(self.file), **changes}))

    @property
    def serve(self) -> dict[str, Any]:
        found: dict[str, Any] = fake_tailscale.read(self.file)["serve"]
        return found

    def target(self, port: int = 443) -> str:
        return str(self.serve["Web"][f"{HOST}:{port}"]["Handlers"]["/"]["Proxy"])


@pytest.fixture
def net(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Net:
    (tmp_path / "net").mkdir()
    return Net(tmp_path / "net", monkeypatch)


async def ask(here: World, path: str, method: str = "GET", json: Any = None, **headers: str | None) -> httpx2.Response:
    """As Tailscale passes it on from a device of the person. A header can be taken away with None."""
    all = {"Host": HOST, "Tailscale-User-Login": KIM, "Origin": f"https://{HOST}"}
    all |= {name.replace("_", "-"): value for name, value in headers.items()}  # type: ignore[misc]
    async with httpx2.AsyncClient(timeout=10) as client:
        return await client.request(
            method, path, json=json, headers={name: value for name, value in all.items() if value is not None}
        )


async def until(check: Any) -> None:
    async with asyncio.timeout(15):
        while not check():
            await asyncio.sleep(0.02)


async def on(here: World) -> None:
    remote = here.engine.remote
    remote._first_visit = _nothing  # type: ignore[method-assign]
    (await here.http.post("/api/remote", json={"do": "on"})).raise_for_status()
    await until(lambda: remote.state == "on" and not remote.busy)


async def _nothing() -> None:
    pass


Live = Any


def test_every_step_until_it_is_open(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        remote = here.engine.remote
        remote._first_visit = _nothing  # type: ignore[method-assign]
        assert remote.state == "unknown", "nothing is asked before somebody wants this"
        net.set(state="NeedsLogin", allowed=False)
        await here.http.post("/api/remote", json={"do": "look"})
        assert remote.as_data()["state"] == "signed_out"
        await here.http.post("/api/remote", json={"do": "sign_in"})
        await until(lambda: here.opened)
        assert here.opened == ["https://login.tailscale.com/a/123abc"]
        assert remote.as_data()["page"] == here.opened[0]
        await until(lambda: not remote.busy)
        found = remote.as_data()
        assert (found["state"], found["name"], found["owner"], found["address"]) == ("off", HOST, KIM, "")
        assert found["devices"] == ["iphone", "old-laptop"], "not what belongs to others, and no things"
        assert net.serve == {}, "nothing is open yet"
        await here.http.post("/api/remote", json={"do": "on"})
        await until(lambda: len(here.opened) == 2)
        await until(lambda: remote.state == "on" and not remote.busy)
        assert here.opened[1] == "https://login.tailscale.com/f/serve?node=n123CNTRL"
        assert remote.as_data()["address"] == f"https://{HOST}"
        assert "AllowFunnel" not in net.serve
        # Off again: closed at once, and nothing is left behind.
        target = net.target()
        assert (await ask(here, f"{target}/api/state")).status_code == 200
        await here.http.post("/api/remote", json={"do": "off"})
        assert (await ask(here, f"{target}/api/state")).status_code == 403
        assert net.serve == {"TCP": {}, "Web": {}}
        # The next time there is another secret.
        await on(here)
        assert net.target() != target
        assert (await ask(here, f"{target}/api/state")).status_code == 403

    live(check)


def test_only_the_own_devices_get_in(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        await on(here)
        target = net.target()
        direct = f"http://127.0.0.1:{here.engine.remote.port}"
        state = (await ask(here, f"{target}/api/state")).raise_for_status().json()
        assert state["here"] is False
        assert (await here.http.get("/api/state")).json()["here"] is True
        assert (await ask(here, f"{target}/")).status_code == 200
        assert (await ask(here, f"{target}/api/chats", "POST", {})).status_code == 201
        refused = {
            "another account": await ask(here, f"{target}/api/state", Tailscale_User_Login=ROBIN),
            "nobody, as from a thing with a tag": await ask(here, f"{target}/api/state", Tailscale_User_Login=None),
            "the internet": await ask(here, f"{target}/api/state", Tailscale_Funnel_Request="?1"),
            "a faked header without the secret": await ask(here, f"{direct}/api/state"),
            "a wrong secret": await ask(here, f"{direct}/from/{'x' * 32}/api/state"),
            "a longer secret": await ask(here, f"{target}x/api/state"),
            "a direct request with a faked header": await ask(here, f"{direct}/api/state", Host=direct[7:]),
            "a direct request with the secret": await ask(here, f"{target}/api/state", Host=direct[7:]),
            "another name": await ask(here, f"{target}/api/state", Host="evil.example"),
            "another port": await ask(here, f"{target}/api/state", Host=f"{HOST}:8443"),
            "another page": await ask(here, f"{target}/api/state", Origin="https://evil.example"),
            "a change without an origin": await ask(here, f"{target}/api/chats", "POST", {}, Origin=None),
            "the page of this computer": await ask(here, f"{target}/api/chats", "POST", {}, Origin=direct),
            "a page inside another": await ask(
                here, f"{target}/", Origin=None, Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="iframe"
            ),
            "a way out": await ask(here, f"{target}/../api/state"),
            "a ticket": await ask(here, f"{target}/login?ticket=x"),
            "a sign-in": await ask(here, f"{target}/callback?state=x&code=y"),
        }
        assert {what: answer.status_code for what, answer in refused.items()} == dict.fromkeys(refused, 403)
        link = await ask(here, f"{target}/", Origin=None, Sec_Fetch_Site="cross-site", Sec_Fetch_Dest="document")
        assert link.status_code == 200, "a link on the phone may open the page"
        # Two names in one request are one too many.
        async with httpx2.AsyncClient() as client:
            both = [("Host", HOST), ("Tailscale-User-Login", KIM), ("Tailscale-User-Login", ROBIN)]
            assert (await client.get(f"{target}/api/state", headers=both)).status_code == 403
        # Somebody else signs in to Tailscale on this computer: from then on this door is theirs, and Kim's is closed.
        net.set(user=8)
        await here.engine.remote.look()
        assert (await ask(here, f"{target}/api/state")).status_code == 403
        net.set(state="Stopped")
        await here.engine.remote.look()
        assert (await ask(here, f"{target}/api/state", Tailscale_User_Login=ROBIN)).status_code == 403

    live(check)


def test_some_things_only_work_at_the_computer_itself(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        added = await here.connect("tasks")
        await on(here)
        target = net.target()
        for method, path, values in [
            ("POST", "/desktop", {"do": "quit"}),
            ("POST", "/remote", {"do": "off"}),
            ("POST", "/connectors", {"address": f"{here.connector_home}/notes/mcp", "name": "More"}),
            ("PATCH", f"/connectors/{added['id']}", {"token": "abc"}),
            ("PUT", f"/connectors/{added['id']}/tools", {"tools": {}}),
            ("POST", f"/connectors/{added['id']}/sign-in", {}),
            ("POST", "/sources", {"kind": "openai", "key": "sk-1"}),
            ("PATCH", "/sources/fake-openai", {"key": "sk-1"}),
            ("GET", "/folders", None),
            ("GET", "/model-files", None),
            ("POST", "/model-files", {"path": "/etc/passwd"}),
            ("DELETE", "/model-files/x?file=delete", None),
            ("PATCH", "/settings", {"style": "onyx", "start_with_system": True}),
            ("PATCH", "/settings", {"models_folder": "/"}),
            ("PATCH", "/settings", {"weekly_backups": True}),
            ("PATCH", "/settings", {"zoom": 200}),
            ("POST", "/backup", {}),
            ("POST", "/backup/look", {}),
            ("POST", "/backup/restore", {"token": "x"}),
            ("POST", "/backup/show", {"path": "/etc/passwd"}),
            ("POST", "/import/look", {}),
            ("POST", "/import", {"token": "x"}),
            ("POST", "/import/stop", {}),
        ]:
            answer = await ask(here, f"{target}/api{path}", method, values)
            assert (answer.status_code, answer.json()) == (403, {"problem": "only_there"}), path
        assert here.engine.settings["style"] == "graphite", "half of it was done"
        assert not [one for one in here.shell if one.get("do") == "quit"]
        assert (await ask(here, f"{target}/api/settings", "PATCH", {"style": "onyx"})).status_code == 200

    live(check)


def test_what_others_serve_stays(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        theirs = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3000"}}}
        net.set(serve={"TCP": {"443": {"HTTPS": True}, "22": {"TCPForward": "x"}}, "Web": {f"{HOST}:443": theirs}})
        await on(here)
        assert here.engine.remote.as_data()["address"] == f"https://{HOST}:8443"
        assert (await ask(here, f"{net.target(8443)}/api/state")).status_code == 403, "without its port"
        origin = f"https://{HOST}:8443"
        good = await ask(here, f"{net.target(8443)}/api/state", Host=f"{HOST}:8443", Origin=origin)
        assert good.status_code == 200
        await here.http.post("/api/remote", json={"do": "off"})
        assert net.serve["Web"] == {f"{HOST}:443": theirs}

    live(check)


def test_never_open_to_the_internet(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        await on(here)
        target = net.target()
        net.set(serve={**net.serve, "AllowFunnel": {f"{HOST}:443": True}})
        await here.engine.remote.look()
        assert here.engine.remote.state != "on"
        assert (await ask(here, f"{target}/api/state")).status_code == 403

    live(check)


@pytest.mark.parametrize(
    ("changes", "state"),
    [
        ({"state": "Stopped"}, "stopped"),
        ({"state": "NeedsMachineAuth"}, "not_approved"),
        ({"tags": ["tag:server"]}, "tagged"),
        ({"state": "Starting"}, "stopped"),
    ],
)
def test_what_stands_in_the_way_is_said(live: Live, net: Net, changes: dict[str, Any], state: str) -> None:
    async def check(here: World) -> None:
        net.set(**changes)
        await here.http.post("/api/remote", json={"do": "look"})
        assert (await here.http.get("/api/state")).json()["remote"]["state"] == state
        await here.http.post("/api/remote", json={"do": "on"})
        assert net.serve == {}

    live(check)


def test_linux_may_not_let_the_person(live: Live, net: Net) -> None:
    async def check(here: World) -> None:
        net.set(denied=True)
        await here.http.post("/api/remote", json={"do": "on"})
        await until(lambda: here.engine.remote.problem and not here.engine.remote.busy)
        assert here.engine.remote.as_data()["problem"]["code"] == "not_allowed"
        assert not here.engine.remote.wanted
        net.set(denied=False)
        await on(here)
        assert here.engine.remote.problem is None

    live(check)


def test_without_tailscale(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(here: World) -> None:
        monkeypatch.setenv("L_AI_TAILSCALE", "/nowhere/tailscale")
        await here.http.post("/api/remote", json={"do": "look"})
        assert here.engine.remote.state == "missing"

    live(check)


def test_it_stays_open_after_a_new_start(tmp_path: Path, net: Net) -> None:
    """Also when L-Ai listens on another port than before."""

    async def go() -> None:
        async with world(tmp_path) as here:
            await on(here)
            before = net.target()
            await here.send(await here.chat("echo"), "Hello")
        async with world(tmp_path, here) as again:
            await until(lambda: again.engine.remote.state == "on")
            assert net.target() != before
            assert net.target().partition("/from/")[2] == before.partition("/from/")[2]
            assert len((await ask(again, f"{net.target()}/api/state")).json()["chats"]) == 1

    asyncio.run(go())


# --- a laptop as a window to the computer


class Way:
    """In the place of the network between two computers: adds what Tailscale adds."""

    def __init__(self, net: Net) -> None:
        self.net = net
        self.login = KIM
        self.away = False
        self.heard: list[dict[str, str]] = []

    def app(self) -> Any:
        async def pass_on(request: Request) -> Response:
            self.heard.append(dict(request.headers))
            if self.away:
                return Response("no L-Ai here", 502)
            port = int(request.headers["host"].partition(":")[2] or 443)
            headers = {**request.headers, "tailscale-user-login": self.login}
            client = httpx2.AsyncClient(timeout=30)
            question = f"?{request.url.query}" if request.url.query else ""
            sent = client.build_request(
                request.method, f"{self.net.target(port)}{request.url.path}{question}", headers=headers,
                content=await request.body() or None,
            )  # fmt: skip
            answer = await client.send(sent, stream=True)

            async def parts() -> Any:
                try:
                    async for part in answer.aiter_raw():
                        yield part
                finally:
                    await answer.aclose()
                    await client.aclose()

            return StreamingResponse(parts(), answer.status_code, dict(answer.headers))

        methods = ["GET", "POST", "PATCH", "PUT", "DELETE"]
        return Starlette(routes=[Route("/{path:path}", pass_on, methods=methods)])


@pytest.fixture
def two(tmp_path: Path, net: Net, monkeypatch: pytest.MonkeyPatch) -> Any:
    """The computer with the chats, a laptop, and the way between them."""

    def run(check: Any) -> None:
        async def go() -> None:
            (tmp_path / "pc").mkdir(exist_ok=True)
            (tmp_path / "laptop").mkdir(exist_ok=True)
            way = Way(net)
            sock = listen(0)
            async with (
                world(tmp_path / "pc") as computer,
                world(tmp_path / "laptop") as laptop,
                serving(way.app(), sock.getsockname()[1], sock) as address,
            ):
                (tmp_path / "laptop" / "page" / "away.html").write_text("<p>away</p>")
                monkeypatch.setenv("L_AI_WINDOW_WAY", address)
                monkeypatch.setenv("L_AI_PAGE", str(tmp_path / "laptop" / "page"))
                await on(computer)
                laptop.keys = 1000  # no key is used twice, as in two real pages
                await check(computer, laptop, way)

        asyncio.run(go())

    return run


def test_a_laptop_shows_the_chats_of_the_computer(two: Any) -> None:
    async def check(computer: World, laptop: World, way: Way) -> None:
        page = await computer.chat("echo")
        await computer.send(page, "Hello from the computer")
        await page.finished()
        own = (await laptop.http.get("/api/state")).json()
        assert own["chats"] == []
        assert own["window"]["to"] is None
        (await laptop.http.post("/api/window", json={"to": f"{HOST}/"})).raise_for_status()
        state = (await laptop.http.get("/api/state")).json()
        assert [one["id"] for one in state["chats"]] == [page.chat]
        assert (state["here"], state["window"]["to"]) == (False, f"https://{HOST}")
        # What this computer keeps its secret in never leaves it.
        assert not any("secret" in value for heard in way.heard for value in heard.values())
        # Writing there, from here, and following the answer.
        there = await laptop.follow(page.chat)
        await laptop.send(there, "Hello from the laptop")
        await there.finished()
        assert len((await computer.http.get(f"/api/chats/{page.chat}")).json()["messages"]) == 4
        assert laptop.engine.chats.briefs() == [], "something of it was kept here"

    two(check)


def test_the_desktop_of_the_laptop_stays_its_own(two: Any) -> None:
    async def check(computer: World, laptop: World, way: Way) -> None:
        chat = await computer.chat("echo")
        await laptop.http.post("/api/window", json={"to": HOST})
        page = await laptop.follow(chat.chat)
        patch = laptop.http.patch
        mine = {"shortcut": "Ctrl+Shift+J", "start_with_system": True, "zoom": 125}
        assert (await patch("/api/settings", json=mine)).is_success
        await page.until(lambda: any(one["kind"] == "own_settings" for one in page.events))
        assert laptop.shell[-1]["desktop"]["keys"] == "Ctrl+Shift+J"
        assert laptop.shell[-1]["desktop"]["zoom"] == 125
        assert (computer.engine.settings["shortcut"], computer.engine.settings["zoom"]) == ("Ctrl+Alt+Space", 100)
        assert (await laptop.http.get("/api/state")).json()["settings"]["shortcut"] == "Ctrl+Shift+J"
        # The look is that of the computer, and what comes with it doesn't change what is the laptop's own.
        assert (await patch("/api/settings", json={"style": "onyx"})).is_success
        await page.until(lambda: any(one["kind"] == "settings" for one in page.events))
        told = next(one for one in page.events if one["kind"] == "settings")["settings"]
        assert (told["style"], told["shortcut"]) == ("onyx", "Ctrl+Shift+J")
        # Quitting and the size of the quick box are about this computer.
        await laptop.http.post("/api/desktop", json={"do": "size", "height": 300})
        assert laptop.shell[-1] == {"do": "size", "height": 300}
        assert not [one for one in computer.shell if one.get("do")]
        # "Pause AI" beside the clock is about the model, and that is over there.
        laptop.engine.desktop.hear({"pause": True})
        await until(lambda: computer.engine.server.paused)
        await until(lambda: laptop.shell[-1].get("desktop", {}).get("paused") is True)
        assert not laptop.engine.server.paused
        # What only works at the computer itself doesn't work from here.
        assert (await laptop.http.post("/api/sources", json={"kind": "openai", "key": "x"})).status_code == 403

    two(check)


def test_the_computer_is_away(two: Any) -> None:
    async def check(computer: World, laptop: World, way: Way) -> None:
        await laptop.http.post("/api/window", json={"to": HOST})
        assert "hello" in (await laptop.http.get("/")).text
        way.away = True
        assert (await laptop.http.get("/")).text == "<p>away</p>"
        assert (await laptop.http.get("/api/state")).status_code == 502
        answer = await laptop.http.get("/api/events", timeout=5)  # no events of its own after what was said there
        assert (answer.status_code, answer.text) == (502, "no L-Ai here")
        # The way back to an L-Ai of its own is open all the time.
        assert (await laptop.http.post("/api/window", json={"to": None})).is_success
        assert (await laptop.http.get("/api/state")).json()["window"]["to"] is None
        assert "hello" in (await laptop.http.get("/")).text

    two(check)


def test_only_an_l_ai_that_lets_us_in(two: Any) -> None:
    async def check(computer: World, laptop: World, way: Way) -> None:
        async def problem(to: str) -> str:
            return str((await laptop.http.post("/api/window", json={"to": to})).json()["problem"])

        for wrong in (
            "evil.example",
            "https://evil.example/kim-pc.tail0000.ts.net",
            "ts.net",
            "http://a.b.ts.net",
            "x",
        ):
            assert await problem(wrong) == "window_not_an_address", wrong

    two(check)

    async def refused(computer: World, laptop: World, way: Way) -> None:
        way.login = ROBIN
        answer = await laptop.http.post("/api/window", json={"to": HOST})
        assert answer.json() == {"problem": "window_not_let_in"}
        way.away = True
        assert (await laptop.http.post("/api/window", json={"to": HOST})).json() == {"problem": "window_not_l_ai"}
        assert (await laptop.http.get("/api/state")).json()["window"]["to"] is None

    two(refused)
