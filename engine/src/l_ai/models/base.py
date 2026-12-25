"""What every model gets and gives, whoever made it."""

import ipaddress
import json
import math
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from urllib.parse import urlsplit

import httpx2

Problem = Literal[
    "unreachable",  # nobody answers at this address
    "silent",  # it answered once, then nothing came for a long time
    "wrong_key",
    "no_credit",
    "too_fast",  # too many requests
    "no_model",  # this model doesn't exist there
    "too_long",  # the chat doesn't fit
    "overloaded",
    "broken",  # an answer that makes no sense
    "cut_off",  # the connection ended in the middle
    "refused",  # the provider declined to answer
    "failed",  # anything else it complained about
    "paused",  # the person paused the AI on this computer
    "no_file",  # the model file isn't there any more
    "no_program",  # llama.cpp could not be fetched
    "model_ended",  # llama.cpp ended by itself
    "no_key",  # the key can't be read any more
]


class ModelProblem(Exception):
    """Why a model didn't answer. The page has the words for people; [detail] is what the other side said."""

    def __init__(self, kind: Problem, detail: str = "", **facts: Any) -> None:
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail[:500]
        self.facts = facts

    def as_data(self) -> dict[str, Any]:
        return {"kind": self.kind, "detail": self.detail, **self.facts}


@dataclass(frozen=True)
class Image:
    type: str
    data: str  # base64


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    inputs: dict[str, Any]


def strict_json(text: str) -> Any:
    """Like `json.loads`, but without NaN and endless numbers, which are no JSON and which no page can read."""

    def number(text: str) -> float:
        found = float(text)
        if not math.isfinite(found):
            raise ValueError("a number without an end")
        return found

    def refuse(name: str) -> float:
        raise ValueError(f"{name} is no JSON")

    try:
        found = json.loads(text, parse_float=number, parse_constant=refuse)
        json.dumps(found, ensure_ascii=False).encode()  # complains about half letters, which can't be stored or sent
    except RecursionError as error:
        raise ValueError("lists without an end") from error
    return found


def whole(text: str) -> str:
    """Without halves of letters, which JSON can hold but no file and no page."""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    raw: str  # the values as the model wrote them

    def values(self) -> dict[str, Any] | None:
        """None when the model wrote something that can't be read."""
        try:
            found = strict_json(self.raw or "{}")
        except (ValueError, RecursionError):
            return None
        return found if isinstance(found, dict) else None


@dataclass(frozen=True)
class Turn:
    role: Literal["person", "assistant", "tool"]
    text: str = ""
    images: tuple[Image, ...] = ()
    calls: tuple[ToolCall, ...] = ()
    answers: str = ""  # for a tool: the id of the call this is the result of
    failed: bool = False  # for a tool: it went wrong
    replay: Any = None  # for an assistant: what the same model needs back unchanged, in the same reply


PICTURE = "\ufffc"  # stands in a text where a picture belongs


def in_order(turn: Turn) -> list[str | Image]:
    """The text and the pictures as they follow each other. A small model takes a picture for the file it stands in."""
    pieces = turn.text.split(PICTURE)
    if len(pieces) - 1 != len(turn.images):  # a part was left out, or the sign was in a text already
        return [*turn.images, *filter(None, ["".join(pieces).strip()])]
    found: list[str | Image] = []
    for piece, image in zip(pieces, (*turn.images, None), strict=True):
        found += [piece.strip()] if piece.strip() else []
        found += [image] if image else []
    return found


@dataclass(frozen=True)
class Request:
    system: str
    turns: tuple[Turn, ...]
    tools: tuple[Tool, ...] = ()
    most: int = 8192  # tokens to write
    think: bool = True
    careful: bool = False  # exact values matter more than lively words


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Thought:
    text: str


@dataclass(frozen=True)
class Ended:
    why: Literal["done", "tools", "length"]
    read: int | None = None  # tokens
    written: int | None = None
    replay: Any = None


Piece = Text | Thought | ToolCall | Ended


class Answering(Protocol):
    """What can answer a request."""

    name: str
    limit: int

    def answer(self, request: Request) -> AsyncGenerator[Piece]: ...


