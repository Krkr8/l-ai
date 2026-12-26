"""Anthropic's own Messages API."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import httpx2

from .base import (
    Ended,
    ModelProblem,
    Piece,
    Request,
    Text,
    Thought,
    ToolCall,
    Turn,
    client,
    complaint,
    connection_problem,
    events,
    in_order,
)

ADDRESS = "https://api.anthropic.com/v1"
VERSION = "2026-10-21"


class Anthropic:
    def __init__(
        self,
        name: str,
        limit: int,
        key: str,
        most: int = 32_000,
        adaptive: bool = True,
        address: str = ADDRESS,
        room: int = 0,
    ) -> None:
        """[adaptive]: whether this model decides by itself how much to think. The models list says so. [room]: tokens
        for its thoughts, which count as part of the answer."""
        self.address = address
        self.name = name
        self.limit = limit
        self.key = key
        self.most = most
        self.adaptive = adaptive
        self.room = room if adaptive else 0

    async def answer(self, request: Request) -> AsyncGenerator[Piece]:
        body: dict[str, Any] = {
            "model": self.name,
            "max_tokens": min(request.most + self.room, self.most),
            "messages": _messages(request.turns),
            "stream": True,
            "cache_control": {"type": "ephemeral"},
        }
        if request.system:
            body["system"] = request.system
        if self.adaptive:
            body["thinking"] = {"type": "adaptive", "display": "summarized"}
            if not request.think:
                body["output_config"] = {"effort": "low"}
        if request.tools:
            body["tools"] = [
                {"name": tool.name, "description": tool.description, "input_schema": tool.inputs}
                for tool in request.tools
            ]
        headers = {"x-api-key": self.key, "anthropic-version": VERSION}
        started = False
        try:
            async with (
                client(self.address, headers) as http,
                http.stream("POST", "messages", json=body) as response,
            ):
                if response.status_code != 200:
                    text = (await response.aread()).decode("utf-8", "replace")
                    raise complaint(response.status_code, text, response.headers.get("retry-after"))
                started = True
                async for piece in _pieces(response.aiter_lines()):
                    yield piece
        except httpx2.HTTPError as error:
            raise connection_problem(error, started) from error


async def _pieces(lines: AsyncIterator[str]) -> AsyncIterator[Piece]:
    blocks: dict[int, dict[str, Any]] = {}
    raw: dict[int, str] = {}
    why: str | None = None
    read: int | None = None
    written: int | None = None
    ended = False
    async for event in events(lines):
        kind = event.get("type")
        if kind == "message_start":
            usage = event["message"].get("usage") or {}
            read = sum(
                usage.get(name) or 0
                for name in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
            )
        elif kind == "content_block_start":
            blocks[event["index"]] = dict(event["content_block"])
            raw[event["index"]] = ""
        elif kind == "content_block_delta":
            block, delta = blocks[event["index"]], event["delta"]
            if delta["type"] == "text_delta":
                block["text"] = block.get("text", "") + delta["text"]
                yield Text(delta["text"])
            elif delta["type"] == "thinking_delta":
                block["thinking"] = block.get("thinking", "") + delta["thinking"]
                if delta["thinking"]:
                    yield Thought(delta["thinking"])
            elif delta["type"] == "signature_delta":
                block["signature"] = block.get("signature", "") + delta["signature"]
            elif delta["type"] == "input_json_delta":
                raw[event["index"]] += delta["partial_json"]
        elif kind == "message_delta":
            why = event["delta"].get("stop_reason") or why
            written = (event.get("usage") or {}).get("output_tokens", written)
        elif kind == "message_stop":
            ended = True
        elif kind == "error":
            error = event.get("error") or {}
            status = {"overloaded_error": 529, "rate_limit_error": 429}.get(str(error.get("type")), 500)
            raise complaint(status, error.get("message", ""))
    if not ended:
        raise ModelProblem("cut_off")
    if why == "refusal":
        raise ModelProblem("refused")
    calls = []
    for index, block in sorted(blocks.items()):
        if block["type"] == "tool_use":
            call = ToolCall(block["id"], block["name"], raw[index])
            block["input"] = call.values() or {}
            calls.append(call)
    found = calls if why == "tool_use" else []
    for finished in found:
        yield finished
    yield Ended(
        "tools" if found else "length" if why in ("max_tokens", "model_context_window_exceeded") else "done",
        read,
        written,
        [blocks[index] for index in sorted(blocks)],
    )


def _messages(turns: tuple[Turn, ...]) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = []
    for turn in turns:
        if turn.role == "tool":
            result = {
                "type": "tool_result",
                "tool_use_id": turn.answers,
                "content": turn.text,
                **({"is_error": True} if turn.failed else {}),
            }
            # All results of one round belong into one message.
            if messages and messages[-1]["role"] == "user" and messages[-1].get("results"):
                messages[-1]["content"].append(result)
            else:
                messages.append({"role": "user", "content": [result], "results": True})
        elif turn.role == "assistant":
            content = turn.replay or [
                *([{"type": "text", "text": turn.text}] if turn.text else []),
                *(
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.values() or {}}
                    for call in turn.calls
                ),
            ]
            messages.append({"role": "assistant", "content": content})
        else:
            parts = [
                {"type": "text", "text": one}
                if isinstance(one, str)
                else {"type": "image", "source": {"type": "base64", "media_type": one.type, "data": one.data}}
                for one in in_order(turn)
            ]
            messages.append({"role": "user", "content": parts})
    return [{"role": message["role"], "content": message["content"]} for message in messages]
