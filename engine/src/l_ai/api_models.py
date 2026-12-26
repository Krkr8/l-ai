"""What the page can ask about models: where they come from, downloads, and pausing the AI."""

import asyncio
from pathlib import Path
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import catalog, computer, providers
from .api import Refused, body, maybe, only_here, route, words
from .replies import Replies
from .sources import Sources, look_into, model_files
from .usage import Usage

LONGEST_KEY = 4000
LONGEST_PATH = 4000


class ModelsApi:
    def __init__(self, sources: Sources, replies: Replies, usage: Usage) -> None:
        self.sources = sources
        self.replies = replies
        self.usage = usage

    def routes(self) -> list[Route]:
        return [
            route("/computer", self.computer),
            route("/usage", self.used),
            route("/folders", self.folders, here=True),
            route("/model-files", self.files, here=True),
            route("/model-files", self.add_file, "POST", here=True),
            route("/model-files/{id}", self.remove_file, "DELETE", here=True),
            route("/sources", self.connect, "POST", here=True),
            route("/sources/{id}", self.change, "PATCH"),
            route("/sources/{id}", self.remove, "DELETE", here=True),
            route("/sources/{id}/models", self.available),
            route("/downloads/{id}", self.fetch, "POST"),
            route("/downloads/{id}", self.drop, "DELETE"),
            route("/downloads/{id}/pause", self.pause_download, "POST"),
            route("/pause", self.pause, "POST"),
            route("/soon", self.soon, "POST"),
        ]

    # --- this computer

    async def computer(self, _: Request) -> Response:
        """What fits here, and which programs for models already run."""
        folder = self.sources.models_folder()
        found, running = await asyncio.gather(
            asyncio.to_thread(computer.look), providers.running(self.sources.addresses)
        )
        about = found.as_data(folder)
        return JSONResponse(
            {**about, **catalog.offers(found, about["disk_free"]), "folder": str(folder), "running": running}
        )

    async def used(self, _: Request) -> Response:
        """What L-Ai itself takes of it right now."""
        return JSONResponse(await self.usage.now())

    async def folders(self, request: Request) -> Response:
        return JSONResponse(await asyncio.to_thread(look_into, request.query_params.get("path")))

    async def files(self, _: Request) -> Response:
        return JSONResponse({"files": await asyncio.to_thread(model_files)})

    async def add_file(self, request: Request) -> Response:
        path = Path(words(await body(request), "path", LONGEST_PATH))
        return JSONResponse({"model": await self.sources.add_file(path)}, 201)

    async def remove_file(self, request: Request) -> Response:
        await self.sources.remove_file(request.path_params["id"], request.query_params.get("file") == "delete")
        return JSONResponse({})

    # --- other programs and clouds

    async def connect(self, request: Request) -> Response:
        values = await body(request)
        key = words(values, "key", LONGEST_KEY).strip() if values.get("key") else None
        address = words(values, "address", 2000) if values.get("address") else None
        added = await self.sources.connect(words(values, "kind"), address, key, maybe(values, "name"))
        return JSONResponse(added, 201)

    async def available(self, request: Request) -> Response:
        return JSONResponse({"models": await self.sources.available(request.path_params["id"])})

    async def change(self, request: Request) -> Response:
        values, id = await body(request), request.path_params["id"]
        if "key" in values:
            only_here(request)
            await self.sources.change_key(id, words(values, "key", LONGEST_KEY).strip())
        if "models" in values:
            await self.sources.choose(id, _names(values["models"]))
        if "name" in values:
            self.sources.rename(id, words(values, "name", 60).strip())
        return JSONResponse({})

    async def remove(self, request: Request) -> Response:
        self.sources.remove(request.path_params["id"])
        return JSONResponse({})

    # --- downloads

    async def fetch(self, request: Request) -> Response:
        """Starts it, or goes on with it."""
        id = request.path_params["id"]
        if id in self.sources.downloads.all:
            self.sources.downloads.resume(id)
        else:
            only_here(request)
            self.sources.fetch(id)
        return JSONResponse({}, 202)

    async def pause_download(self, request: Request) -> Response:
        await self.sources.downloads.pause(self._download(request))
        return JSONResponse({})

    async def drop(self, request: Request) -> Response:
        await self.sources.drop_download(self._download(request))
        return JSONResponse({})

    def _download(self, request: Request) -> str:
        id: str = request.path_params["id"]
        if id not in self.sources.downloads.all:
            raise Refused("gone", 404)
        return id

    # --- the graphics card

    async def soon(self, request: Request) -> Response:
        """A model was chosen: it gets ready while the question is written."""
        self.sources.soon(words(await body(request), "model"))
        return JSONResponse({}, 202)

    async def pause(self, request: Request) -> Response:
        on = (await body(request)).get("on")
        if on is True:
            self.replies.stop_here()
            await self.sources.pause()
        elif on is False:
            self.sources.server.resume()
        else:
            raise Refused("not_understood")
        return JSONResponse({})


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 1000 or not all(isinstance(one, str) for one in value):
        raise Refused("not_understood")
    return value
