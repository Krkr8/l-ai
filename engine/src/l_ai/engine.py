"""Puts the parts together."""

import asyncio
from pathlib import Path

from starlette.types import ASGIApp

from .api import Api
from .api_models import ModelsApi
from .api_notes import NotesApi
from .chats import Chats
from .context import Memory
from .downloads import Downloads
from .files import Files
from .guard import Keys
from .hub import Hub
from .local import LocalServer
from .mainfile import MainFile
from .projects import Projects
from .replies import Replies
from .search import Search
from .server import build
from .settings import Settings
from .sources import Sources
from .store import Store
from .vault import Vault


class Engine:
    def __init__(self, folder: Path, addresses: dict[str, str] | None = None) -> None:
        """[addresses] puts test servers in the place of Ollama, LM Studio and the clouds."""
        self.store = Store(folder)
        self.hub = Hub()
        self.settings = Settings(self.store, self.hub)
        self.chats = Chats(self.store, self.hub)
        self.chats.recover()
        self.chats.clear_deleted()
        self.projects = Projects(self.store, self.hub)
        self.projects.clear_deleted()
        self.files = Files(self.store, folder)
        self.files.clear_unused()
        self.main = MainFile(self.store, self.hub, folder)
        self._watching: asyncio.Task[None] | None = None
        addresses = addresses or {}
        self.downloads = Downloads(self.hub, addresses.get("files"))
        self.server = LocalServer(self.hub, self.settings, self.downloads, folder)
        self.sources = Sources(
            self.store, self.hub, self.settings, Vault(self.store), self.server, self.downloads, addresses
        )
        self.sources.unfinished()
        self.replies = Replies(
            self.chats, Memory(self.store), self.settings, self.sources, self.main, self.projects, self.files
        )
        self.api = Api(self.hub, self.settings, self.chats, self.replies, self.sources, self.main, self.projects)
        search = Search(self.store, self.projects, self.main)
        self.notes_api = NotesApi(self.chats, self.main, self.projects, self.files, search)
        self.models_api = ModelsApi(self.sources, self.replies)

    def app(self, keys: Keys, port: int, page: Path) -> ASGIApp:
        routes = [*self.api.routes(), *self.models_api.routes(), *self.notes_api.routes()]
        return build(keys, port, page, self.settings.look, routes, self.start)

    async def start(self) -> None:
        self._watching = asyncio.create_task(self.main.watch())

    async def end(self) -> None:
        """Called while the server still runs, so that open pages hear about it."""
        if self._watching:
            self._watching.cancel()
        await self.replies.end()
        await self.downloads.end()
        await self.server.end()
        self.hub.close()

    def close(self) -> None:
        self.store.close()
