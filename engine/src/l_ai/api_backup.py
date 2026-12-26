"""What the page can ask about backups, about saving chats as files, and about chats from other assistants."""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import places
from .api import Refused, body, route, words
from .backup import TooNew
from .backups import Backups, CantBackUp, _free
from .chats import Chats
from .export import file_name, markdown, write_all
from .imports import Imports
from .projects import Projects
from .settings import Settings
from .store import full


class BackupApi:
    def __init__(
        self, backups: Backups, imports: Imports, chats: Chats, projects: Projects, settings: Settings
    ) -> None:
        self.backups = backups
        self.imports = imports
        self.chats = chats
        self.projects = projects
        self.settings = settings
        self._one_at_a_time = asyncio.Lock()

    def routes(self) -> list[Route]:
        # Backups hold everything, and restoring adds connectors: only at the computer itself.
        return [
            route("/backup", self.make, "POST", here=True),
            route("/backup/show", self.show, "POST", here=True),
            route("/backup/password", self.password, "PUT", here=True),
            route("/backup/look", self.look, "POST", here=True),
            route("/backup/open", self.open, "POST", here=True),
            route("/backup/restore", self.restore, "POST", here=True),
            route("/backup/forget", self.forget, "POST", here=True),
            route("/import/look", self.look_at_chats, "POST", here=True),
            route("/import", self.bring_chats, "POST", here=True),
            route("/import/stop", self.stop_bringing, "POST", here=True),
            route("/export", self.save_all, "POST", here=True),
            route("/chats/{chat}/markdown", self.download),
            route("/chats/{chat}/markdown", self.save, "POST", here=True),
        ]

    async def make(self, _: Request) -> Response:
        return await self._done(self.backups.make())

    async def show(self, request: Request) -> Response:
        path = words(await body(request), "path", 4000)

        async def show() -> dict[str, Any]:
            await asyncio.to_thread(self.backups.show, path)
            return {}

        return await self._done(show())

    async def password(self, request: Request) -> Response:
        """null takes it away again."""
        values = await body(request)
        password = None if values.get("password", "") is None else words(values, "password")
        return await self._done(self.backups.protect(password))

    async def open(self, request: Request) -> Response:
        values = await body(request)
        return await self._done(self.backups.open(words(values, "token", 100), words(values, "password")))

    async def look(self, request: Request) -> Response:
        """The file itself is the body."""
        return await self._done(self.backups.take(request.stream()))

    async def restore(self, request: Request) -> Response:
        values = await body(request)
        main = values.get("main")
        if main not in ("take", "keep", None):
            raise Refused("not_understood")
        take = None if main is None else main == "take"
        return await self._done(self.backups.restore(words(values, "token", 100), take))

    async def forget(self, request: Request) -> Response:
        token = words(await body(request), "token", 100)
        await asyncio.to_thread(self.backups.forget, token)
        return JSONResponse({})

    async def _done(self, work: Any) -> Response:
        try:
            return JSONResponse(await work)
        except CantBackUp as error:
            status = {"gone": 404, "backup_busy": 409, "import_busy": 409}.get(error.code, 400)
            raise Refused(error.code, status, {"detail": error.detail} if error.detail else None) from error
        except TooNew as error:
            raise Refused("backup_too_new") from error

    # --- chats from other assistants

    async def look_at_chats(self, request: Request) -> Response:
        """The file itself is the body."""
        return await self._done(self.imports.look(request.stream()))

    async def bring_chats(self, request: Request) -> Response:
        return await self._done(self.imports.bring(words(await body(request), "token", 100)))

    async def stop_bringing(self, _: Request) -> Response:
        self.imports.stop()
        return JSONResponse({})

    # --- chats as files

    def _markdown(self, chat: str) -> tuple[str, str]:
        found = self.chats.open(chat)
        text = markdown(found["chat"], found["messages"], self.settings["name"], self.settings.say)
        return file_name(found["chat"]["title"], self.settings.say("export.untitled")), text

    async def download(self, request: Request) -> Response:
        """For a browser on another device: it keeps the file in its own way."""
        name, text = self._markdown(request.path_params["chat"])
        return Response(
            text.encode(), media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}", "Cache-Control": "no-store"},
        )  # fmt: skip

    async def save(self, request: Request) -> Response:
        """In the app the file goes where browsers put theirs."""
        name, text = self._markdown(request.path_params["chat"])

        def keep() -> dict[str, str]:
            folder = places.downloads()
            folder.mkdir(parents=True, exist_ok=True)
            path = _free(folder, Path(name).stem, ".md")
            path.write_text(text, "utf-8")
            return {"path": str(path), "name": path.name}

        try:
            return JSONResponse(await asyncio.to_thread(keep))
        except OSError as error:
            raise Refused("cant_write", 500, {"detail": str(error)}) from error

    async def save_all(self, _: Request) -> Response:
        say, folder = self.settings.say, places.downloads()
        async with self._one_at_a_time:
            path = _free(folder, say("export.all", day=datetime.now().strftime("%Y-%m-%d")), ".zip")
            try:
                await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
                count = await write_all(path, self.chats, self.projects, self.settings["name"], say)
            except OSError as error:
                if full(error):
                    raise
                raise Refused("cant_write", 500, {"detail": str(error)}) from error
        if not count:
            raise Refused("no_chats", 409)
        return JSONResponse({"path": str(path), "name": path.name, "chats": count})
