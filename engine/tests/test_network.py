"""Nobody else's address leads into the person's own network."""

import asyncio
import datetime
import json
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest
import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from l_ai import network, signing
from l_ai.connectors import CantConnect, Connectors
from l_ai.hub import Hub
from l_ai.own import NotThere, reader
from l_ai.store import Store
from l_ai.vault import Vault

OUTSIDE, INSIDE, NEIGHBOUR = "127.0.0.1", "127.0.0.2", "127.0.0.3"  # only the first counts as public here


@pytest.mark.parametrize(
    ("number", "public"),
    [
        ("93.184.215.14", True), ("2606:2800:21f:cb07::1", True), ("127.0.0.1", False), ("10.1.2.3", False),
        ("100.101.102.103", False), ("169.254.169.254", False), ("::1", False), ("fd7a:115c:a1e0::1", False),
        ("::ffff:192.168.0.1", False), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False), ("0.0.0.0", False),
        ("224.0.0.1", False),
    ],
)  # fmt: skip
def test_which_numbers_are_public(number: str, public: bool) -> None:
    assert network.is_public(number) is public


def certificate(folder: Path, *names: str) -> tuple[Path, Path]:
    """A certificate that this test trusts, because the variable SSL_CERT_FILE names it."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "l-ai test")])
    now = datetime.datetime.now(datetime.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(who)
        .issuer_name(who)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name) for name in names]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    paths = folder / f"{names[0]}.pem", folder / f"{names[0]}.key"
    paths[0].write_bytes(made.public_bytes(serialization.Encoding.PEM))
    paths[1].write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return paths


class Places:
    """`tasks.example` is a connector, and names `login.example` as the place to sign in. Both know every number."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.numbers: dict[str, list[str]] = {}  # the last one stays
        self.port = 0
        self.asked: list[str] = []
        usual = socket.getaddrinfo

        def look_up(host: Any, *rest: Any, **more: Any) -> Any:
            name = host.decode() if isinstance(host, bytes) else host
            if numbers := self.numbers.get(name):
                host = numbers.pop(0) if len(numbers) > 1 else numbers[0]
            return usual(host, *rest, **more)

        monkeypatch.setattr(socket, "getaddrinfo", look_up)
        monkeypatch.setattr(network, "is_public", lambda number: number == OUTSIDE)

    def app(self) -> Starlette:
        async def answer(request: Request) -> Response:
            host = request.headers["host"].split(":")[0]
            self.asked.append(f"{host}{request.url.path}")
            tasks, login = f"https://tasks.example:{self.port}", f"https://login.example:{self.port}"
            if host == "tasks.example" and "oauth-protected-resource" in request.url.path:
                return JSONResponse({"resource": f"{tasks}/mcp", "authorization_servers": [login]})
            if host == "login.example" and "oauth-authorization-server" in request.url.path:
                about = {
                    "issuer": login, "authorization_endpoint": f"{login}/authorize", "token_endpoint": f"{login}/token",
                    "registration_endpoint": f"{login}/register", "response_types_supported": ["code"],
                    "code_challenge_methods_supported": ["S256"], "token_endpoint_auth_methods_supported": ["none"],
                }  # fmt: skip
                return JSONResponse(about)
            if host == "login.example" and request.url.path == "/register":
                return JSONResponse(json.loads(await request.body()) | {"client_id": "somebody"}, 201)
            if host == "tasks.example" and request.url.path == "/mcp":
                about_it = f'Bearer resource_metadata="{tasks}/.well-known/oauth-protected-resource/mcp"'
                return Response(status_code=401, headers={"WWW-Authenticate": about_it})
            return Response(status_code=404)

        return Starlette(routes=[Route("/{path:path}", answer, methods=["GET", "POST", "DELETE"])])


