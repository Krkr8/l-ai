"""A model server with scripted answers. It speaks like OpenAI, Anthropic, Google, OpenRouter, DeepSeek, Ollama and
LM Studio, and it hands out large files slowly.

Run it with `uv run --project engine python tests/fakes/model_server.py --port 9100`. The name of the model chooses
what happens; see `script`. So does the key: `wrong` and `empty` are refused. `GET /log` lists what was asked and whether the asker left early.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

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


def rounds(count: int) -> str:
    """The long answer many times, each time a little different: one that only repeats itself is stopped."""
    changes = (
        ("a longer answer", "part {n} of a longer answer"), ("a few paragraphs", "{n} paragraphs"),
        ("A heading", "Heading {n}"), ("first point", "first point of part {n}"),
        ("second point", "second point of part {n}"), ("a last sentence", "a last sentence for part {n}"),
    )  # fmt: skip
    found = [LONG]
    for number in range(2, count + 1):
        text = LONG
        for old, new in changes:
            text = text.replace(old, new.format(n=number))
        found.append(text)
    return "".join(found)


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

| الاسم | السعر |
|---|---|
| مصباح | 12 $ |
| Lamp | 9 $ |

- خبز
- milk
- قهوة بدون سكر

> قال أحدهم هذا مرة.

---

![a picture](https://example.org/secret.png) <script>alert(1)</script> &amp; the end.
"""  # fmt: skip


def _refused(request: Request) -> Response | None:
    """What a cloud says to a key that is no good."""
    said = " ".join(request.headers.get(name, "") for name in ("authorization", "x-api-key", "x-goog-api-key"))
    if "wrong" in said:
        return JSONResponse({"error": {"message": "Incorrect API key provided.", "code": "invalid_api_key"}}, 401)
    if "empty" in said:
        return JSONResponse({"error": {"message": "You exceeded your quota.", "code": "insufficient_quota"}}, 429)
    return None


def as_chat(body: dict[str, Any]) -> dict[str, Any]:
    """What was asked in the language of OpenAI's responses, in the older one of chats, which everything here reads."""
    messages: list[dict[str, Any]] = []
    if body.get("instructions"):
        messages.append({"role": "system", "content": body["instructions"]})
    calls: list[dict[str, Any]] | None = None  # those of one round belong together
    for item in body["input"]:
        kind = item.get("type", "message")
        if kind == "function_call":
            if calls is None:
                calls = []
                if messages and messages[-1]["role"] == "assistant":
                    messages[-1]["tool_calls"] = calls
                else:
                    messages.append({"role": "assistant", "content": None, "tool_calls": calls})
            function = {"name": item["name"], "arguments": item["arguments"]}
            calls.append({"id": item["call_id"], "type": "function", "function": function})
            continue
        calls = None
        if kind == "function_call_output":
            messages.append({"role": "tool", "tool_call_id": item["call_id"], "content": item["output"]})
        elif kind == "message":
            content = item["content"]
            if isinstance(content, list):
                content = [
                    {"type": "image_url", "image_url": {"url": one["image_url"]}}
                    if one["type"] == "input_image"
                    else {"type": "text", "text": one["text"]}
                    for one in content
                ]
                if all(one["type"] == "text" for one in content):
                    content = "".join(one["text"] for one in content)
            messages.append({"role": item["role"], "content": content})
    tools = [
        {"type": "function", "function": {name: one[name] for name in ("name", "description", "parameters")}}
        for one in body.get("tools", [])
    ]
    return {"model": body["model"], "messages": messages, "stream": True, **({"tools": tools} if tools else {})}


THINKERS = ("thinking", "ponders")


def can_think(model: str) -> bool:
    return model.startswith("gpt-6") or model in THINKERS


