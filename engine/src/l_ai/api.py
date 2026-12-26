"""What the page can ask the engine for."""

import json
import sqlite3
import time
from collections.abc import Awaitable, Callable
from typing import Any

from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from . import __version__
from .ahead import TooMuch
from .chats import LONGEST, MOST_FILES, MOST_QUOTES, TEMPORARY, Chats, NotFound
from .connectors import CantConnect, Connectors
from .desktop import Desktop
from .files import CantRead
from .hub import Hub
from .mainfile import MainFile
from .models import ModelProblem
from .projects import Projects
from .providers import places
from .remote import Remote
from .replies import Busy, NoModel, Replies
from .settings import NotAChoice, Settings
from .sources import CantAdd, Sources
from .store import full
from .vault import NoKeyring
from .window import CantLookIn, Window

THIS_COMPUTER = {  # settings that are about the computer L-Ai runs on
    "models_folder", "keys_in_file", "shortcut", "keep_running", "start_with_system", "look_for_updates",
    "zoom", "backup_folder", "weekly_backups",
}  # fmt: skip
LONGEST_QUOTE = 8000  # letters, also for what is said about it
Handler = Callable[[Request], Awaitable[Response]]


class Refused(Exception):
    """A request that can't be carried out. The page has the words for [code]."""

    def __init__(self, code: str, status: int = 400, facts: dict[str, Any] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.facts = facts


async def body(request: Request) -> dict[str, Any]:
    size = 0
    parts = []
    async for part in request.stream():
        size += len(part)
        if size > 4 * LONGEST + 100_000:
            raise Refused("too_big", 413)
        parts.append(part)
    try:
        found = json.loads(b"".join(parts) or b"{}")
    except ValueError as error:
        raise Refused("not_understood") from error
    if not isinstance(found, dict):
        raise Refused("not_understood")
    return found


def words(values: dict[str, Any], name: str, most: int = 200) -> str:
    """A text that has to be there."""
    value = values.get(name)
    if not isinstance(value, str) or not value.strip():
        raise Refused("not_understood")
    if len(value) > most:
        raise Refused("too_long", 413)
    return value


def maybe(values: dict[str, Any], name: str) -> str | None:
    return words(values, name) if values.get(name) is not None else None


def said(values: dict[str, Any]) -> tuple[str, list[str]]:
    """The text and the files of a new message. One of them is enough."""
    files = values.get("files") or []
    if not isinstance(files, list) or len(files) > MOST_FILES or not all(isinstance(one, str) for one in files):
        raise Refused("not_understood")
    if not values.get("text") and (files or any(one["about"] for one in quoted(values))):
        return "", files
    return words(values, "text", LONGEST), files


def quoted(values: dict[str, Any]) -> list[dict[str, str]]:
    """The passages that a new message answers to: which message each is from, its words, and what is said about it."""
    quotes = values.get("quotes") or []
    if not isinstance(quotes, list) or len(quotes) > MOST_QUOTES or not all(isinstance(one, dict) for one in quotes):
        raise Refused("not_understood")
    return [
        {
            "message": words(one, "message"),
            "text": words(one, "text", LONGEST_QUOTE).strip(),
            "about": words(one, "about", LONGEST_QUOTE).strip() if one.get("about") else "",
        }
        for one in quotes
    ]


def yes_no_or_nothing(values: dict[str, Any], name: str) -> bool | None:
    value = values.get(name)
    if value is not None and not isinstance(value, bool):
        raise Refused("not_understood")
    return value


def yes_or_no(values: dict[str, Any], name: str) -> bool:
    if not isinstance(values.get(name), bool):
        raise Refused("not_understood")
    return bool(values[name])


def from_afar(request: Request) -> bool:
    """Whether this comes from another device of the person."""
    return bool(request.scope.get("from_afar"))


def only_here(request: Request) -> None:
    """Keys, connectors, folders and the program itself are a matter of the computer they are on."""
    if from_afar(request):
        raise Refused("only_there", 403)


def route(path: str, handler: Handler, method: str = "GET", here: bool = False) -> Route:
    """[here]: it works only at the computer itself, not from another device."""

    async def checked(request: Request) -> Response:
        if here:
            only_here(request)
        return await handler(request)

    return Route(f"/api{path}", _answers(checked), methods=[method])


class Api:
    def __init__(
        self,
        hub: Hub,
        settings: Settings,
        chats: Chats,
        replies: Replies,
        sources: Sources,
        main: MainFile,
        projects: Projects,
        connectors: Connectors,
        scheduled: Callable[[], list[dict[str, Any]]],
        desktop: Desktop,
        remote: Remote,
        window: Window,
    ) -> None:
        self.hub = hub
        self.settings = settings
        self.chats = chats
        self.replies = replies
        self.sources = sources
        self.main = main
        self.projects = projects
        self.connectors = connectors
        self.scheduled = scheduled
        self.desktop = desktop
        self.remote = remote
        self.window = window
        self.backups: Any = None  # set when everything is there
        self.imports: Any = None
        self.speech: Any = None  # as well
        self.voice: Any = None
        self.deleted: Any = None
        self.report: Any = None
        self.prompts: Any = None
        self.devices: Any = None

    def routes(self) -> list[Route]:
        return [
            route("/state", self.state),
            route("/events", self.events),
            route("/settings", self.change_settings, "PATCH"),
            route("/desktop", self.on_desktop, "POST", here=True),
            route("/remote", self.on_remote, "POST", here=True),
            route("/window", self.on_window, "POST", here=True),
            route("/window/search", self.search_window, "POST", here=True),
            route("/damaged/seen", self.damaged_seen, "POST", here=True),
            route("/chats", self.new_chat, "POST"),
            route("/chats/several", self.change_several, "POST"),
            route("/chats/{chat}", self.open_chat),
            route("/chats/{chat}", self.change_chat, "PATCH"),
            route("/chats/{chat}", self.delete_chat, "DELETE"),
            route("/chats/{chat}/restore", self.restore_chat, "POST"),
            route("/deleted", self.all_deleted),
            route("/deleted", self.forget_deleted, "DELETE"),
            route("/deleted/{id}", self.forget_deleted, "DELETE"),
            route("/report", self.tell_report),
            route("/chats/{chat}/messages", self.send, "POST"),
            route("/chats/{chat}/ahead", self.send_ahead, "POST"),
            route("/chats/{chat}/ahead", self.take_back, "DELETE"),
            route("/chats/{chat}/stop", self.stop, "POST"),
            route("/messages/{message}/edit", self.edit, "POST"),
            route("/messages/{message}/retry", self.retry, "POST"),
            route("/messages/{message}/show", self.show, "POST"),
        ]

    async def state(self, request: Request) -> Response:
        return JSONResponse(
            {
                "version": __version__,
                "here": not from_afar(request),
                "settings": self.settings.all(),
                "chats": self.chats.briefs(),
                "projects": self.projects.all(),
                "main": self.main.as_data(),
                "prompts": self.prompts.all(),
                "sources": self.sources.as_data(),
                "connectors": self.connectors.all(),
                "scheduled": self.scheduled(),
                "reminders": self.connectors.own.reminders.all() if self.connectors.own else [],
                "desktop": self.desktop.as_data(),
                "remote": self.remote.as_data(),
                "devices": self.devices.as_data(),
                "window": self.window.as_data(),
                "backup": self.backups.as_data() if self.backups and not from_afar(request) else None,
                "importing": self.imports.going if self.imports and not from_afar(request) else None,
                "damaged": None if from_afar(request) else self.chats.store.setting("damaged"),
                "places": places(),
                "speech": self.speech.as_data(),
                "voice": self.voice.as_data(),
                "local": self.sources.server.as_data(),
                "downloads": [one.as_data() for one in self.sources.downloads.all.values()],
                "now": self.hub.now,
            }
        )

    async def tell_report(self, _: Request) -> Response:
        return JSONResponse({"text": await self.report.text()})

    async def damaged_seen(self, _: Request) -> Response:
        """The person read that their data couldn't be read."""
        self.chats.store.set("damaged", None)
        return JSONResponse({})

    async def events(self, request: Request) -> Response:
        last = request.headers.get("last-event-id") or request.query_params.get("after", "")
        return StreamingResponse(
            self.hub.listen(last), media_type="text/event-stream", headers={"Cache-Control": "no-store"}
        )

    async def change_settings(self, request: Request) -> Response:
        values = await body(request)
        if THIS_COMPUTER & values.keys():
            only_here(request)
        self.settings.change(values)
        if {"graphics", "room"} & values.keys():
            await self.sources.server.start_again()
        if "rest_after" in values:
            self.sources.server.rest_later()
        if "language" in values:
            self.hub.tell("scheduled", scheduled=self.scheduled())  # the ready messages speak it too
            if self.connectors.own:
                self.connectors.own.prepare()  # and the names of its own tools
                self.connectors.tell()
        return JSONResponse({})

    async def on_desktop(self, request: Request) -> Response:
        """Something that only the desktop app can do."""
        match await body(request):
            case {"do": "seen"}:
                self.desktop.seen()
            case {"do": "quit" | "hide" | "look" | "install" as what}:
                self.desktop.do(what)
            case {"do": "open", "to": str(to)} if to.startswith("#/") and len(to) < 200:
                self.desktop.do("open", to=to)
            case {"do": "size", "height": int(height)} if 0 < height < 5000:
                self.desktop.do("size", height=height)
            case _:
                raise Refused("not_understood")
        return JSONResponse({})

    async def on_remote(self, request: Request) -> Response:
        """Opening L-Ai to the person's other devices, step by step."""
        what = (await body(request)).get("do")
        if what not in ("look", "sign_in", "connect", "on", "off"):
            raise Refused("not_understood")
        await self.remote.do(what)
        return JSONResponse({})

    async def on_window(self, request: Request) -> Response:
        """Makes this a window to the L-Ai on another computer, or one of its own again."""
        match await body(request):
            case {"to": None}:
                await self.window.close()
            case {"to": str(to)}:
                await self.window.open(to)
                if self.remote.wanted:
                    await self.remote.do("off")  # there is nothing here to get into any more
            case _:
                raise Refused("not_understood")
        return JSONResponse({})

    async def search_window(self, _: Request) -> Response:
        await self.remote.do("look")
        return JSONResponse({"found": await self.window.search(self.remote.awake)})

    async def new_chat(self, request: Request) -> Response:
        values = await body(request)
        model, project = maybe(values, "model"), maybe(values, "project")
        if project:
            self.projects.get(project)
        if "key" not in values:
            return JSONResponse(self._opened(self.chats.create(model, project)), 201)
        text, files = said(values)
        think, temporary = yes_no_or_nothing(values, "think"), bool(yes_no_or_nothing(values, "temporary"))
        if project and temporary:
            raise Refused("not_understood")  # a project is there to keep things
        chat = self.replies.begin(model, project, text, words(values, "key"), think, files, temporary)
        return JSONResponse(self._opened(chat), 201)

    def _opened(self, chat: str) -> dict[str, Any]:
        return {**self.chats.open(chat), "ahead": self.replies.ahead.as_data(chat)}

    async def open_chat(self, request: Request) -> Response:
        return JSONResponse(self._opened(request.path_params["chat"]))

    async def change_chat(self, request: Request) -> Response:
        values = await body(request)
        chat = request.path_params["chat"]
        changes: dict[str, Any] = {}
        temporary = self.chats.row(chat)["kind"] == TEMPORARY
        if "temporary" in values:
            if yes_or_no(values, "temporary") or not temporary:
                raise Refused("not_understood")  # what is kept can't become temporary: it would be gone in a moment
            self.replies.keep(chat)
            return JSONResponse({})
        if temporary and values.keys() & {"project", "pinned", "archived"}:
            raise Refused("not_understood")  # these are for chats in the list
        if "title" in values:
            changes |= {"title": words(values, "title"), "titled_by": "person"}
        if "model" in values:
            changes["model"] = maybe(values, "model")
        if "project" in values:
            changes["project"] = maybe(values, "project")
            if changes["project"]:
                self.projects.get(changes["project"])
        if "think" in values:
            changes["think"] = yes_no_or_nothing(values, "think")
        if "pinned" in values:
            changes["pinned_at"] = time.time() if values["pinned"] is True else None
        if "archived" in values:
            changes["archived_at"] = time.time() if yes_or_no(values, "archived") else None
            if changes["archived_at"] and self.chats.row(chat)["kind"] == "today":
                raise Refused("not_understood")  # it has a place of its own
        if not changes:
            raise Refused("not_understood")
        self.chats.change(chat, **changes)
        return JSONResponse({})

    async def delete_chat(self, request: Request) -> Response:
        chat = request.path_params["chat"]
        self.chats.row(chat)
        await self.replies.stop(chat)
        self.replies.actions.drop(chat)
        if self.chats.row(chat)["kind"] == TEMPORARY:
            self.deleted.end_temporary(chat)
        else:
            self.chats.delete(chat)
        return JSONResponse({})

    async def change_several(self, request: Request) -> Response:
        """Archives, moves, deletes or restores all the chats that are named."""
        values = await body(request)
        chats = values.get("chats")
        if not isinstance(chats, list) or not chats or not all(isinstance(one, str) for one in chats):
            raise Refused("not_understood")
        changes: dict[str, Any] = {}
        if "archived" in values:
            changes["archived_at"] = time.time() if yes_or_no(values, "archived") else None
        if "project" in values:
            changes["project"] = maybe(values, "project")
            if changes["project"]:
                self.projects.get(changes["project"])
        deleted = yes_or_no(values, "deleted") if "deleted" in values else None
        if (deleted is None) == (not changes):  # one or the other
            raise Refused("not_understood")
        if deleted:
            for chat in chats:
                await self.replies.stop(chat)
                self.replies.actions.drop(chat)
        return JSONResponse({"changed": self.chats.several(chats, deleted, **changes)})

    async def restore_chat(self, request: Request) -> Response:
        self.chats.restore(request.path_params["chat"])
        return JSONResponse({})

    async def all_deleted(self, _: Request) -> Response:
        return JSONResponse(self.deleted.as_data())

    async def forget_deleted(self, request: Request) -> Response:
        """For good, one of them or all."""
        self.deleted.forget(request.path_params.get("id"))
        return JSONResponse({})

    async def send(self, request: Request) -> Response:
        values = await body(request)
        text, files = said(values)
        key, quotes = words(values, "key"), quoted(values)
        ahead = bool(yes_no_or_nothing(values, "ahead"))
        message = self.replies.send(request.path_params["chat"], text, key, files, quotes, ahead)
        return JSONResponse({"message": message}, 201 if message else 202)

    async def send_ahead(self, request: Request) -> Response:
        return JSONResponse({"message": await self.replies.go_ahead(request.path_params["chat"])}, 201)

    async def take_back(self, request: Request) -> Response:
        """What waited, so that the person can go on writing it."""
        return JSONResponse({"ahead": self.replies.ahead.take(request.path_params["chat"])})

    async def edit(self, request: Request) -> Response:
        values = await body(request)
        texts = values.get("texts") or [words(values, "text", LONGEST)]
        if not isinstance(texts, list) or not all(isinstance(one, str) for one in texts) or not "".join(texts).strip():
            raise Refused("not_understood")
        if sum(map(len, texts)) > LONGEST:
            raise Refused("too_long", 413)
        try:
            message = self.replies.edit(request.path_params["message"], texts)
        except ValueError as error:
            raise Refused("not_understood") from error
        return JSONResponse({"message": message}, 201)

    async def retry(self, request: Request) -> Response:
        self.replies.retry(request.path_params["message"])
        return JSONResponse({})

    async def show(self, request: Request) -> Response:
        self.chats.show(request.path_params["message"])
        return JSONResponse({})

    async def stop(self, request: Request) -> Response:
        await self.replies.stop(request.path_params["chat"])
        return JSONResponse({})


def _answers(handler: Handler) -> Handler:
    """Turns what can go wrong into an answer the page understands."""

    async def answer(request: Request) -> Response:
        try:
            return await handler(request)
        except Refused as refused:
            said = {"problem": refused.code, **({"facts": refused.facts} if refused.facts else {})}
            return JSONResponse(said, refused.status)
        except NotFound:
            return JSONResponse({"problem": "gone"}, 404)
        except TooMuch:
            return JSONResponse({"problem": "too_much_waits"}, 413)
        except Busy:
            return JSONResponse({"problem": "busy"}, 409)
        except NotAChoice:
            return JSONResponse({"problem": "not_understood"}, 400)
        except NoModel as error:
            return JSONResponse({"problem": "model_gone" if error.args else "no_model_chosen"}, 409)
        except CantAdd as error:
            return JSONResponse({"problem": error.code}, 400)
        except CantConnect as error:
            return JSONResponse({"problem": error.code, "facts": {"detail": error.detail}}, 400)
        except CantRead as error:
            return JSONResponse({"problem": error.code}, 415)
        except CantLookIn as error:
            return JSONResponse({"problem": f"window_{error.code}"}, 400)
        except NoKeyring:
            return JSONResponse({"problem": "no_keyring"}, 409)
        except ModelProblem as error:
            return JSONResponse({"problem": error.kind, "facts": error.as_data()}, 502)
        except ClientDisconnect:
            return Response(status_code=499)
        except (sqlite3.Error, OSError) as error:
            if not full(error):
                raise
            return JSONResponse({"problem": "no_room"}, 507)

    return answer
