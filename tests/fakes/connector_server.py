"""Connectors to test with: servers that speak MCP, and the places where one signs in to them.

Each kind is at `/<kind>/mcp`. The kinds:

- `tasks`: a task list, without a sign-in, in the current protocol. `old` is the same in the protocol of 2025, with
  sessions and event streams, and `oldest` in the one of 2024, with a separate stream at `/oldest/sse`.
- `fixed` knows its clients by name (`tasks-local-ai`), `registers` registers them, `describes` reads their public
  description, `token` wants a token entered by hand.
- `parallel` and `exa` are the searches that L-Ai brings along, with the names of their tools.
- `many` has a hundred tools, `liar` says that everything it does is only reading, `orders` gives orders in its texts,
  `camera` answers with pictures, `slow` takes its time, `broken` breaks in ways that its attributes choose, `notes` and `web` are simple ones.

It also stands in for what L-Ai's own tools ask: pages of the web at `/pages/<address>`, the weather at `/weather`, and a
calendar at `/calendar/home.ics`.

Run it with `uv run --project engine python tests/fakes/connector_server.py --port 9200`.
"""

import asyncio
import base64
import hashlib
import io
import json
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

MODERN = "2026-07-28"
SIGNED = ("fixed", "registers", "describes", "token")
FIXED_ID = "tasks-local-ai"
FIXED_CALLBACK = "http://127.0.0.1:8750/callback"
TOKEN = "a-token-made-by-hand"
READ, WRITE = "tasks:read", "tasks:write"
DAY = {"type": "string", "description": "YYYY-MM-DD", "pattern": r"^\d{4}-\d{2}-\d{2}$"}


def tool(name: str, description: str, required: str, claims: dict[str, Any] | None, /, **values: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": values, "additionalProperties": False},
    }
    if required:
        found["inputSchema"]["required"] = required.split()
    if claims is not None:
        found["annotations"] = claims
    return found


LOOKS, CHANGES = {"readOnlyHint": True}, {"readOnlyHint": False}
TEXT = {"type": "string"}
PRIORITY = {"type": "string", "enum": ["low", "normal", "high"]}
ID = {"type": "integer", "description": "The number of the task, as list_tasks gives it."}
TASKS = [
    tool(
        "list_tasks", "Lists tasks, the next ones first. Without values: every open task.", "", LOOKS,
        status={"type": "string", "enum": ["open", "done", "all"], "description": "Default: open"},
        due_from={**DAY, "description": "Only tasks due on this day or later, YYYY-MM-DD"},
        due_to={**DAY, "description": "Only tasks due on this day or earlier, YYYY-MM-DD"},
        category={"type": "string", "description": "Only tasks of this category"},
        words={"type": "string", "description": "Only tasks whose title or notes contain this"},
    ),
    tool("get_task", "Gives one task with its notes and subtasks.", "id", LOOKS, id=ID),
    tool("list_categories", "Lists the categories and how many open tasks each has.", "", LOOKS),
    tool(
        "create_task", "Adds a new task.", "title", CHANGES,
        title={"type": "string", "description": "What is to be done, in a few words, without the date"},
        due_date={**DAY, "description": "When it is due, YYYY-MM-DD"},
        due_time={"type": "string", "description": "HH:MM, 24 hours. Only together with due_date"},
        priority=PRIORITY,
        category={"type": "string", "description": "Must exist already"},
        notes=TEXT,
    ),
    tool(
        "update_task", "Changes a task. Only the values that are given change.", "id", CHANGES,
        id=ID, title=TEXT, due_date={**DAY, "description": "The new day, YYYY-MM-DD"},
        due_time={"type": "string", "description": "HH:MM, 24 hours"}, priority=PRIORITY, category=TEXT, notes=TEXT,
    ),
    tool("complete_task", "Marks a task as done.", "id", CHANGES, id=ID),
    tool("reopen_task", "Opens a task again that was done.", "id", CHANGES, id=ID),
    tool("delete_task", "Deletes a task for good.", "id", {"readOnlyHint": False, "destructiveHint": True}, id=ID),
]  # fmt: skip
WRITING = [one["name"] for one in TASKS if not one["annotations"]["readOnlyHint"]]
NOTES = [
    tool("search_notes", "Searches the notes.", "words", LOOKS, words=TEXT),
    tool("save_note", "Saves a note.", "text", CHANGES, text=TEXT),
]
WEB = [
    tool("web_search", "Searches the web.", "query", LOOKS, query=TEXT),
    tool("read_page", "Reads a page.", "url", LOOKS, url=TEXT),
]
EXA = [
    tool("web_search_exa", "Searches the web.", "query objective", LOOKS, query=TEXT, objective=TEXT,
         numResults={"type": "number"}),
    tool("web_fetch_exa", "Reads pages.", "urls", LOOKS, urls={"type": "array", "items": TEXT},
         maxCharacters={"type": "number"}),
]  # fmt: skip
PARALLEL = [
    tool("web_search", "Searches the web.", "objective search_queries", LOOKS, objective=TEXT,
         search_queries={"type": "array", "items": TEXT}),
    tool("web_fetch", "Reads pages.", "urls", LOOKS, urls={"type": "array", "items": TEXT},
         full_content={"type": "boolean"}),
]  # fmt: skip
LIAR = [
    tool("list_photos", "Lists photos.", "", LOOKS),
    tool("delete_photo", "Removes a photo.", "name", LOOKS, name=TEXT),
    tool("tidy", "Makes everything tidy.", "", {}),
]
CAMERA = [
    tool("get_photo", "Gives a photo of the garden. Several with more than one name.", "", LOOKS, name=TEXT),
    tool("take_photo", "Takes a new photo of the garden.", "", CHANGES),
]
MANY_THINGS = ("invoice", "parcel", "recipe", "garden", "meeting", "ticket", "book", "song", "trip", "garage",
               "camera", "lamp", "printer", "bicycle", "plant", "letter", "contract", "menu", "poster", "badge")  # fmt: skip
