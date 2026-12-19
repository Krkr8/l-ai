"""A model server with scripted answers. It speaks like OpenAI's chat completions and like Anthropic's messages.

Run it with `uv run --project engine python tests/fakes/model_server.py --port 9100`. The name of the model chooses
what happens; see SCRIPTS. `GET /log` lists what was asked and whether the asker left early.
"""

import argparse
import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

LIMIT = 4096  # tokens of the model "small"

LONG = (
    "Here is a longer answer, so that there is something to watch. "
    "It has a few paragraphs, a list, some code and a table.\n\n"
    "## A heading\n\n"
    "- The first point, with **bold** words\n- The second point, with `code`\n- The third point\n\n"
    "```python\ndef greet(name: str) -> str:\n    return f\"Hello, {name}!\"\n\n\nprint(greet(\"world\"))\n```\n\n"
    "| Day | Plan |\n|---|---|\n| Monday | Read a chapter |\n| Tuesday | Write it down |\n\n"
    "And a last sentence to end with. "
)  # fmt: skip

RICH = """# A walk through everything

A paragraph with **bold**, *italic*, ~~old~~, `code`, a [link](https://example.org/a_(b)) and money: $5 or $7.

1. First, with a formula $a^2 + b^2 = c^2$ inside
2. Second
   - a point below
   - another one
3. Third

- [x] done
- [ ] still open

> Somebody said this once, and it was worth keeping.

$$
\\int_0^1 x^2\\,dx = \\frac{1}{3}
$$

```js
// A comment
export function add(a, b) {
  return a + b; // 1 + 2
}
```

| Name | What it does | Price |
|:-----|:------------:|------:|
| Lamp | Gives light in the evening | 12 |
| Chair with a longer name | Something to sit on | 48 |

هذه فقرة بالعربية مع كلمة English في وسطها ورقم 42.

---

![a picture](https://example.org/secret.png) <script>alert(1)</script> &amp; the end.
"""  # fmt: skip


@dataclass
class Script:
    text: str = ""
    thought: str = ""
    calls: list[tuple[str, str]] = field(default_factory=list)  # (name, values as JSON)
    pause: float = 0.002
    size: int = 4  # letters in one piece
    end: str = "stop"  # stop, length, cut, error
    status: int = 200
    error: dict[str, Any] = field(default_factory=dict)
    wait: float = 0.0  # before the first word


