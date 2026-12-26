"""Talks to one connector.

Only this module and `signing.py` know the MCP library. Loading it takes a moment, so nobody imports them before a
connector is used.
"""

import asyncio
import base64
import contextlib
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import httpx2
from mcp import Client
from mcp.client.oauth import AuthorizationRequiredError, Challenge, OAuthError, OAuthUnavailableError
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError, RequestTimeoutError
from mcp.types import (
    BlobResourceContents,
    DiscoverResult,
    EmbeddedResource,
    ImageContent,
    Implementation,
    ResourceLink,
    TextContent,
    TextResourceContents,
)

from . import __version__, pictures
from .models.base import is_this_computer, whole
from .words import visible

log = logging.getLogger(__name__)
# These write down whole answers and addresses when something goes wrong, and those are private.
for library in ("mcp", "client", "httpx2", "httpcore2", "jsonschema"):
    logging.getLogger(library).setLevel(logging.CRITICAL + 1)

MOST_TOOLS = 500
MOST_BYTES = 8_000_000  # in one answer
MOST_ABOUT_ONE = 300_000  # for the description of one tool
MODERN = "2026-07-28"
INVALID_PARAMS, METHOD_NOT_FOUND = -32602, -32601
US = Implementation(name="L-Ai", version=__version__)

Code = Literal[
    "unreachable",
    "not_there",  # something answers, but it isn't a connector
    "slow",
    "broken",
    "sign_in",  # needs a sign-in
    "sign_in_ended",  # had one, and it is over
    "more_access",  # the sign-in doesn't allow this
    "sign_in_away",  # the place where one signs in doesn't answer
    "said_error",  # it answered with an error, which doesn't say whether something was changed
]


class LinkProblem(Exception):
    def __init__(self, code: Code, detail: str = "", challenge: Challenge | None = None) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code: Code = code
        self.detail = detail[:500]
        self.challenge = challenge


@dataclass(frozen=True)
class FoundTool:
    name: str
    title: str
    description: str
    inputs: dict[str, Any]
    claims: dict[str, Any]


@dataclass(frozen=True)
class Found:
    server: dict[str, Any]
    tools: list[FoundTool]


@dataclass(frozen=True)
class Outcome:
    """How a call ended. `unsure` means that it may have happened all the same."""

    state: Literal["done", "refused", "unsure", "not_sent"]
    text: str = ""
    problem: LinkProblem | None = None
    pictures: tuple[bytes, ...] = ()  # PNG or JPEG, already made safe


@dataclass
class _Wire:
    """Follows the one request that matters, to know afterwards whether the server can have acted on it."""

    attempts: list[int | None] = field(default_factory=list)  # HTTP status of each, None without an answer
    under_way: bool = False  # whether the first letter of the newest attempt left this computer

    async def asked(self, request: httpx2.Request) -> None:
        if not _is_call(request):
            return
        self.attempts.append(None)
        self.under_way = False

        async def watch(event: str, _: Any) -> None:
            if "send_request_headers" in event:
                self.under_way = True

        request.extensions = {**request.extensions, "trace": watch}

    async def answered(self, response: httpx2.Response) -> None:
        if "content-encoding" in response.headers and response.headers["content-encoding"] != "identity":
            raise httpx2.DecodingError("not asked for")  # a small answer could unpack into a huge one
        if _is_call(response.request) and self.attempts:
            self.attempts[-1] = response.status_code
        response.stream = _Limited(response.stream)

    def nothing_happened(self) -> Literal["not_sent", "refused"] | None:
        """None when it can't be told."""
        if not self.attempts:
            return "not_sent"
        turned_down = [status is not None and 400 <= status < 500 and status != 408 for status in self.attempts]
        if all(turned_down):
            return "refused"
        if all(turned_down[:-1]) and not self.under_way:
            return "not_sent"
        return None


class _Limited(httpx2.AsyncByteStream):
    def __init__(self, stream: Any) -> None:
        self.stream = stream

    async def __aiter__(self) -> AsyncIterator[bytes]:
        size = 0
        async for part in self.stream:
            size += len(part)
            if size > MOST_BYTES:
                raise httpx2.ReadError("The answer is too large.")
            yield part

    async def aclose(self) -> None:
        await self.stream.aclose()


def _is_call(request: httpx2.Request) -> bool:
    return request.method == "POST" and request.headers.get("mcp-method", "tools/call") == "tools/call" and (
        b'"tools/call"' in request.content
    )  # fmt: skip