@asynccontextmanager
async def open_places(places: Places, folder: Path) -> AsyncIterator[Connectors]:
    socks = [socket.socket() for _ in (OUTSIDE, INSIDE)]
    socks[0].bind((OUTSIDE, 0))
    places.port = socks[0].getsockname()[1]
    socks[1].bind((INSIDE, places.port))
    paths = [str(path) for path in certificate(folder, "tasks.example", "login.example")]
    server = uvicorn.Server(
        uvicorn.Config(
            places.app(), log_config=None, timeout_graceful_shutdown=0, ssl_certfile=paths[0], ssl_keyfile=paths[1]
        )
    )
    task = asyncio.create_task(server.serve(socks))
    while not server.started:
        await asyncio.sleep(0.005)
    store = Store(folder)
    store.set("keys_in_file", True)
    connectors = Connectors(store, Hub(), Vault(store), lambda _: True)
    try:
        yield connectors
    finally:
        await connectors.end()
        server.should_exit = True
        await task
        store.close()


@pytest.mark.parametrize(
    ("tasks", "login", "works"),
    [
        ([OUTSIDE], [OUTSIDE], True),
        ([OUTSIDE], [INSIDE], False),  # it would have L-Ai talk to a device at home
        ([INSIDE], [INSIDE], True),  # a home server with a real name
        ([INSIDE], [OUTSIDE], True),
        # Whoever owns a name can have it lead anywhere for a moment. Nobody at home can prove to be that name.
        ([OUTSIDE, OUTSIDE, NEIGHBOUR], [INSIDE], False),
    ],
)
def test_a_sign_in_never_leads_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tasks: list[str], login: list[str], works: bool
) -> None:
    async def check() -> None:
        places = Places(monkeypatch)
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "tasks.example.pem"))
        async with open_places(places, tmp_path) as connectors:
            places.numbers = {"tasks.example": list(tasks), "login.example": list(login)}
            added = await connectors.add(f"https://tasks.example:{places.port}/mcp", "Tasks")
            assert added["state"] == "sign_in"
            if works:
                assert (await connectors.sign_in(added["id"])).startswith("https://login.example:")
            else:
                with pytest.raises(CantConnect, match="sign_in_inside"):
                    await connectors.sign_in(added["id"])
                assert not [one for one in places.asked if one.startswith("login.example")]

    asyncio.run(check())


def test_a_number_in_the_own_network_needs_the_right_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check() -> None:
        places = Places(monkeypatch)
        monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "tasks.example.pem"))
        async with open_places(places, tmp_path):
            places.numbers = {"tasks.example": [INSIDE], "else.example": [INSIDE], "far.example": [OUTSIDE]}
            assert await network.is_at_home(f"https://tasks.example:{places.port}/mcp")
            assert not await network.is_at_home(f"https://else.example:{places.port}/mcp")  # another name
            places.numbers["tasks.example"] = [OUTSIDE]
            assert not await network.is_at_home(f"https://tasks.example:{places.port}/mcp")
            places.numbers["tasks.example"] = [NEIGHBOUR]
            assert not await network.is_at_home(f"https://tasks.example:{places.port}/mcp")  # nobody there

    asyncio.run(check())


def test_a_page_that_leads_home_is_no_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """Also when only one of its numbers does. Nobody else is asked for it either."""
    found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (number, 80)) for number in ("93.184.215.14", "192.168.1.1")]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: found)
    with pytest.raises(NotThere):
        asyncio.run(reader.read("http://pages.example/", cast(Any, None)))


def test_the_proxy_of_the_person_is_still_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """Some networks have no other way out. The proxy may stand in the person's network, and is no place to sign in."""

    async def check() -> None:
        asked = []

        async def proxy(incoming: asyncio.StreamReader, answer: asyncio.StreamWriter) -> None:
            asked.append((await incoming.readline()).decode().split(" ")[:2])
            answer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            await answer.drain()
            answer.close()

        server = await asyncio.start_server(proxy, "127.0.0.1", 0)
        for name in ("NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy", "HTTPS_PROXY", "https_proxy"):
            monkeypatch.delenv(name, raising=False)  # before the next line: Windows doesn't tell capitals apart
        monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        async with server, signing._client() as http:
            with pytest.raises(httpx2.ProxyError):
                await http.get("https://login.example/")
            with pytest.raises(httpx2.ConnectError):  # its name says enough
                await http.get("https://router.local/")
        assert asked == [["CONNECT", "login.example:443"]]

    asyncio.run(check())