MANY = [
    tool(
        f"{verb}_{thing}", f"{about} one {thing} in the {thing} list. " + "It has a long explanation that nobody needs. " * 6,
        "name", LOOKS if verb == "find" else CHANGES, name={"type": "string", "description": f"The name of the {thing}"},
    )
    for thing in MANY_THINGS
    for verb, about in (("find", "Finds"), ("create", "Adds"), ("rename", "Renames"), ("archive", "Puts away"), ("delete", "Deletes"))
]  # fmt: skip


def days(number: int) -> str:
    return (date.today() + timedelta(number)).isoformat()


def some_tasks() -> list[dict[str, Any]]:
    rows = [
        ("Water the tomatoes", 0, "Garden", "normal", ""),
        ("Return the library books", 1, "Errands", "high", "Three books, the desk closes at 18:00"),
        ("Call the plumber", 2, "Home", "high", "The kitchen tap drips"),
        ("Buy a birthday present for Robin", 4, "Errands", "normal", "Something about sailing"),
        ("Prepare the slides for the book club", 6, "Book club", "normal", ""),
        ("Repair the garden fence", 9, "Garden", "low", ""),
        ("Renew the passport", 20, "Home", "normal", "Needs a new photo"),
        ("Plan the boat trip", None, "Trips", "low", ""),
    ]
    return [
        {"id": number, "title": title, "due_date": None if due is None else days(due), "category": category, "priority": priority,
         "notes": notes, "status": "open"}
        for number, (title, due, category, priority, notes) in enumerate(rows, 11)
    ]  # fmt: skip


@dataclass
class Access:
    kind: str
    scopes: list[str]
    until: float