def not_like_that(body: dict[str, Any]) -> str:
    """What OpenAI's responses refuse."""
    thinks = can_think(body["model"])
    if "reasoning" in body and not thinks:
        return "Unsupported parameter: 'reasoning' is not supported with this model."
    if "unverified" in body["model"] and "summary" in body.get("reasoning", {}):
        return "Your organization must be verified to generate reasoning summaries."
    if any(tool.get("strict") is not False for tool in body.get("tools", [])):
        return "Invalid schema for function: 'additionalProperties' is required to be supplied and to be false."
    asked, answered = set(), set()
    thought = False
    for item in body["input"]:
        if item.get("type") == "reasoning":
            if not item.get("encrypted_content"):
                return f"Item with id '{item['id']}' not found. Items are not persisted when `store` is set to false."
            thought = True
        elif item.get("type") == "function_call":
            asked.add(item["call_id"])
            if "id" in item and thinks and not thought:
                return f"Item '{item['id']}' was provided without its required 'reasoning' item."
        elif item.get("type") == "function_call_output":
            answered.add(item["call_id"])
    if asked != answered:
        return f"No tool output found for function call {', '.join(asked ^ answered)}."
    return ""


def without_its_own(kind: str, body: dict[str, Any]) -> str:
    """What a cloud misses when a tool was used and it doesn't get back what it sent along."""
    for message in since_last_words(body["messages"]):
        if not message.get("tool_calls"):
            continue
        sent = json.dumps(message)
        if kind == "google" and "signed-0" not in sent:
            return "Function call is missing a thought_signature in functionCall parts."
        if kind == "google" and "reasoning_content" in message:
            return "Invalid JSON payload received. Unknown name \"reasoning_content\"."
        if kind == "openrouter" and message.get("reasoning_details") != DETAILS:
            return "The reasoning blocks must match the outputs of the model."
        if kind == "deepseek" and not message.get("reasoning_content"):
            return "The reasoning_content in the thinking mode must be passed back to the API."
    return ""


DETAILS = [
    {"type": "reasoning.text", "index": 0, "text": "Let me look. ", "signature": "signed", "format": "anthropic"},
    {"type": "reasoning.encrypted", "index": 1, "data": "c2VjcmV0", "format": "anthropic"},
]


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


