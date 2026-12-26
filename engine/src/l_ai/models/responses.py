"""OpenAI's own models, in the language of its responses. In the older one of chats they can't think and use tools."""

import json
from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

import httpx2

from .base import (
    Ended,
    ModelProblem,
    Piece,
    Request,
    Text,
    Thinking,
    Thought,
    ToolCall,
    Turn,
    client,
    complaint,
    connection_problem,
    events,
    first_that_works,
    in_order,
)


class Responses:
    def __init__(self, address: str, name: str, limit: int, key: str, thinking: Thinking) -> None:
        self.address = address
        self.name = name
        self.limit = limit
        self.key = key
        self.thinking = thinking

    def answer(self, request: Request) -> AsyncGenerator[Piece]:
        ways = self.thinking.ways(request, "max_output_tokens")
        return first_that_works((self.address, self.name), ways, lambda way: self._ask(request, way))

    async def _ask(self, request: Request, way: dict[str, Any]) -> AsyncGenerator[Piece]:
        body: dict[str, Any] = {
            "model": self.name,
            "input": [item for turn in request.turns for item in _items(turn)],
            "stream": True,
            "store": False,  # otherwise OpenAI keeps every answer
            **way,
        }
        if "reasoning" in way:
            body["include"] = [
                "reasoning.encrypted_content"
            ]  # nothing is kept there, so its thoughts have to come along
        if request.system:
            body["instructions"] = request.system
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.inputs,
                    "strict": False,  # it would demand descriptions of a certain kind
                }
                for tool in request.tools
            ]
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        started = False
        try:
            async with (
                client(self.address, headers) as http,
                http.stream("POST", "responses", json=body) as response,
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
    items: list[dict[str, Any]] = []
    calls: list[ToolCall] = []
    part = None  # its thoughts come in parts, each with a title
    async for event in events(lines):
        match event.get("type"):
            case "response.output_text.delta" | "response.refusal.delta":
                yield Text(event["delta"])
            case "response.reasoning_summary_text.delta":
                if part not in (None, event.get("summary_index")):
                    yield Thought("\n\n")
                part = event.get("summary_index")
                yield Thought(event["delta"])
            case "response.output_item.done":
                item = event["item"]
                items.append(item)
                if item["type"] == "function_call":
                    calls.append(ToolCall(item["call_id"], item["name"], item["arguments"]))
            case "response.completed" | "response.incomplete" as kind:
                about = event["response"]
                why = (about.get("incomplete_details") or {}).get("reason")
                if why == "content_filter":
                    raise ModelProblem("refused")
                cut = kind == "response.incomplete"
                for call in [] if cut else calls:
                    yield call
                usage = about.get("usage") or {}
                yield Ended(
                    "length" if cut else "tools" if calls else "done",
                    usage.get("input_tokens"),
                    usage.get("output_tokens"),
                    items,
                )
                return
            case "response.failed":
                raise _failure(event["response"].get("error") or {})
            case "error":
                raise _failure(event.get("error") or event)
    raise ModelProblem("cut_off")


def _failure(error: dict[str, Any]) -> ModelProblem:
    known = {"rate_limit_exceeded": 429, "insufficient_quota": 429, "server_is_overloaded": 503}
    return complaint(known.get(str(error.get("code")), 500), json.dumps({"error": error}))


def _items(turn: Turn) -> list[dict[str, Any]]:
    if turn.role == "tool":
        return [{"type": "function_call_output", "call_id": turn.answers, "output": turn.text}]
    if turn.role == "assistant":
        if turn.replay:
            ids = iter(call.id for call in turn.calls)
            return [
                {**item, "call_id": next(ids, item["call_id"])} if item["type"] == "function_call" else item
                for item in turn.replay
            ]
        return [
            *([{"role": "assistant", "content": turn.text}] if turn.text else []),
            *(
                {
                    "type": "function_call",
                    "call_id": call.id,
                    "name": call.name,
                    "arguments": call.raw if call.values() is not None else "{}",
                }
                for call in turn.calls
            ),
        ]
    parts = [
        {"type": "input_text", "text": one}
        if isinstance(one, str)
        else {"type": "input_image", "image_url": f"data:{one.type};base64,{one.data}"}
        for one in in_order(turn)
    ]
    return [{"role": "user", "content": parts}]
