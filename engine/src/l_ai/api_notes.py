"""What the page can ask about the main file, projects, files, saved prompts and search."""

import asyncio
from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from .api import Refused, body, maybe, route, words
from .chats import LONGEST, Chats, NotFound
from .files import Files
from .mainfile import CantSave, Changed, MainFile
from .projects import CantAdd, Projects
from .prompts import LONGEST as LONGEST_PROMPT
from .prompts import LONGEST_NAME as LONGEST_PROMPT_NAME
from .prompts import Prompts
from .search import Search

LONGEST_NAME = 80


class NotesApi:
    def __init__(
        self, chats: Chats, main: MainFile, projects: Projects, files: Files, search: Search, prompts: Prompts
    ) -> None:
        self.chats = chats
        self.main = main
        self.projects = projects
        self.files = files
        self.search = search
        self.prompts = prompts

    def routes(self) -> list[Route]:
        return [
            route("/main", self.read_main),
            route("/main", self.save_main, "PUT"),
            route("/main/add", self.add_to_main, "POST"),
            route("/main/versions", self.versions),
            route("/main/versions/{id:int}", self.version),
            route("/main/versions/{id:int}/restore", self.restore_version, "POST"),
            route("/messages/{message}/suggestions/{part:int}", self.decide, "POST"),
            route("/messages/{message}/reveal", self.reveal, "POST"),
            route("/projects", self.new_project, "POST"),
            route("/projects/{id}", self.change_project, "PATCH"),
            route("/projects/{id}", self.delete_project, "DELETE"),
            route("/projects/{id}/restore", self.restore_project, "POST"),
            route("/projects/{id}/files", self.add_project_file, "POST"),
            route("/projects/{id}/files/{file}", self.remove_project_file, "DELETE"),
            route("/prompts", self.add_prompt, "POST"),
            route("/prompts/{id}", self.change_prompt, "PUT"),
            route("/prompts/{id}", self.remove_prompt, "DELETE"),
            route("/files", self.add_file, "POST"),
            route("/files/{id}", self.file),
            route("/search", self.find),
        ]

    # --- saved prompts

    async def add_prompt(self, request: Request) -> Response:
        try:
            return JSONResponse({"prompt": self.prompts.add(*await _prompt(request))}, 201)
        except CantAdd as error:
            raise Refused(error.code) from error

    async def change_prompt(self, request: Request) -> Response:
        self.prompts.change(request.path_params["id"], *await _prompt(request))
        return JSONResponse({})

    async def remove_prompt(self, request: Request) -> Response:
        self.prompts.remove(request.path_params["id"])
        return JSONResponse({})

    # --- the main file

    async def read_main(self, _: Request) -> Response:
        self.main.look()
        return JSONResponse(self.main.as_data())

    async def save_main(self, request: Request) -> Response:
        values = await body(request)
        text = values.get("text")
        if not isinstance(text, str):
            raise Refused("not_understood")
        return self._changed(lambda: {"base": self.main.save(text, words(values, "base"))})

    async def add_to_main(self, request: Request) -> Response:
        values = await body(request)
        text, heading = words(values, "text", LONGEST), self.main.heading(maybe(values, "heading"))
        return self._changed(lambda: self.main.add(text, heading, "message"))

    def _changed(self, change: Any) -> Response:
        try:
            return JSONResponse(change())
        except Changed:
            return JSONResponse({"problem": "main_changed", "main": self.main.as_data()}, 409)
        except CantSave:
            return JSONResponse({"problem": "main_not_saved"}, 500)

    async def versions(self, _: Request) -> Response:
        return JSONResponse({"versions": self.main.versions()})

    async def version(self, request: Request) -> Response:
        return JSONResponse({"text": self._version(request)})

    def _version(self, request: Request) -> str:
        text = self.main.version(request.path_params["id"])
        if text is None:
            raise NotFound(request.path_params["id"])
        return text

    async def restore_version(self, request: Request) -> Response:
        values, text = await body(request), self._version(request)
        return self._changed(lambda: {"base": self.main.save(text, words(values, "base"), "back")})

    async def decide(self, request: Request) -> Response:
        """The person's answer to a line that the assistant suggested. Nothing else adds such a line."""
        add = (await body(request)).get("add")
        message, number = self.chats.message(request.path_params["message"]), request.path_params["part"]
        part = next((one for one in message["parts"] if one["id"] == number and one["kind"] == "suggestion"), None)
        if part is None or not isinstance(add, bool):
            raise Refused("not_understood")
        if part["data"]["state"] != "open":
            return JSONResponse({})

        def change() -> dict[str, Any]:
            heading = self.main.heading(part["data"]["heading"])
            done = self.main.add(part["text"], heading, "suggestion") if add else {}
            state = {"heading": heading, "state": "added" if add else "declined"}
            self.chats.set_part(message["chat"], message["id"], number, state)
            return done

        return self._changed(change)

    # --- projects

    async def new_project(self, request: Request) -> Response:
        name = words(await body(request), "name", LONGEST_NAME).strip()
        return JSONResponse({"project": self.projects.create(name)}, 201)

    async def change_project(self, request: Request) -> Response:
        values = await body(request)
        changes: dict[str, Any] = {}
        if "name" in values:
            changes["name"] = words(values, "name", LONGEST_NAME).strip()
        if "instructions" in values:
            text = values["instructions"]
            if not isinstance(text, str) or len(text) > LONGEST:
                raise Refused("not_understood")
            changes["instructions"] = text
        if "model" in values:
            changes["model"] = maybe(values, "model")
        if "connectors" in values:
            chosen = values["connectors"]
            if chosen is not None and not (isinstance(chosen, list) and all(isinstance(one, str) for one in chosen)):
                raise Refused("not_understood")
            changes["connectors"] = chosen
        if not changes:
            raise Refused("not_understood")
        self.projects.change(request.path_params["id"], **changes)
        return JSONResponse({})

    async def delete_project(self, request: Request) -> Response:
        self.projects.delete(request.path_params["id"])
        return JSONResponse({})

    async def restore_project(self, request: Request) -> Response:
        self.projects.restore(request.path_params["id"])
        return JSONResponse({})

    async def add_project_file(self, request: Request) -> Response:
        """A file that came in through /files, like one for a message."""
        try:
            self.projects.add_file(request.path_params["id"], words(await body(request), "file"))
        except CantAdd as error:
            raise Refused(error.code, 415 if error.code == "no_words" else 409) from error
        return JSONResponse({}, 201)

    async def remove_project_file(self, request: Request) -> Response:
        self.projects.remove_file(request.path_params["id"], request.path_params["file"])
        return JSONResponse({})

    # --- files

    async def add_file(self, request: Request) -> Response:
        """The file itself is the body, its name is in the address."""
        name = " ".join(request.query_params.get("name", "").split())[-200:]
        if not name:
            raise Refused("not_understood")
        return JSONResponse({"file": await self.files.add(name, request.stream())}, 201)

    async def file(self, request: Request) -> Response:
        """Pictures can be shown. Everything else is only ever saved: it must not run as a page of this app."""
        path, type, name = self.files.content(request.path_params["id"])
        if not await asyncio.to_thread(path.is_file):
            raise NotFound(name)
        shown = type.startswith("image/")
        return FileResponse(
            path,
            media_type=type if shown else "application/octet-stream",
            headers={
                "Content-Disposition": f"{'inline' if shown else 'attachment'}; filename*=UTF-8''{quote(name)}",
                "Content-Security-Policy": "default-src 'none'; sandbox",
                "Cache-Control": "private, max-age=31536000, immutable",
            },
        )

    # --- finding things

    async def find(self, request: Request) -> Response:
        return JSONResponse(self.search.find(request.query_params.get("q", "")[:300]))

    async def reveal(self, request: Request) -> Response:
        return JSONResponse({"chat": self.chats.reveal(request.path_params["message"])})


async def _prompt(request: Request) -> tuple[str, str]:
    values = await body(request)
    return words(values, "name", LONGEST_PROMPT_NAME), words(values, "text", LONGEST_PROMPT)
