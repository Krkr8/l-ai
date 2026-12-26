"""Ollama's own way of talking. Its OpenAI-like one can't say how much the model should hold, and then forgets
the beginning of a chat without a word."""

import json
from collections.abc import AsyncGenerator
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
    in_order,
    in_seconds,
)


class Ollama:
    def __init__(self, address: str, name: str, limit: int, thinks: bool = False) -> None:
        self.address = address
        self.name = name
        self.limit = limit
        self.thinks = thinks

    async def answer(self, request: Request) -> AsyncGenerator[Piece]:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [
                *([{"role": "system", "content": request.system}] if request.system else []),
                *_messages(request.turns),
            ],
            "stream": True,
            "options": {"num_ctx": self.limit, "num_predict": request.most},
        }
        if self.thinks:
            body["think"] = request.think
        if request.tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {"name": tool.name, "description": tool.description, "parameters": tool.inputs},
                }
                for tool in request.tools
            ]
        started = False
        calls = 0
        thoughts = ""
        try:
            async with (
                client(self.address, {}) as http,
                http.stream("POST", "api/chat", json=body) as response,
            ):
                if response.status_code != 200:
                    raise complaint(response.status_code, (await response.aread()).decode("utf-8", "replace"))
                started = True
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        event = json.loads(line)
                    except (json.JSONDecodeError, RecursionError) as error:
                        raise ModelProblem("broken", line[:200]) from error
                    if said := event.get("error"):
                        raise ModelProblem("failed", str(said))
                    message = event.get("message") or {}
                    if thought := message.get("thinking"):
                        thoughts += thought
                        yield Thought(thought)
                    if text := message.get("content"):
                        yield Text(text)
                    for call in message.get("tool_calls") or []:
                        function = call["function"]
                        yield ToolCall(f"call_{calls}", function["name"], json.dumps(function.get("arguments") or {}))
                        calls += 1
                    if event.get("done"):
                        why = event.get("done_reason")
                        yield Ended(
                            "tools" if calls else "length" if why == "length" else "done",
                            event.get("prompt_eval_count"),
                            event.get("eval_count"),
                            thoughts or None,
                            seconds=in_seconds(event.get("eval_duration"), 1_000_000_000),
                        )
                        return
        except httpx2.HTTPError as problem:
            raise connection_problem(problem, started) from problem
        raise ModelProblem("cut_off")


def _messages(turns: tuple[Turn, ...]) -> list[dict[str, Any]]:
    names: dict[str, str] = {}  # results name the tool, not the call
    messages: list[dict[str, Any]] = []
    for turn in turns:
        if turn.role == "tool":
            messages.append({"role": "tool", "tool_name": names.get(turn.answers, ""), "content": turn.text})
        elif turn.role == "assistant":
            message: dict[str, Any] = {"role": "assistant", "content": turn.text}
            if turn.calls:
                names |= {call.id: call.name for call in turn.calls}
                message["tool_calls"] = [
                    {"function": {"name": call.name, "arguments": call.values() or {}}} for call in turn.calls
                ]
            if turn.replay:
                message["thinking"] = turn.replay
            messages.append(message)
        else:
            images = {"images": [image.data for image in turn.images]} if turn.images else {}
            # Ollama puts each picture where its own sign for one stands.
            text = "\n".join(one if isinstance(one, str) else "[img]" for one in in_order(turn))
            messages.append({"role": "user", "content": text if turn.images else turn.text, **images})
    return messages