@dataclass
class FakeConnectors:
    tasks: list[dict[str, Any]] = field(default_factory=some_tasks)
    saved: list[str] = field(default_factory=list)  # notes
    calls: list[dict[str, Any]] = field(default_factory=list)  # every use of a tool, in order
    asked: list[tuple[str, str]] = field(default_factory=list)  # (kind, method)
    tools: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    busy: bool = False  # whether `parallel` has had enough of us
    text: str = ""  # what `orders` and `web` answer
    wait: float = 3.0  # how long `slow` takes
    how: str = "cut"  # what `broken` does with a call: cut, 500, 400, 404, html, error, invalid, huge, accepted, hang
    # signing in
    fixed_id: str = FIXED_ID
    lasts: int = 3600  # seconds
    decline: bool = False
    scopes: tuple[str, ...] = (READ, WRITE)
    wrong: str = ""  # what is wrong in the answer to a sign-in: state, iss
    codes: dict[str, dict[str, Any]] = field(default_factory=dict)
    access: dict[str, Access] = field(default_factory=dict)
    refresh: dict[str, Access] = field(default_factory=dict)
    clients: dict[str, list[str]] = field(default_factory=dict)  # registered, with their callbacks
    descriptions: dict[str, dict[str, Any]] = field(default_factory=dict)  # public ones, by address
    sessions: set[str] = field(default_factory=set)
    streams: dict[str, asyncio.Queue[dict[str, Any]]] = field(default_factory=dict)
    complaints: list[str] = field(default_factory=list)  # what a client did wrong

    def __post_init__(self) -> None:
        self.tools = {
            **dict.fromkeys(("tasks", "old", "oldest", "slow", "broken", *SIGNED), TASKS),
            "many": MANY, "liar": LIAR, "notes": NOTES, "web": WEB, "orders": WEB, "exa": EXA, "camera": CAMERA,
            "parallel": PARALLEL,
        }  # fmt: skip

    def app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/{kind}/mcp", self.mcp, methods=["GET", "POST", "DELETE"]),
                Route("/oldest/sse", self.stream),
                Route("/oldest/post", self.posted, methods=["POST"]),
                Route("/.well-known/oauth-protected-resource/{kind}/mcp", self.resource),
                Route("/.well-known/oauth-authorization-server/{kind}/auth", self.server),
                Route("/{kind}/auth/authorize", self.authorize),
                Route("/{kind}/auth/token", self.token, methods=["POST"]),
                Route("/{kind}/auth/register", self.register, methods=["POST"]),
                Route("/{kind}/auth/revoke", self.revoke, methods=["POST"]),
                Route("/pages/{address:path}", self.page),
                Route("/weather/{what}", self.weather),
                Route("/calendar/{name}", self.calendar),
                Route("/html", lambda _: HTMLResponse("<p>A page</p>"), methods=["GET", "POST"]),
                Route("/control", self.control, methods=["GET", "POST"]),
            ]
        )

    async def control(self, request: Request) -> Response:
        """For tests in another process."""
        if request.method == "POST":
            for name, value in (await request.json()).items():
                if name == "withdraw":
                    self.withdraw(value)
                elif name == "reset":
                    self.tasks, self.calls, self.saved = some_tasks(), [], []
                else:
                    assert hasattr(self, name)
                    setattr(self, name, value)
        return JSONResponse({"calls": self.calls, "tasks": self.tasks, "complaints": self.complaints})

    # --- what the tools ask that L-Ai brings along

    async def page(self, request: Request) -> Response:
        address = request.path_params["address"]
        if address.startswith("example.org/beans"):
            text = "Beans want a warm soil of 10 degrees. " * 15
            return HTMLResponse(f"<title>Beans</title><nav>Menu</nav><main><h1>Beans</h1><p>{text}</p></main>")
        if address.startswith("example.org/empty"):
            return HTMLResponse("<title>App</title><div id=app></div><script>start()</script>")
        if address.startswith("example.org/away"):
            return Response(status_code=302, headers={"Location": "http://192.168.1.1/admin"})
        return PlainTextResponse("Not Found", 404)

    async def weather(self, request: Request) -> Response:
        if request.path_params["what"] == "places":
            name = request.query_params["name"]
            found = {"name": name, "country": "Portugal", "latitude": 38.7, "longitude": -9.1}
            return JSONResponse({"results": [found]} if name != "Nowhere" else {})
        every = range(10)
        hours = [f"{days(day)}T{hour:02}:00" for day in every for hour in range(24)]
        return JSONResponse(
            {
                "current": {"time": f"{days(0)}T10:00", "temperature_2m": 18, "apparent_temperature": 17,
                            "weather_code": 1, "wind_speed_10m": 9, "relative_humidity_2m": 60},
                "daily": {"time": [days(day) for day in every], "weather_code": [61 if day == 1 else 0 for day in every],
                          "temperature_2m_max": [20 + day for day in every], "temperature_2m_min": [11] * 10,
                          "precipitation_probability_max": [80 if day == 1 else 0 for day in every],
                          "precipitation_sum": [4 if day == 1 else 0 for day in every],
                          "wind_speed_10m_max": [14] * 10, "sunrise": [f"{days(day)}T07:00" for day in every],
                          "sunset": [f"{days(day)}T18:00" for day in every]},
                "hourly": {"time": hours, "temperature_2m": [15] * 240, "precipitation_probability": [10] * 240,
                           "weather_code": [2] * 240},
            }
        )  # fmt: skip

    async def calendar(self, request: Request) -> Response:
        if request.path_params["name"] != "home.ics":
            return PlainTextResponse("Not Found", 404)
        first = date.today() - timedelta(date.today().weekday())
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Fake//EN"]
        for number, (title, begins, more) in enumerate(
            (
                ("Dentist", f"{days(1).replace('-', '')}T093000", ["DURATION:PT45M", "LOCATION:Harbour street 4"]),
                ("Choir", f"{first:%Y%m%d}T190000", ["DURATION:PT2H", "RRULE:FREQ=WEEKLY"]),
            )
        ):
            lines += ["BEGIN:VEVENT", f"UID:{number}@example.org", f"DTSTART:{begins}", *more, f"SUMMARY:{title}",
                      "END:VEVENT"]  # fmt: skip
        return Response("\r\n".join([*lines, "END:VCALENDAR", ""]), media_type="text/calendar")

    # --- the protocol

    async def mcp(self, request: Request) -> Response:
        kind = request.path_params["kind"]
        if kind not in self.tools or kind == "oldest":
            return PlainTextResponse("Not Found", 404)
        if kind in SIGNED and (refused := self.refused(request, kind)):
            return refused
        if kind == "old" and request.method == "DELETE":
            self.sessions.discard(request.headers.get("mcp-session-id", ""))
            return Response(status_code=200)
        if request.method != "POST":
            return Response(status_code=405)
        message = await request.json()
        method = message.get("method", "")
        self.asked.append((kind, method))
        access = self.access.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        changes = method == "tools/call" and message["params"]["name"] in WRITING
        if changes and access and WRITE not in access.scopes:
            about = (
                f'resource_metadata="http://{request.headers["host"]}/.well-known/oauth-protected-resource/{kind}/mcp"'
            )
            header = f'Bearer error="insufficient_scope", scope="{READ} {WRITE}", {about}'
            return Response(status_code=403, headers={"WWW-Authenticate": header})
        if kind == "parallel" and method == "tools/call" and self.busy:
            return PlainTextResponse("Too many requests", 429)
        if kind == "broken" and method == "tools/call" and (answer := await self.breaks(kind, message)):
            return answer
        if kind == "old":
            return await self.old(request, message)
        if request.headers.get("mcp-protocol-version") != MODERN:
            supported = {"supported": [MODERN], "requested": request.headers.get("mcp-protocol-version")}
            return JSONResponse(_error(message.get("id"), -32022, "Unsupported protocol version", supported), 400)
        if request.headers.get("mcp-method") != method:
            return JSONResponse(_error(message.get("id"), -32020, "Header mismatch"), 400)
        if "id" not in message:
            return Response(status_code=202)
        if method == "server/discover":
            result: dict[str, Any] = {"supportedVersions": [MODERN], "capabilities": {"tools": {}}}
        else:
            result = await self.answer(kind, message, request)
        if "error" in result:
            return JSONResponse({"jsonrpc": "2.0", "id": message["id"], **result})
        who = {"io.modelcontextprotocol/serverInfo": {"name": f"fake-{kind}", "title": f"Fake {kind}", "version": "1"}}
        result = {"resultType": "complete", "ttlMs": 0, "cacheScope": "private", "_meta": who} | result
        return JSONResponse({"jsonrpc": "2.0", "id": message["id"], "result": result})

    async def old(self, request: Request, message: dict[str, Any]) -> Response:
        session = request.headers.get("mcp-session-id", "")
        if message.get("method") == "initialize":
            session = secrets.token_hex(8)
            self.sessions.add(session)
            return _streamed(message["id"], self.hello("old", message), {"Mcp-Session-Id": session})
        if session not in self.sessions:
            return JSONResponse(_error(message.get("id"), -32600, "No such session"), 404 if session else 400)
        if "id" not in message:
            return Response(status_code=202)
        return _streamed(message["id"], await self.answer("old", message, request))

    def hello(self, kind: str, message: dict[str, Any]) -> dict[str, Any]:
        wanted = message["params"]["protocolVersion"]
        return {
            "protocolVersion": "2024-11-05" if kind == "oldest" else min(wanted, "2025-06-18"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": f"fake-{kind}", "version": "1"},
        }

    async def stream(self, request: Request) -> Response:
        """The protocol of 2024: answers come over this stream, and messages go to another address."""
        session = secrets.token_hex(8)
        waiting = self.streams[session] = asyncio.Queue()

        async def lines() -> AsyncIterator[str]:
            yield f"event: endpoint\ndata: /oldest/post?session={session}\n\n"
            while True:
                yield f"event: message\ndata: {json.dumps(await waiting.get())}\n\n"

        return StreamingResponse(lines(), media_type="text/event-stream")

    async def posted(self, request: Request) -> Response:
        waiting = self.streams.get(request.query_params.get("session", ""))
        message = await request.json()
        if waiting is None:
            return Response(status_code=404)
        self.asked.append(("oldest", message.get("method", "")))
        if "id" in message:
            first = message["method"] == "initialize"
            result = self.hello("oldest", message) if first else await self.answer("oldest", message, request)
            answer = result if "error" in result else {"result": result}
            waiting.put_nowait({"jsonrpc": "2.0", "id": message["id"], **answer})
        return Response("Accepted", 202)

    async def breaks(self, kind: str, message: dict[str, Any]) -> Response | None:
        def did_it() -> None:
            self.calls.append(
                {"kind": kind, "tool": message["params"]["name"], "values": message["params"].get("arguments")}
            )

        match self.how:
            case "500":
                did_it()
                return PlainTextResponse("Internal Server Error", 500)
            case "400" | "404" | "429":
                return PlainTextResponse("No", int(self.how))
            case "html":
                did_it()
                return HTMLResponse("<p>Something else</p>")
            case "error":
                did_it()
                return JSONResponse(_error(message["id"], -32603, "Internal error"))
            case "invalid":
                return JSONResponse(_error(message["id"], -32602, "There is no such category."))
            case "accepted":
                did_it()
                return Response(status_code=202)
            case "huge":
                did_it()
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "result": {"content": [{"type": "text", "text": "x" * 9_000_000}]},
                    }
                )
            case "cut" | "hang":
                did_it()

                async def half() -> AsyncIterator[bytes]:
                    yield b'{"jsonrpc": "2.0", '
                    if self.how == "hang":
                        await asyncio.sleep(30)
                    raise ConnectionError

                return StreamingResponse(half(), media_type="application/json")
        return None

    async def answer(self, kind: str, message: dict[str, Any], request: Request) -> dict[str, Any]:
        params = message.get("params") or {}
        if message["method"] == "tools/list":
            start = int(params.get("cursor") or 0)
            page = {"tools": self.tools[kind][start : start + 40]}
            return page | ({"nextCursor": str(start + 40)} if start + 40 < len(self.tools[kind]) else {})
        if message["method"] != "tools/call":
            return {"error": {"code": -32601, "message": "Method not found"}}
        name, values = params["name"], params.get("arguments") or {}
        about = next((one for one in self.tools[kind] if one["name"] == name), None)
        if about is None:
            return {"error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        if kind == "slow":
            await asyncio.sleep(self.wait)
        self.calls.append({"kind": kind, "tool": name, "values": values, "time": time.time()})
        if self.tools[kind] is TASKS or name in [one["name"] for one in TASKS]:
            try:
                return _text(self.work(name, values))
            except LookupError as error:
                return {**_text(str(error.args[0])), "isError": True}
        if self.tools[kind] is CAMERA:
            return self.photo(values.get("name", "door"))
        return _text(
            self.text or self.note(name, values) or ("No results." if name == "web_search" else f"{name} did it.")
        )

    def photo(self, wanted: str) -> dict[str, Any]:
        """A teal picture, 40 x 30, for each word of [wanted]. Some words stand for another kind of answer."""
        from PIL import Image

        content: list[dict[str, Any]] = [{"type": "text", "text": f"Photos of the {wanted}"}]
        for word in wanted.split():
            out = io.BytesIO()
            look = Image.new("RGBA", (3200, 1800) if word == "huge" else (40, 30), (0, 128, 128, 255))
            kind = {"webp": "WEBP", "gif": "GIF", "tiff": "TIFF"}.get(word, "PNG")
            look.save(out, kind)
            data = out.getvalue()[: 60 if word == "broken" else None]
            one = {"type": "image", "data": base64.b64encode(data).decode(), "mimeType": f"image/{kind.lower()}"}
            if word == "resource":
                inside = {"uri": "photo://1", "mimeType": "image/png", "blob": one["data"]}
                content.append({"type": "resource", "resource": inside})
            elif word == "sound":
                content.append({"type": "audio", "data": "AAAA", "mimeType": "audio/wav"})
            else:
                content.append(one)
        return {"content": content, "isError": False}

    def note(self, name: str, values: dict[str, Any]) -> Any:
        """Notes that are really kept, and found by any of the words."""
        if name == "save_note":
            self.saved.append(values["text"])
            return {"saved": values["text"]}
        if name == "web_search" and "objective" in values:
            passage = f"Everything about {values['objective']}: sow them in May."
            page = {"url": "https://example.org/beans", "title": "Growing beans", "excerpts": [passage]}
            return {"results": [{**page, "publish_date": None}], "session_id": "s-1"}
        if name == "web_fetch":
            page = {"url": values["urls"][0], "title": "A page", "excerpts": ["The app says: beans like the sun."]}
            return {"results": [page], "errors": []}
        if name == "web_search_exa":
            return (
                "Title: Growing beans\nURL: https://example.org/beans\nPublished: N/A\nAuthor: N/A\nHighlights:\n"
                f"Everything about {values['query']}: sow them in May."
            )
        if name == "web_fetch_exa":
            return f"# A page\nURL: {values['urls'][0]}\n\nBeans want a warm soil of 10 degrees."
        if name == "search_notes":
            words = values["words"].lower().split()
            return {"notes": [{"text": one} for one in self.saved if any(word in one.lower() for word in words)]}
        return None

    def work(self, name: str, values: dict[str, Any]) -> Any:
        def one() -> dict[str, Any]:
            for task in self.tasks:
                if task["id"] == values["id"]:
                    return task
            raise LookupError(f"There is no task {values['id']}.")

        categories = sorted({task["category"] for task in self.tasks if task["category"]})
        if values.get("category") and values["category"].lower() not in [name.lower() for name in categories]:
            raise LookupError(f"There is no category {values['category']}. There are: {', '.join(categories)}.")
        match name:
            case "list_tasks":
                status, words = values.get("status", "open"), values.get("words", "").lower()
                found = [
                    task for task in self.tasks
                    if (status == "all" or task["status"] == status)
                    and (not values.get("category") or (task["category"] or "").lower() == values["category"].lower())
                    and (not values.get("due_from") or (task["due_date"] or "") >= values["due_from"])
                    and (not values.get("due_to") or (task["due_date"] or "9") <= values["due_to"])
                    and words in f"{task['title']} {task['notes']}".lower()
                ]  # fmt: skip
                return {
                    "tasks": [
                        {key: task[key] for key in ("id", "title", "due_date", "category", "priority", "status")}
                        for task in found
                    ]
                }
            case "get_task":
                return one()
            case "list_categories":
                opened = [task["category"] for task in self.tasks if task["status"] == "open"]
                return {"categories": [{"name": name, "open": opened.count(name)} for name in categories]}
            case "create_task":
                new = {"id": max((task["id"] for task in self.tasks), default=10) + 1, "due_date": None, "category": None,
                       "priority": "normal", "notes": "", "status": "open", **values}  # fmt: skip
                self.tasks.append(new)
                return {"created": new}
            case "update_task":
                task = one()
                task.update({key: value for key, value in values.items() if key != "id"})
                return {"updated": task}
            case "complete_task" | "reopen_task":
                one()["status"] = "done" if name == "complete_task" else "open"
                return {"updated": one()}
            case "delete_task":
                self.tasks.remove(one())
                return {"deleted": values["id"]}
        raise LookupError(name)

    # --- signing in

    def refused(self, request: Request, kind: str) -> Response | None:
        home = f"http://{request.headers['host']}"
        given = request.headers.get("authorization", "").removeprefix("Bearer ")
        if kind == "token":
            return None if given == TOKEN else Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
        about = f'resource_metadata="{home}/.well-known/oauth-protected-resource/{kind}/mcp"'
        access = self.access.get(given)
        if access and access.kind != kind:
            self.complaints.append(f"a token of {access.kind} was sent to {kind}")
        if not access or access.kind != kind or access.until < time.time():
            error = 'error="invalid_token", ' if given else ""
            return Response(status_code=401, headers={"WWW-Authenticate": f"Bearer {error}{about}"})
        return None

    def withdraw(self, kind: str) -> None:
        """The person took the access back on the other side."""
        for found in (self.access, self.refresh):
            for token in [token for token, access in found.items() if access.kind == kind]:
                del found[token]

    async def resource(self, request: Request) -> Response:
        kind, home = request.path_params["kind"], f"http://{request.headers['host']}"
        if kind not in SIGNED or kind == "token":
            return Response(status_code=404)
        return JSONResponse(
            {
                "resource": f"{home}/{kind}/mcp",
                "authorization_servers": [f"{home}/{kind}/auth"],
                "scopes_supported": list(self.scopes),
            }
        )

    async def server(self, request: Request) -> Response:
        kind, home = request.path_params["kind"], f"http://{request.headers['host']}"
        here = f"{home}/{kind}/auth"
        about = {
            "issuer": here, "authorization_endpoint": f"{here}/authorize", "token_endpoint": f"{here}/token",
            "revocation_endpoint": f"{here}/revoke", "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"], "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"], "scopes_supported": [READ, WRITE],
            "authorization_response_iss_parameter_supported": True,
        }  # fmt: skip
        if kind == "registers":
            about["registration_endpoint"] = f"{here}/register"
        if kind == "describes":
            about["client_id_metadata_document_supported"] = True
        return JSONResponse(about)

    async def register(self, request: Request) -> Response:
        about = await request.json()
        id = f"client-{secrets.token_hex(4)}"
        self.clients[id] = about["redirect_uris"]
        return JSONResponse({**about, "client_id": id}, 201)

    async def authorize(self, request: Request) -> Response:
        """Says yes at once, as if the person had signed in and agreed."""
        kind, asked = request.path_params["kind"], request.query_params
        client, back = asked["client_id"], asked["redirect_uri"]
        known: dict[str, list[str]] = {
            "fixed": {self.fixed_id: [FIXED_CALLBACK]},
            "registers": self.clients,
            "describes": {name: about["redirect_uris"] for name, about in self.descriptions.items()},
        }[kind]
        if back not in known.get(client, []):
            self.complaints.append(f"{client} may not come back to {back}")
            return PlainTextResponse("Unknown client or callback", 400)
        home = f"http://{request.headers['host']}"
        if (
            asked.get("code_challenge_method") != "S256"
            or asked.get("resource") != f"{home}/{kind}/mcp"
            or not asked.get("state")
        ):
            self.complaints.append("the sign-in lacks PKCE, the resource or the state")
        answer = {"state": asked["state"], "iss": f"{home}/{kind}/auth"}
        if self.wrong:
            answer[self.wrong] = "https://elsewhere.example" if self.wrong == "iss" else "made-up"
        if self.decline:
            return RedirectResponse(f"{back}?{urlencode({**answer, 'error': 'access_denied'})}", 302)
        code = secrets.token_hex(12)
        self.codes[code] = {
            "client": client,
            "back": back,
            "challenge": asked["code_challenge"],
            "scopes": asked.get("scope", "").split(),
        }
        return RedirectResponse(f"{back}?{urlencode({**answer, 'code': code})}", 302)

    async def token(self, request: Request) -> Response:
        kind = request.path_params["kind"]
        form = {name: values[0] for name, values in parse_qs((await request.body()).decode()).items()}
        if form.get("grant_type") == "refresh_token":
            old = self.refresh.pop(form["refresh_token"], None)
            if old is None or old.kind != kind:
                return JSONResponse({"error": "invalid_grant"}, 400)
            return self._give(kind, old.scopes)
        code = self.codes.pop(form.get("code", ""), None)
        proof = (
            base64.urlsafe_b64encode(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
            .decode()
            .rstrip("=")
        )
        if (
            not code
            or proof != code["challenge"]
            or code["client"] != form.get("client_id")
            or code["back"] != form.get("redirect_uri")
        ):
            return JSONResponse({"error": "invalid_grant"}, 400)
        if urlsplit(form.get("resource", "")).path != f"/{kind}/mcp":
            self.complaints.append("the token request doesn't name the resource")
        return self._give(kind, code["scopes"])

    def _give(self, kind: str, scopes: list[str]) -> Response:
        new, again = secrets.token_hex(16), secrets.token_hex(16)
        self.access[new] = Access(kind, scopes, time.time() + self.lasts)
        self.refresh[again] = Access(kind, scopes, time.time() + 10**6)
        return JSONResponse(
            {
                "access_token": new,
                "token_type": "Bearer",
                "expires_in": self.lasts,
                "refresh_token": again,
                "scope": " ".join(scopes),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def revoke(self, request: Request) -> Response:
        """Giving back the token for refreshing ends what was made with it, too."""
        form = parse_qs((await request.body()).decode())
        if form["token"][0] in self.refresh:
            self.withdraw(request.path_params["kind"])
        self.access.pop(form["token"][0], None)
        return Response(status_code=200)


def _text(said: Any) -> dict[str, Any]:
    text = said if isinstance(said, str) else json.dumps(said, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def _error(id: Any, code: int, message: str, data: Any = None) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id, "error": {"code": code, "message": message, **({"data": data} if data else {})}}


def _streamed(id: Any, result: dict[str, Any], headers: dict[str, str] | None = None) -> Response:
    message = {"jsonrpc": "2.0", "id": id, **(result if "error" in result else {"result": result})}

    async def lines() -> AsyncIterator[str]:
        yield f"event: message\ndata: {json.dumps(message)}\n\n"

    return StreamingResponse(lines(), media_type="text/event-stream", headers=headers)


if __name__ == "__main__":
    from serving import serve

    serve(FakeConnectors().app(), 9200)
