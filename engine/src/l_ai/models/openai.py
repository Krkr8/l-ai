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
    Thought,
    Turn,
    client,
    complaint,
    connection_problem,
    events,
    in_order,
)


class OpenAI:
    def __init__(
        self,
        address: str,
        name: str,
        limit: int,
        key: str = "",
        most_field: str = "max_tokens",
        extra: dict[str, Any] | None = None,
        quick: dict[str, Any] | None = None,
        careful: dict[str, Any] | None = None,
    ) -> None:
        """[extra] goes with every request, [quick] with those that should be answered without thinking, and [careful]
        with those in which exact values matter."""
        self.address = address
        self.name = name
        self.limit = limit
        self.key = key
        self.most_field = most_field
        self.extra = extra or {}
        self.quick = quick or {}
        self.careful = careful or {}

    async def answer(self, request: Request) -> AsyncGenerator[Piece]:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [
                *([{"role": "system", "content": request.system}] if request.system else []),
                *(_message(turn) for turn in request.turns),
            ],
            "stream": True,
            "stream_options": {"include_usage": True},
            self.most_field: request.most,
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
                async for piece in _pieces(response.aiter_lines()):
                    yield piece
        except httpx2.HTTPError as error:
            raise connection_problem(error, started) from error


async def _pieces(lines: AsyncIterator[str]) -> AsyncIterator[Piece]:
    calls = Calls()
    why: str | None = None
    usage: dict[str, Any] = {}
    thoughts = ""
    async for event in events(lines):
        if error := event.get("error"):
            message = error.get("message") if isinstance(error, dict) else error
            raise ModelProblem("failed", str(message))
        usage = event.get("usage") or usage
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            if thought := delta.get("reasoning_content") or delta.get("reasoning"):
                thoughts += str(thought)
                yield Thought(str(thought))
            if text := delta.get("content"):
                yield Text(str(text))
            for place, call in enumerate(delta.get("tool_calls") or []):
                function = call.get("function") or {}
                calls.add(
                    call.get("index", place),
                    call.get("id") or "",
                    function.get("name") or "",
                    function.get("arguments") or "",
                )
            why = choice.get("finish_reason") or why
    if why is None:
        raise ModelProblem("cut_off")
    if why == "content_filter":
        raise ModelProblem("refused")
    found = calls.finished() if why != "length" else []  # a call that was cut off is not a call
    for finished in found:
        yield finished
    yield Ended(
        "tools" if found else "length" if why == "length" else "done",
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        thoughts or None,
    )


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
        if turn.replay:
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