class Model(Protocol):
    name: str
    limit: int  # tokens that fit, for reading and writing together
    sees: bool  # whether it can look at pictures
    tools: bool  # whether it can ask for tools

    async def prepare(self, step: Callable[[str], Awaitable[None]]) -> None:
        """Gets ready: starts it, or fetches its key. [step] is told about anything that takes a while."""
        ...

    def held(self, step: Callable[[str], Awaitable[None]]) -> AbstractAsyncContextManager[None]:
        """Gets ready like [prepare], and stays so until the end, also while a tool works between two answers."""
        ...

    def answer(self, request: Request) -> AsyncGenerator[Piece]:
        """Pieces as they arrive, and [Ended] last. Closing it early ends the model's work."""
        ...


def is_this_computer(address: str) -> bool:
    host = urlsplit(address).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def client(address: str, headers: dict[str, str], patience: float = 600) -> httpx2.AsyncClient:
    """[patience] is long, because a slow computer can think for minutes before the first word."""
    return httpx2.AsyncClient(
        base_url=address.rstrip("/") + "/",
        headers=headers,
        timeout=httpx2.Timeout(30, connect=10, read=patience),
        trust_env=not is_this_computer(address),  # a proxy has no business between us and this computer
        follow_redirects=False,  # a redirect could carry the key somewhere else
    )


async def events(lines: AsyncIterator[str]) -> AsyncIterator[dict[str, Any]]:
    """The JSON objects in a stream of server-sent events."""
    data: list[str] = []
    async for line in lines:
        if line.startswith("data:"):
            data.append(line[5:].removeprefix(" "))
        elif not line and data:
            text = "\n".join(data)
            data = []
            if text == "[DONE]":
                return
            yield _read(text)
    if data and data != ["[DONE]"]:
        yield _read("\n".join(data))


def _read(text: str) -> dict[str, Any]:
    try:
        found = json.loads(text)
    except (json.JSONDecodeError, RecursionError) as error:
        raise ModelProblem("broken", text[:200]) from error
    if not isinstance(found, dict):
        raise ModelProblem("broken", text[:200])
    return found


TOO_LONG = ("context_length", "context length", "exceed_context", "context size", "too many tokens",
            "prompt is too long", "maximum context", "context window")  # fmt: skip


def complaint(status: int, body: str, retry_after: str | None = None) -> ModelProblem:
    """Turns an answer that isn't 200 into a reason."""
    detail, code, facts = body.strip(), "", {}
    try:
        error = json.loads(body).get("error", {})
        if isinstance(error, dict):
            detail = str(error.get("message") or detail)
            code = f"{error.get('code') or ''} {error.get('type') or ''}"
            if isinstance(error.get("n_ctx"), int):
                facts["limit"] = error["n_ctx"]
        else:
            detail = str(error)
    except (json.JSONDecodeError, AttributeError, RecursionError):
        pass
    said = f"{code} {detail}".lower()
    if status in (400, 413, 422, 500) and any(words in said for words in TOO_LONG):
        return ModelProblem("too_long", detail, **facts)
    if status == 402 or "insufficient_quota" in said or "billing" in code or "credit balance" in said:
        return ModelProblem("no_credit", detail)
    if status in (401, 403) or "api key not valid" in said or "invalid_api_key" in said:
        return ModelProblem("wrong_key", detail)
    if status == 404:
        return ModelProblem("no_model", detail)
    if status == 429:
        wait = int(retry_after) if retry_after and retry_after.isdecimal() else None
        return ModelProblem("too_fast", detail, wait=wait)
    if status in (502, 503, 504, 529):
        return ModelProblem("overloaded", detail)
    return ModelProblem("failed", detail or f"HTTP {status}")


def connection_problem(error: httpx2.HTTPError, started: bool) -> ModelProblem:
    if isinstance(error, httpx2.ReadTimeout):
        return ModelProblem("silent")
    if started:
        return ModelProblem("cut_off")
    return ModelProblem("unreachable", type(error).__name__)


@dataclass
class Calls:
    """Tool calls that arrive in pieces."""

    found: dict[int, dict[str, str]] = field(default_factory=dict)

    def add(self, index: int, id: str = "", name: str = "", raw: str = "") -> None:
        call = self.found.setdefault(index, {"id": "", "name": "", "raw": ""})
        call["id"] = call["id"] or id
        call["name"] = call["name"] or name
        call["raw"] += raw

    def finished(self) -> list[ToolCall]:
        return [
            ToolCall(call["id"] or f"call_{index}", call["name"], call["raw"])
            for index, call in sorted(self.found.items())
            if call["name"]
        ]