def _all(error: BaseException | None) -> list[BaseException]:
    """The error, what it contains and what caused it."""
    found: list[BaseException] = []
    waiting = [error]
    while waiting:
        one = waiting.pop(0)
        if one is None or one in found:
            continue
        found.append(one)
        if isinstance(one, BaseExceptionGroup):
            waiting += one.exceptions
        waiting += [one.__cause__, one.__context__]
    return found


@contextlib.asynccontextmanager
async def _open(
    address: str, auth: httpx2.Auth, server: dict[str, Any], wire: _Wire, patience: float
) -> AsyncIterator[Client]:
    """[server] is what was found out about it before. Empty: find it out now."""
    local = is_this_computer(address)
    http = httpx2.AsyncClient(
        auth=auth,
        headers={"Accept-Encoding": "identity"},
        timeout=httpx2.Timeout(30, connect=15, read=patience + 5),
        trust_env=not local,  # a proxy has no business between us and this computer
        follow_redirects=False,
        event_hooks={"request": [wire.asked], "response": [wire.answered]},
    )
    known = server.get("protocol", "")
    if server.get("old"):
        transport: Any = sse_client(address, timeout=15, sse_read_timeout=patience + 5, httpx_client_factory=_old(http))
        mode = "legacy"
    else:
        transport = streamable_http_client(address, http_client=http, keep_open_on_network_error=True)
        mode = MODERN if known == MODERN else "legacy" if known else "auto"
    discover = DiscoverResult.model_validate(server["discover"]) if mode == MODERN else None
    async with http, Client(
        transport, mode=mode, prior_discover=discover, read_timeout_seconds=patience, client_info=US,
        validate_tool_results=False, cache=None,
        input_required_max_rounds=0,  # it would send the same call again and again
    ) as client:  # fmt: skip
        yield client


def _old(http: httpx2.AsyncClient) -> Any:
    @contextlib.asynccontextmanager
    async def factory(**_: Any) -> AsyncIterator[httpx2.AsyncClient]:
        yield http

    return factory


async def look(address: str, auth: httpx2.Auth, patience: float = 20) -> Found:
    """Asks a server who it is and what it can do."""
    try:
        return await _look(address, auth, {}, patience)
    except LinkProblem as problem:
        if problem.code != "not_there":
            raise
        with contextlib.suppress(LinkProblem):
            return await _look(address, auth, {"old": True}, patience)  # the way servers spoke until 2025
        raise


async def _look(address: str, auth: httpx2.Auth, server: dict[str, Any], patience: float) -> Found:
    wire = _Wire()
    try:
        async with asyncio.timeout(patience * 2), _open(address, auth, server, wire, patience) as client:
            found: dict[str, FoundTool] = {}
            cursor: str | None = None
            for _ in range(50):
                page = await client.list_tools(cursor=cursor)
                for tool in page.tools:
                    if (
                        tool.name
                        and len(tool.name) <= 128
                        and len(found) < MOST_TOOLS
                        and _is_clean(one := _tool(tool))
                    ):
                        found.setdefault(tool.name, one)
                cursor = page.next_cursor
                if not cursor or len(found) >= MOST_TOOLS:
                    break
            info = client.server_info
            discover = client.session.discover_result
            about = {
                **server,
                "name": info.name if info else "",
                "title": visible(info.title or "") if info else "",
                "protocol": client.protocol_version,
            }
            if discover is not None and client.protocol_version == MODERN:
                about["discover"] = discover.model_dump(mode="json", by_alias=True, exclude_none=True)
            if not _is_clean(about):
                raise LinkProblem("broken", "what it says about itself")
            return Found(about, list(found.values()))
    except asyncio.CancelledError:
        raise
    except BaseException as error:
        raise _problem(error) from error


def _is_clean(about: Any) -> bool:
    """Whether it can be kept and shown: some numbers and half letters can't."""
    try:
        said = json.dumps(asdict(about) if isinstance(about, FoundTool) else about, ensure_ascii=False, allow_nan=False)
        return len(said.encode()) <= MOST_ABOUT_ONE
    except (ValueError, RecursionError):
        return False


def _tool(tool: Any) -> FoundTool:
    claims = tool.annotations.model_dump(mode="json", by_alias=True, exclude_none=True) if tool.annotations else {}
    title = visible(str(tool.title or claims.get("title") or ""))
    return FoundTool(tool.name, title, tool.description or "", dict(tool.input_schema or {}), claims)


