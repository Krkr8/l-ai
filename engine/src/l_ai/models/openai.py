"""Models that speak the language of OpenAI's chat completions: llama-server, Ollama, LM Studio and most clouds."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import httpx2

from .base import (
    Calls,
    Ended,
    ModelProblem,
    Piece,
    Request,
    Text,
    Thinking,
    Thought,
    Turn,
    client,
    complaint,
    connection_problem,
    events,
    first_that_works,
    in_order,
    in_seconds,
)

AS_USUAL = Thinking()
TAGS = ("think", "thought")  # Google and some servers write their thoughts into the text, between these


class OpenAI:
    def __init__(
        self,
        address: str,
        name: str,
        limit: int,
        key: str = "",
        most: int | None = None,
        thinking: Thinking = AS_USUAL,
        extra: dict[str, Any] | None = None,
        quick: dict[str, Any] | None = None,
        careful: dict[str, Any] | None = None,
    ) -> None:
        """[most] is what the model writes at most. [extra] goes with every request, [quick] with those that should be
        answered without thinking, and [careful] with those in which exact values matter."""
        self.address = address
        self.name = name
        self.limit = limit
        self.key = key
        self.most = most
        self.thinking = thinking
        self.extra = extra or {}
        self.quick = quick or {}
        self.careful = careful or {}

    def answer(self, request: Request) -> AsyncGenerator[Piece]:
        ways = self.thinking.ways(request, "max_tokens", self.most)
        return first_that_works((self.address, self.name), ways, lambda way: self._ask(request, way))

    async def _ask(self, request: Request, way: dict[str, Any]) -> AsyncGenerator[Piece]:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [
                *([{"role": "system", "content": request.system}] if request.system else []),
                *(_message(turn) for turn in request.turns),
            ],
            "stream": True,
            "stream_options": {"include_usage": True},
            **way,
            **self.extra,
            **({} if request.think else self.quick),
            **(self.careful if request.careful else {}),
        }
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.inputs,
                    },
                }
                for tool in request.tools
            ]
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        started = False
        try:
            async with (
                client(self.address, headers) as http,
                http.stream("POST", "chat/completions", json=body) as response,
            ):
                if response.status_code != 200:
                    text = (await response.aread()).decode("utf-8", "replace")
                    raise complaint(response.status_code, text, response.headers.get("retry-after"))
                started = True
                async for piece in _pieces(response.aiter_lines(), self.thinking.back):
                    yield piece
        except httpx2.HTTPError as error:
            raise connection_problem(error, started) from error


async def _pieces(lines: AsyncIterator[str], back: bool = True) -> AsyncIterator[Piece]:
    calls = Calls()
    why: str | None = None
    usage: dict[str, Any] = {}
    seconds: float | None = None
    thoughts = ""
    details: list[dict[str, Any]] = []
    tagged = _Tagged()
    async for event in events(lines):
        if error := event.get("error"):
            message = error.get("message") if isinstance(error, dict) else error
            raise ModelProblem("failed", str(message))
        usage = event.get("usage") or usage
        if isinstance(timings := event.get("timings"), dict):  # only llama.cpp says it
            seconds = in_seconds(timings.get("predicted_ms"), 1000)
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            found: list[Piece] = []
            if thought := delta.get("reasoning_content") or delta.get("reasoning"):
                found.append(Thought(str(thought)))
            if text := delta.get("content"):
                found += tagged.pieces(str(text))
            for piece in found:
                thoughts += piece.text if isinstance(piece, Thought) else ""
                yield piece
            _join(details, delta.get("reasoning_details") or [])
            for call in delta.get("tool_calls") or []:
                function = call.get("function") or {}
                calls.add(
                    call.get("index"),
                    call.get("id") or "",
                    function.get("name") or "",
                    function.get("arguments") or "",
                    {name: value for name, value in call.items() if name not in ("index", "id", "type", "function")},
                )
            why = choice.get("finish_reason") or why
    for piece in tagged.end():
        yield piece
    if why is None:
        raise ModelProblem("cut_off")
    if why == "content_filter":
        raise ModelProblem("refused")
    finished = calls.finished() if why != "length" else []  # a call that was cut off is not a call
    for one in finished:
        yield one
    replay: Any = thoughts if thoughts and back else None
    if details or any(calls.more()):
        said = {"reasoning_details": details} if details else {"reasoning_content": replay} if replay else {}
        replay = {"message": said, "calls": calls.more()}
    yield Ended(
        "tools" if finished else "length" if why == "length" else "done",
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        replay,
        usage.get("cost"),  # OpenRouter says it
        seconds,
    )


def _join(details: list[dict[str, Any]], more: list[dict[str, Any]]) -> None:
    """OpenRouter wants its thoughts back as they were, and sends them in pieces."""
    for one in more:
        last = details[-1] if details else {}
        same = all(one.get(name) == last.get(name) for name in ("type", "index"))
        if not same or one.get("type") == "reasoning.encrypted":
            details.append(dict(one))
            continue
        for name, value in one.items():
            if name in ("text", "summary") and value:
                last[name] = (last.get(name) or "") + value
            elif value is not None:
                last[name] = value


class _Tagged:
    """Takes the thoughts out of a text that begins with them."""

    def __init__(self) -> None:
        self.held = ""  # may turn out to be a tag
        self.tag = ""  # the one we are in
        self.over = False  # the answer has begun. What stands there now is meant to be read

    def pieces(self, text: str) -> list[Piece]:
        found: list[Piece] = []
        text, self.held = self.held + text, ""
        while text and not self.over:
            if self.tag:
                before, end, text = text.partition(f"</{self.tag}>")
                if end:
                    self.tag = ""
                else:
                    before, self.held = _split(before, f"</{self.tag}>")
                found += [Thought(before)] if before else []
                continue
            text = text.lstrip()
            opened = next((tag for tag in TAGS if text.startswith(f"<{tag}>")), None)
            if opened:
                self.tag, text = opened, text.removeprefix(f"<{opened}>").lstrip()
            elif any(f"<{tag}>".startswith(text) for tag in TAGS):
                self.held, text = text, ""
            else:
                self.over = True
        return [*found, *([Text(text)] if text else [])]

    def end(self) -> list[Piece]:
        held, self.held = self.held, ""
        return [Thought(held) if self.tag else Text(held)] if held else []


def _split(text: str, tag: str) -> tuple[str, str]:
    """What is surely no tag, and the end of the text that may become one."""
    for size in range(min(len(tag) - 1, len(text)), 0, -1):
        if tag.startswith(text[-size:]):
            return text[:-size], text[-size:]
    return text, ""


def _message(turn: Turn) -> dict[str, Any]:
    if turn.role == "tool":
        return {"role": "tool", "tool_call_id": turn.answers, "content": turn.text}
    if turn.role == "assistant":
        message: dict[str, Any] = {"role": "assistant", "content": turn.text or None}
        if turn.calls:
            message["tool_calls"] = [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.name,
                        "arguments": call.raw if call.values() is not None else "{}",
                    },
                }
                for call in turn.calls
            ]
        if isinstance(turn.replay, dict):
            message |= turn.replay["message"]
            for call, more in zip(message.get("tool_calls", []), turn.replay["calls"], strict=False):
                call |= more
        elif turn.replay:
            message["reasoning_content"] = turn.replay
        return message
    if not turn.images:
        return {"role": "user", "content": turn.text}
    parts = [
        {"type": "text", "text": one}
        if isinstance(one, str)
        else {"type": "image_url", "image_url": {"url": f"data:{one.type};base64,{one.data}"}}
        for one in in_order(turn)
    ]
    return {"role": "user", "content": parts}
