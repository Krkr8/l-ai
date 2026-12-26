"""Keeps addresses that somebody else names out of the person's own network.

A name says nothing about where it leads. So it is looked up here, and the connection goes to exactly the number that
was checked. Behind a proxy that isn't possible, because there the proxy looks the names up.
"""

import asyncio
import contextlib
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

import httpcore2
import httpx2


class LeadsInside(httpcore2.ConnectError):
    """The name belongs to a device in the person's own network, or to this computer."""

    def __init__(self) -> None:
        super().__init__("An address inside this network was refused.")


def is_public(number: str) -> bool:
    address = ipaddress.ip_address(number.split("%")[0])
    if isinstance(address, ipaddress.IPv6Address):
        inside = address.ipv4_mapped or address.sixtofour or (address.teredo[1] if address.teredo else None)
        if address in ipaddress.ip_network("64:ff9b::/96"):  # an old address in a new coat
            inside = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if inside:
            return is_public(str(inside))
    return address.is_global and not address.is_multicast


class _OnlyPublic(httpcore2.AsyncNetworkBackend):
    """Looks a name up once, refuses private numbers unless [allowed] says yes, and connects to what it has checked."""

    def __init__(self, allowed: Callable[[], Awaitable[bool]] | None) -> None:
        self._inner = httpcore2.AnyIOBackend()
        self._allowed = allowed

    async def connect_tcp(self, host: str, port: int, timeout: float | None = None,  # noqa: ASYNC109
                          local_address: str | None = None,
                          socket_options: Iterable[Any] | None = None) -> httpcore2.AsyncNetworkStream:  # fmt: skip
        try:
            found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError as error:
            raise httpcore2.ConnectError(str(error)) from error
        numbers = list(dict.fromkeys(str(one[4][0]) for one in found))
        if not all(is_public(one) for one in numbers) and not (self._allowed and await self._allowed()):
            raise LeadsInside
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


def keep_outside(http: httpx2.AsyncClient, allowed: Callable[[], Awaitable[bool]] | None = None) -> httpx2.AsyncClient:
    """From now on [http] only connects to public numbers, or to all when [allowed] says so."""
    # The library has no official way in for another way to connect. With a transport of our own, it would forget the
    # proxies that the person has set up.
    transport: Any = http._transport
    transport._pool._network_backend = _OnlyPublic(allowed)
    return http


def was_led_inside(error: BaseException | None) -> bool:
    """Whether an address was refused somewhere on the way to this error."""
    seen = set[int]()
    while error and id(error) not in seen:
        if isinstance(error, LeadsInside):
            return True
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return False


async def is_at_home(address: str) -> bool:
    """Whether a device in the person's own network answers there, and proves that the name is its own.

    What the name leads to isn't enough. Whoever owns it could have it lead into this network for a moment.
    """
    url = httpx2.URL(address)
    try:
        async with asyncio.timeout(10):
            _, writer = await asyncio.open_connection(url.host, url.port or 443, ssl=httpx2.create_ssl_context())
    except (OSError, TimeoutError):
        return False
    number = str(writer.get_extra_info("peername")[0])
    writer.close()
    with contextlib.suppress(OSError, TimeoutError):
        async with asyncio.timeout(2):
            await writer.wait_closed()
    return not is_public(number)