async def call(
    address: str, auth: httpx2.Auth, server: dict[str, Any], tool: str, values: dict[str, Any], patience: float
) -> Outcome:
    """Uses a tool, once. Whatever goes wrong, it is not tried again here."""
    wire = _Wire()
    answer: Outcome | None = None
    try:
        async with asyncio.timeout(patience + 30), _open(address, auth, server, wire, patience) as client:
            result = await client.call_tool(tool, values, read_timeout_seconds=patience)
            shown = await _pictures(result)
            made = tuple(one for one in shown if one)
            answer = Outcome("refused" if result.is_error else "done", whole(_words(result, shown)), pictures=made)
            return answer
    except asyncio.CancelledError:
        raise
    except BaseException as error:
        if answer:  # only the goodbye went wrong
            return answer
        problem = _problem(error)
        told = next((one for one in _all(error) if isinstance(one, MCPError)), None)
        state = wire.nothing_happened()
        if state is None and told and told.code in (INVALID_PARAMS, METHOD_NOT_FOUND) and wire.attempts[-1] == 200:
            state = "refused"  # it said so itself
        if state == "not_sent" and problem.code == "slow":
            problem = LinkProblem("unreachable", "ConnectTimeout")
        return Outcome(state or "unsure", whole(told.message[:2000]) if told and state == "refused" else "", problem)


def _picture(part: Any) -> str | None:
    """The letters that a picture is sent as."""
    if isinstance(part, ImageContent):
        return part.data
    inside = part.resource if isinstance(part, EmbeddedResource) else None
    if isinstance(inside, BlobResourceContents) and (inside.mime_type or "").startswith("image/"):
        return inside.blob
    return None


async def _pictures(result: Any) -> list[bytes | None]:
    """All pictures in it, in their order. Nothing where one can't be shown."""

    async def one(letters: str) -> bytes | None:
        try:
            return await pictures.safe(base64.b64decode(letters))
        except ValueError:
            return None

    found = [letters for part in result.content if (letters := _picture(part)) is not None]
    made = await asyncio.gather(*map(one, found[: pictures.MOST]))
    return [*made, *[None] * (len(found) - len(made))]


def _words(result: Any, shown: list[bytes | None]) -> str:
    """What a result says. Sounds are only mentioned, and a picture has its number."""
    found = []
    waiting, number = iter(shown), 0
    for one in result.content:
        if _picture(one) is not None:
            if next(waiting):
                number += 1
                found.append(f"[Picture {number}]")
            else:
                found.append("[A picture that can't be shown]")
            continue
        if isinstance(one, TextContent):
            found.append(one.text)
        elif isinstance(one, EmbeddedResource) and isinstance(one.resource, TextResourceContents):
            found.append(one.resource.text)
        elif isinstance(one, ResourceLink):
            found.append(f"{one.title or one.name}: {one.uri}")
        else:
            found.append(f"[{getattr(one, 'type', 'something')} that can't be read here]")
    text = "\n\n".join(part for part in found if part.strip())
    if not text and result.structured_content is not None:
        text = json.dumps(result.structured_content, ensure_ascii=False)
    return text


def _problem(error: BaseException) -> LinkProblem:
    errors = _all(error)
    for one in errors:
        if isinstance(one, LinkProblem):
            return one
        if isinstance(one, AuthorizationRequiredError):
            code: Code = (
                "more_access" if one.reason == "insufficient_scope"
                else "sign_in" if one.reason == "no_tokens"
                else "sign_in_ended"
            )  # fmt: skip
            return LinkProblem(code, one.reason, one.challenge)
    for one in errors:
        if isinstance(one, OAuthUnavailableError):
            return LinkProblem("sign_in_away", str(one))
        if isinstance(one, OAuthError):
            return LinkProblem("broken", str(one))
    if any(isinstance(one, TimeoutError | RequestTimeoutError | httpx2.ReadTimeout) for one in errors):
        return LinkProblem("slow")
    if any(isinstance(one, httpx2.NetworkError | httpx2.TimeoutException | httpx2.ProxyError) for one in errors):
        return LinkProblem(
            "unreachable", next(type(one).__name__ for one in errors if isinstance(one, httpx2.HTTPError))
        )
    for one in errors:
        if isinstance(one, MCPError):
            known = any(words in one.message for words in ("Not Found", "Unexpected content type", "error response",
                                                           "Failed to parse", "redirect", "202 Accepted"))  # fmt: skip
            return LinkProblem("not_there" if known else "broken", one.message)
    # Without what it said: that can be private.
    log.warning("a connector failed in an unknown way: %s", ", ".join(type(one).__name__ for one in errors[:6]))
    return LinkProblem("broken", type(errors[0]).__name__)