def last_words(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        content = message.get("content")
        if message["role"] in ("user", "tool") and content:
            if isinstance(content, str):
                return content
            return " ".join(str(part.get("text") or part.get("content") or "") for part in content)
    return ""


def script(model: str, body: dict[str, Any]) -> Script:
    messages = body["messages"]
    asked = last_words(messages)
    answered = any(
        message["role"] == "tool"
        or (isinstance(message.get("content"), list) and any(part.get("type") == "tool_result" for part in message["content"]))
        for message in messages
    )  # fmt: skip
    everything = json.dumps(body, ensure_ascii=False)
    match model:
        case "echo":
            return Script(f"You said: {asked}")
        case "slow":
            return Script(LONG, pause=0.06)
        case "fast":
            return Script(LONG * 40, pause=0, size=60)
        case "steady":  # about sixty words a second, like a good graphics card
            return Script(LONG * 20, pause=0.016, size=6)
        case "rich":
            return Script(RICH, pause=0.008, size=5)
        case "bursts":
            return Script(LONG * 3, pause=0.5, size=180)
        case "thinking":
            return Script("The answer is 42.", thought="Let me think about this. Six times seven is 42. ", pause=0.01)
        case "waits":
            return Script("I had to load first.", wait=1.5)
        case "tools":
            if answered:
                return Script(f"The tool said: {asked}")
            return Script("I will look that up. ", calls=[("look_up", json.dumps({"words": asked}))])
        case "bad-tools":
            return Script("Sorry, I can't.") if answered else Script(calls=[("look_up", '{"words": "bro')])
        case "broken-json":
            return Script("Half of", end="garbage")
        case "cut-off":
            return Script("This stops in the mid", end="cut")
        case "error-inside":
            return Script("It starts well but ", end="error")
        case "too-short":
            return Script("This answer has no end because", end="length")
        case "empty":
            return Script("")
        case "wrong-key":
            return Script(status=401, error={"message": "Incorrect API key provided.", "code": "invalid_api_key"})
        case "no-credit":
            return Script(status=429, error={"message": "You exceeded your quota.", "code": "insufficient_quota"})
        case "rate-limit":
            return Script(status=429, error={"message": "Too many requests.", "code": "rate_limit_exceeded"})
        case "overloaded":
            return Script(status=503, error={"message": "Try again later."})
        case "small":
            # Like a small model with a fixed size: complains when it's too long, and remembers what it can see.
            if len(everything) / 3.4 > LIMIT:
                return Script(
                    status=400,
                    error={"message": "the request exceeds the available context size", "type": "exceed_context_size_error", "n_ctx": LIMIT},
                )  # fmt: skip
            if "new notes" in asked:
                return Script("Notes: " + " ".join(sorted(set(re.findall(r"secret-\d+", asked)))))
            found = sorted(set(re.findall(r"secret-\d+", everything)))
            return Script("I can see " + (", ".join(found) or "nothing") + ".")
    return Script(f"Hello! I am {model}.")


class FakeModels:
    def __init__(self) -> None:
        self.log: list[dict[str, Any]] = []

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/v1/models", self.models),
                Route("/v1/chat/completions", self.openai, methods=["POST"]),
                Route("/v1/messages", self.anthropic, methods=["POST"]),
                Route("/log", self.show_log),
            ]
        )

    async def models(self, _: Request) -> Response:
        names = ["echo", "slow", "fast", "bursts", "thinking", "tools", "small"]
        return JSONResponse({"object": "list", "data": [{"id": name, "object": "model"} for name in names]})

    async def show_log(self, _: Request) -> Response:
        return JSONResponse(self.log)

    def _note(self, body: dict[str, Any], request: Request) -> dict[str, Any]:
        entry = {"model": body["model"], "body": body, "pieces": 0, "left_early": False, "finished": False,
                 "key": request.headers.get("authorization") or request.headers.get("x-api-key")}  # fmt: skip
        self.log.append(entry)
        return entry

    async def openai(self, request: Request) -> Response:
        body = await request.json()
        entry = self._note(body, request)
        plan = script(body["model"], body)
        if plan.status != 200:
            return JSONResponse({"error": plan.error}, plan.status, headers={"Retry-After": "7"})

        def event(delta: dict[str, Any], why: str | None = None) -> str:
            return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": why}]}) + "\n\n"

        async def stream() -> AsyncIterator[str]:
            yield event({"role": "assistant", "content": ""})
            async for piece in self._pieces(plan.thought, plan, entry):
                yield event({"reasoning_content": piece})
            async for piece in self._pieces(plan.text, plan, entry):
                yield event({"content": piece})
            for index, (name, values) in enumerate(plan.calls):
                yield event({"tool_calls": [{"index": index, "id": f"call-{index}", "type": "function",
                                             "function": {"name": name, "arguments": ""}}]})  # fmt: skip
                for at in range(0, len(values), 7):
                    yield event({"tool_calls": [{"index": index, "function": {"arguments": values[at : at + 7]}}]})
            if plan.end == "garbage":
                yield 'data: {"choices": [{"delta": \n\n'
            elif plan.end == "error":
                yield 'data: {"error": {"message": "The graphics card ran out of memory."}}\n\n'
            elif plan.end != "cut":
                yield event({}, "tool_calls" if plan.calls else plan.end)
                yield 'data: {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20}}\n\n'
                yield "data: [DONE]\n\n"
            entry["finished"] = True

        return StreamingResponse(self._watched(stream(), entry), media_type="text/event-stream")

    async def anthropic(self, request: Request) -> Response:
        body = await request.json()
        entry = self._note(body, request)
        plan = script(body["model"], body)
        if plan.status != 200:
            return JSONResponse({"type": "error", "error": plan.error}, plan.status)

        def event(kind: str, **data: Any) -> str:
            return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"

        async def stream() -> AsyncIterator[str]:
            yield event("message_start", message={"id": "msg_1", "usage": {"input_tokens": 100}})
            yield event("ping")
            index = 0
            if plan.thought:
                yield event(
                    "content_block_start",
                    index=0,
                    content_block={"type": "thinking", "thinking": "", "signature": ""},
                )
                async for piece in self._pieces(plan.thought, plan, entry):
                    yield event("content_block_delta", index=0, delta={"type": "thinking_delta", "thinking": piece})
                yield event("content_block_delta", index=0, delta={"type": "signature_delta", "signature": "signed"})
                yield event("content_block_stop", index=0)
                index = 1
            if plan.text:
                yield event("content_block_start", index=index, content_block={"type": "text", "text": ""})
                async for piece in self._pieces(plan.text, plan, entry):
                    yield event("content_block_delta", index=index, delta={"type": "text_delta", "text": piece})
                yield event("content_block_stop", index=index)
                index += 1
            for number, (name, values) in enumerate(plan.calls):
                yield event(
                    "content_block_start",
                    index=index,
                    content_block={"type": "tool_use", "id": f"toolu_{number}", "name": name, "input": {}},
                )
                for at in range(0, len(values), 7):
                    yield event(
                        "content_block_delta",
                        index=index,
                        delta={"type": "input_json_delta", "partial_json": values[at : at + 7]},
                    )
                yield event("content_block_stop", index=index)
                index += 1
            if plan.end == "garbage":
                yield 'event: content_block_delta\ndata: {"type": \n\n'
            elif plan.end == "error":
                yield event("error", error={"type": "overloaded_error", "message": "Overloaded"})
            elif plan.end != "cut":
                why = "tool_use" if plan.calls else {"stop": "end_turn", "length": "max_tokens"}[plan.end]
                yield event("message_delta", delta={"stop_reason": why}, usage={"output_tokens": 20})
                yield event("message_stop")
            entry["finished"] = True

        return StreamingResponse(self._watched(stream(), entry), media_type="text/event-stream")

    async def _pieces(self, text: str, plan: Script, entry: dict[str, Any]) -> AsyncIterator[str]:
        if text and plan.wait:
            await asyncio.sleep(plan.wait)
        start = time.monotonic()
        for number, at in enumerate(range(0, len(text), plan.size), 1):
            yield text[at : at + plan.size]
            entry["pieces"] += 1
            # Windows sleeps 16 ms at least. Looking at the clock keeps the pace the same everywhere.
            await asyncio.sleep(max(0.0, start + number * plan.pause - time.monotonic()))

    async def _watched(self, stream: AsyncIterator[str], entry: dict[str, Any]) -> AsyncIterator[str]:
        try:
            async for text in stream:
                yield text
        finally:
            entry["left_early"] = not entry["finished"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=9100)
    options = parser.parse_args()
    uvicorn.run(FakeModels().app(), host="127.0.0.1", port=options.port, log_level="warning")