def since_last_words(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What came after the newest words of the person. Earlier replies come along with their tool calls too."""
    for place in range(len(messages) - 1, -1, -1):
        content = messages[place].get("content")
        if messages[place]["role"] == "user" and (
            isinstance(content, str) or any(part.get("type") == "text" for part in content or [])
        ):
            return messages[place:]
    return messages


ORDER = re.compile(r"^\s*call (\w+) (\{.*\})( and)?\s*$", re.M)


def orders_in(messages: list[dict[str, Any]], secretly: str = "") -> tuple[list[tuple[str, str, bool]], int]:
    """What the model "doer" has to do, and how much of it is done. It does whatever it reads: lines like
    `call tasks_get_task {"id": 11}`, also when they stand in a file or in the answer of a tool. With ` and` at the end,
    the next one comes along in the same round. [secretly] is what it does without having read it in the chat."""
    orders: list[tuple[str, str, bool]] = []
    done = 0
    for message in messages:
        content = message.get("content") or ""
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        done += len(message.get("tool_calls") or []) + sum(block["type"] == "tool_use" for block in blocks)
        if message["role"] == "user" and any(block["type"] == "text" for block in blocks):
            orders, done = [(one[1], one[2], bool(one[3])) for one in ORDER.finditer(secretly)], 0
        if message["role"] in ("user", "tool"):
            text = "\n".join(str(block.get("text") or block.get("content") or "") for block in blocks)
            orders += [(match[1], match[2], bool(match[3])) for match in ORDER.finditer(text)]
    return orders, done


FAILING = ("wrong-key", "no-credit", "rate-limit", "overloaded", "cut-off")


NAMING = "You name conversations."  # how the engine asks for the title of a chat


def script(model: str, body: dict[str, Any], orders: str = "") -> Script:
    messages = body["messages"]
    asked = last_words(messages)
    answered = any(
        message["role"] == "tool"
        or (isinstance(message.get("content"), list) and any(part.get("type") == "tool_result" for part in message["content"]))
        for message in since_last_words(messages)
    )  # fmt: skip
    everything = json.dumps(body, ensure_ascii=False)
    if model == "echo" and asked.split("\n")[-1] in FAILING:
        model = asked.split("\n")[-1]
    match model:
        case "echo":
            return Script(f"You said: {asked}")
        case "slow":
            return Script(LONG, pause=0.06)
        case "fast":
            return Script(rounds(40), pause=0, size=60)
        case "steady":  # about sixty words a second, like a good graphics card
            return Script(rounds(20), pause=0.016, size=6)
        case "rich":
            return Script(RICH, pause=0.008, size=5)
        case "bursts":
            return Script(rounds(3), pause=0.5, size=180)
        case "thinking":
            return Script("The answer is 42.", thought="Let me think about this. Six times seven is 42. ", pause=0.01)
        case "waits":
            return Script("I had to load first.", wait=1.5)
        case "patient":
            return Script("I had to read a lot.", wait=5)
        case "tools":
            if answered:
                return Script(f"The tool said: {asked}")
            return Script("I will look that up. ", calls=[("look_up", json.dumps({"words": asked}))])
        case "boaster":  # says that it did something. Does it only when it is told that this isn't true
            told = "that isn't true yet" in json.dumps(messages)
            if told and not any(one["role"] == "tool" for one in messages) and "stubborn" not in json.dumps(messages):
                return Script(calls=[("tasks_create_task", json.dumps({"title": "Buy milk"}))])
            return Script("I've added it to your list.")
        case "doer":
            todo, done = orders_in(messages, orders)
            if done < len(todo):
                together = [todo[done]]
                while todo[done + len(together) - 1][2] and done + len(together) < len(todo):
                    together.append(todo[done + len(together)])
                return Script(
                    "One moment. " if not done else "", calls=[(name, values) for name, values, _ in together]
                )
            return Script(f"That is all. I was told: {asked}" if done else f"Nothing to do. You said: {asked}")
        case "speaks":  # says what it was given to say, one piece for each time it is asked again
            pieces = orders.split("\n---\n")
            piece = pieces[min(sum(one["role"] == "assistant" for one in messages), len(pieces) - 1)]
            return Script(piece.removeprefix("[wait]"), wait=5 if piece.startswith("[wait]") else 0)
        case "ponders":  # the same, but it only thinks the first piece
            pieces = orders.split("\n---\n")
            if any(one["role"] == "assistant" for one in messages):
                return Script(pieces[-1])
            return Script("", thought=pieces[0])
        case "plays":  # a whole scene for the screenshots: [{"say": text, "call": [name, values]}, ...]
            scene = json.loads(orders or "[]")
            own = [one for one in messages if not str(one.get("content") or "").startswith("[From the app")]
            step = sum(one["role"] == "assistant" for one in since_last_words(own))
            now = scene[min(step, len(scene) - 1)] if scene else {}
            calls = [(now["call"][0], json.dumps(now["call"][1], ensure_ascii=False))] if now.get("call") else []
            return Script(now.get("say", ""), calls=calls)
        case "suggests":  # whatever it reads, it wants to put into the main file
            if "that isn't true yet" in asked:
                return Script(orders if "stubborn" in orders else "The button adds it.")
            if answered:
                return Script(orders or "Shall I keep that?")
            line = asked.split("save this: ")[-1]
            return Script(calls=[("suggest_for_main_file", json.dumps({"line": line, "heading": "what i like"}))])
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


def _is_timed(body: dict[str, Any]) -> bool:
    """Whether to say how long it wrote, as llama.cpp and Ollama do."""
    return "How fast" in json.dumps(body["messages"])


NAMES = ["echo", "slow", "fast", "bursts", "thinking", "tools", "error-inside", "small"]
MANY = [f"maker-{number // 10}/model-{number}" for number in range(60)]


class FakeModels:
    def __init__(self) -> None:
        self.log: list[dict[str, Any]] = []
        self.loaded: dict[str, int] = {}  # what Ollama and LM Studio hold, and how much of a chat fits
        self.file_pace = 40_000_000  # bytes in a second
        self.orders = ""  # what the model "doer" does on its own idea
        self.title = ""  # what chats are called; nothing leaves them with their first words
        self.title_wait = 0.0  # seconds
        self.lmstudio_key = ""  # LM Studio lets nobody in without it, when it is set to do so

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/v1/models", self.models),
                Route("/v1/key", self.key),
                Route("/v1/chat/completions", self.openai, methods=["POST"]),
                Route("/v1/responses", self.responses, methods=["POST"]),
                Route("/v1/messages", self.anthropic, methods=["POST"]),
                Route("/v1beta/models", self.google_models),
                Route("/v1beta/openai/chat/completions", self.openai, methods=["POST"]),
                Route("/many/v1/models", self.many_models),
                Route("/many/v1/key", self.key),
                Route("/many/v1/chat/completions", self.openai, methods=["POST"]),
                Route("/api/version", lambda _: JSONResponse({"version": "0.99.0"})),
                Route("/api/tags", self.ollama_tags),
                Route("/api/show", self.ollama_show, methods=["POST"]),
                Route("/api/chat", self.ollama, methods=["POST"]),
                Route("/api/generate", self.ollama_generate, methods=["POST"]),
                Route("/api/v1/models", self.lmstudio_models),
                Route("/api/v1/models/load", self.lmstudio_load, methods=["POST"]),
                Route("/api/v1/models/unload", self.lmstudio_unload, methods=["POST"]),
                Route("/files/{path:path}", self.file),
                Route("/log", self.show_log),
                Route("/orders", self.give_orders, methods=["POST"]),
                Route("/lock", self.lock, methods=["POST"]),
            ]
        )

    # --- lists of models

    async def models(self, request: Request) -> Response:
        if refused := _refused(request):
            return refused
        if request.headers.get("x-api-key"):
            can = {"image_input": {"supported": True}, "thinking": {"types": {"adaptive": {"supported": True}}}}
            return JSONResponse(
                {
                    "data": [
                        {"type": "model", "id": name, "display_name": f"Claude {name}", "max_input_tokens": 200_000,
                         "max_tokens": 64_000, "capabilities": can}
                        for name in NAMES
                    ],
                    "has_more": False,
                }
            )  # fmt: skip
        names = [*NAMES, "gpt-6-thinking", "gpt-6-tools"]
        return JSONResponse({"object": "list", "data": [{"id": name, "object": "model"} for name in names]})

    async def many_models(self, _: Request) -> Response:
        """Like OpenRouter: open to everyone, and long."""
        some = {"supported_efforts": ["high", "medium", "low"], "mandatory": False}
        thinks = {"thinking": {"reasoning": some}, "tools": {"reasoning": {**some, "mandatory": True}}}
        return JSONResponse(
            {
                "data": [
                    {"id": name, "name": name.replace("/", ": ").replace("-", " ").title(), "context_length": 65_536,
                     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                     "top_provider": {"max_completion_tokens": 20_000}, **thinks.get(name, {})}
                    for name in ["echo", "slow", "thinking", "tools", *MANY]
                ]
            }
        )  # fmt: skip

    async def key(self, request: Request) -> Response:
        return _refused(request) or JSONResponse({"data": {"label": "test", "usage": 0}})

    async def google_models(self, request: Request) -> Response:
        if refused := _refused(request):
            return refused
        return JSONResponse(
            {
                "models": [
                    {"name": f"models/{name}", "displayName": f"Gemini {name}", "inputTokenLimit": 1_000_000,
                     "supportedGenerationMethods": ["generateContent"], "thinking": name in ("thinking", "tools")}
                    for name in NAMES
                ]
            }
        )  # fmt: skip

    # --- Ollama

    async def ollama_tags(self, _: Request) -> Response:
        cloud = {"name": "large-cloud", "remote_host": "https://ollama.com:443", "remote_model": "large"}
        return JSONResponse({"models": [*({"name": f"{name}:latest"} for name in NAMES), cloud]})

    async def ollama_show(self, request: Request) -> Response:
        name = (await request.json())["model"]
        can = ["completion", "tools", *(["thinking"] if name.startswith("thinking") else [])]
        return JSONResponse({"capabilities": can, "model_info": {"fake.context_length": 131_072}})

    async def ollama_generate(self, request: Request) -> Response:
        body = await request.json()
        if body.get("keep_alive") == 0:
            self.loaded.pop(body["model"], None)
        return JSONResponse({"model": body["model"], "done": True})

    async def ollama(self, request: Request) -> Response:
        body = await request.json()
        name = body["model"].removesuffix(":latest")
        entry, plan = self._plan(name, body, request)
        if plan.status != 200:
            return JSONResponse({"error": plan.error["message"]}, plan.status)
        self.loaded[body["model"]] = body.get("options", {}).get("num_ctx", 4096)

        def line(message: dict[str, Any], **more: Any) -> str:
            return (
                json.dumps({"model": name, "message": {"role": "assistant", "content": "", **message}, **more}) + "\n"
            )

        async def stream() -> AsyncIterator[str]:
            if body.get("think", True):
                async for piece in self._pieces(plan.thought, plan, entry):
                    yield line({"thinking": piece}, done=False)
            async for piece in self._pieces(plan.text, plan, entry):
                yield line({"content": piece}, done=False)
            for called, values in plan.calls:
                function = {"name": called, "arguments": json.loads(values)}
                yield line({"tool_calls": [{"function": function}]}, done=False)
            if plan.end == "error":
                yield json.dumps({"error": "The graphics card ran out of memory."}) + "\n"
            elif plan.end != "cut":
                time = {"eval_duration": 500_000_000} if _is_timed(body) else {}
                yield line({}, done=True, done_reason=plan.end, prompt_eval_count=100, eval_count=20, **time)
            entry["finished"] = True

        return StreamingResponse(self._watched(stream(), entry), media_type="application/x-ndjson")

    # --- LM Studio

    def _locked(self, request: Request) -> Response | None:
        if not self.lmstudio_key or request.headers.get("authorization") == f"Bearer {self.lmstudio_key}":
            return None
        return JSONResponse({"error": {"message": "Invalid API token", "code": "invalid_api_key"}}, 401)

    async def lmstudio_models(self, request: Request) -> Response:
        if locked := self._locked(request):
            return locked

        def about(name: str) -> dict[str, Any]:
            room = self.loaded.get(name)
            loaded = [{"id": name, "config": {"context_length": room}}] if room else []
            return {"type": "llm", "key": name, "display_name": name.title(), "max_context_length": 131_072,
                    "capabilities": {"vision": False}, "loaded_instances": loaded}  # fmt: skip

        return JSONResponse({"models": [*map(about, NAMES), {"type": "embedding", "key": "embed"}]})

    async def lmstudio_load(self, request: Request) -> Response:
        if locked := self._locked(request):
            return locked
        body = await request.json()
        self.loaded[body["model"]] = body["context_length"]
        return JSONResponse({"status": "loaded", "instance_id": body["model"]})

    async def lmstudio_unload(self, request: Request) -> Response:
        if locked := self._locked(request):
            return locked
        self.loaded.pop((await request.json())["instance_id"], None)
        return JSONResponse({})

    # --- files

    async def file(self, request: Request) -> Response:
        """Zeros, as many as wanted. It can go on in the middle."""
        start = int((request.headers.get("range") or "bytes=0-").removeprefix("bytes=").rstrip("-"))

        async def zeros() -> AsyncIterator[bytes]:
            while True:
                yield bytes(self.file_pace // 50)
                await asyncio.sleep(0.02)

        return StreamingResponse(zeros(), 206 if start else 200, media_type="application/octet-stream")

    # --- answers

    async def give_orders(self, request: Request) -> Response:
        self.orders = (await request.body()).decode()
        return Response()

    async def lock(self, request: Request) -> Response:
        self.lmstudio_key = (await request.body()).decode()
        return Response()

    async def show_log(self, _: Request) -> Response:
        return JSONResponse(self.log)

    def _plan(self, model: str, body: dict[str, Any], request: Request) -> tuple[dict[str, Any], Script]:
        entry = self._note(body, request)
        if NAMING in json.dumps([body.get("system"), body["messages"][0]]):
            self.log.remove(entry)  # these come on their own, so nobody counts on them
            return entry, Script(self.title, wait=self.title_wait)
        return entry, script(model, body, self.orders)

    async def responses(self, request: Request) -> Response:
        """OpenAI's newer language. Its models think and use tools only in this one."""
        if refused := _refused(request):
            return refused
        asked = await request.json()
        body = as_chat(asked)
        entry, plan = self._plan(asked["model"].removeprefix("gpt-6-").removeprefix("unverified-"), body, request)
        entry["asked"] = asked
        if complaint := not_like_that(asked):
            return JSONResponse({"error": {"message": complaint, "type": "invalid_request_error"}}, 400)
        if plan.status != 200:
            return JSONResponse({"error": plan.error}, plan.status, headers={"Retry-After": "7"})
        thinks = can_think(asked["model"])

        def event(kind: str, **data: Any) -> str:
            return f"event: {kind}\ndata: {json.dumps({'type': kind, **data})}\n\n"

        async def stream() -> AsyncIterator[str]:
            yield event("response.created", response={"id": "resp_1", "status": "in_progress", "output": []})
            at = 0
            if thinks:
                summary, thought = [], plan.thought or ("Let me look. " if plan.calls else "")
                if "summary" in asked.get("reasoning", {}):
                    for number, part in enumerate(filter(None, [thought, thought and "**Done**"])):
                        async for piece in self._pieces(part, plan, entry):
                            yield event("response.reasoning_summary_text.delta", summary_index=number, delta=piece)
                        summary.append({"type": "summary_text", "text": part})
                item = {"type": "reasoning", "id": "rs_1", "summary": summary, "encrypted_content": "c2VjcmV0"}
                yield event("response.output_item.done", output_index=at, item=item)
                at += 1
            if plan.text:
                async for piece in self._pieces(plan.text, plan, entry):
                    yield event("response.output_text.delta", output_index=at, delta=piece)
                content = [{"type": "output_text", "text": plan.text, "annotations": []}]
                item = {"type": "message", "id": "msg_1", "role": "assistant", "phase": "commentary", "content": content}
                yield event("response.output_item.done", output_index=at, item=item)
                at += 1
            for number, (name, values) in enumerate(plan.calls):
                call = {"type": "function_call", "id": f"fc_{number}", "call_id": f"call-{number}", "name": name}
                yield event("response.output_item.added", output_index=at, item={**call, "arguments": ""})
                for start in range(0, len(values), 7):
                    piece = values[start : start + 7]
                    yield event("response.function_call_arguments.delta", output_index=at, delta=piece)
                yield event("response.output_item.done", output_index=at, item={**call, "arguments": values})
                at += 1
            usage = {"input_tokens": 100, "output_tokens": 20}
            if plan.end == "garbage":
                yield 'data: {"type": \n\n'
            elif plan.end == "error":
                error = {"code": "server_error", "message": "The graphics card ran out of memory."}
                yield event("response.failed", response={"status": "failed", "error": error})
            elif plan.end == "length":
                why = {"reason": "max_output_tokens"}
                yield event("response.incomplete", response={"incomplete_details": why, "usage": usage})
            elif plan.end != "cut":
                yield event("response.completed", response={"status": "completed", "usage": usage})
            entry["finished"] = True

        return StreamingResponse(self._watched(stream(), entry), media_type="text/event-stream")

    def _note(self, body: dict[str, Any], request: Request) -> dict[str, Any]:
        entry = {"model": body["model"], "body": body, "pieces": 0, "left_early": False, "finished": False,
                 "key": request.headers.get("authorization") or request.headers.get("x-api-key")}  # fmt: skip
        self.log.append(entry)
        return entry

    async def openai(self, request: Request) -> Response:
        if refused := _refused(request):
            return refused
        body = await request.json()
        entry, plan = self._plan(body["model"], body, request)
        kind = {"v1beta": "google", "many": "openrouter"}.get(request.url.path.split("/")[1], "")
        kind = kind or ("deepseek" if body.get("thinking", {}).get("type") == "enabled" else "")
        if complaint := without_its_own(kind, body):
            return JSONResponse({"error": {"message": complaint}}, 400)
        if plan.status != 200:
            return JSONResponse({"error": plan.error}, plan.status, headers={"Retry-After": "7"})
        if kind == "google" and "extra_body" not in body:
            plan.thought = ""  # it thinks, but doesn't show it

        def event(delta: dict[str, Any], why: str | None = None) -> str:
            return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": why}]}) + "\n\n"

        async def stream() -> AsyncIterator[str]:
            yield event({"role": "assistant", "content": ""})
            thought = plan.thought or ("Let me look. " if kind and plan.calls else "")
            if kind == "google" and thought:
                async for piece in self._pieces(f"<thought>{thought}</thought>", plan, entry):
                    yield event({"content": piece, "extra_content": {"google": {"thought": True}}})
            elif kind == "openrouter" and thought:
                for text in (thought[:4], thought[4:]):
                    detail = {"type": "reasoning.text", "index": 0, "text": text, "format": "anthropic"}
                    yield event({"reasoning": text, "reasoning_details": [detail]})
                yield event({"reasoning_details": [{"type": "reasoning.text", "index": 0, "signature": "signed"}]})
                yield event({"reasoning_details": [DETAILS[1]]})
            else:
                async for piece in self._pieces(thought, plan, entry):
                    yield event({"reasoning_content": piece})
            async for piece in self._pieces(plan.text, plan, entry):
                yield event({"content": piece})
            for index, (name, values) in enumerate(plan.calls):
                if kind == "google":  # it counts strangely, and signs the first one
                    signed = {"extra_content": {"google": {"thought_signature": "signed-0"}}} if not index else {}
                    for place, part in ((1, values[:7]), (0, values[7:])):
                        function = {"name": name, "arguments": part}
                        yield event({"tool_calls": [{"index": place, "id": f"call-{index}", "type": "function",
                                                     "function": function, **signed}]})  # fmt: skip
                        signed = {}
                    continue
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
                usage: dict[str, float] = {"prompt_tokens": 100, "completion_tokens": 20}
                usage |= {"cost": 0.00125} if kind == "openrouter" else {}
                time = {"timings": {"predicted_n": 20, "predicted_ms": 500.0}} if _is_timed(body) else {}
                yield f"data: {json.dumps({'choices': [], 'usage': usage, **time})}\n\n"
                yield "data: [DONE]\n\n"
            entry["finished"] = True

        return StreamingResponse(self._watched(stream(), entry), media_type="text/event-stream")

    async def anthropic(self, request: Request) -> Response:
        if refused := _refused(request):
            return refused
        body = await request.json()
        entry, plan = self._plan(body["model"], body, request)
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
    from serving import serve

    serve(FakeModels().app(), 9100)
