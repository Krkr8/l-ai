"""Puts the parts together."""

import asyncio
import webbrowser
from collections.abc import Callable
from pathlib import Path

from starlette.types import ASGIApp

from .actions import Actions
from .api import Api
from .api_connectors import ConnectorsApi
from .api_models import ModelsApi
from .api_notes import NotesApi
from .chats import Chats
from .connectors import Connectors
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
    def __init__(
        self,
        folder: Path,
        addresses: dict[str, str] | None = None,
        open_page: Callable[[str], object] = webbrowser.open,
    ) -> None:
        """[addresses] puts test servers in the place of Ollama, LM Studio and the clouds. [open_page] shows an
        address in the browser of the person."""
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
        vault = Vault(self.store)
        self.sources = Sources(self.store, self.hub, self.settings, vault, self.server, self.downloads, addresses)
        self.sources.unfinished()
        self.connectors = Connectors(self.store, self.hub, vault, open_page)
        self.actions = Actions(self.store, self.chats, self.connectors)
        self.actions.recover()
        self.replies = Replies(
            self.chats, Memory(self.store), self.settings, self.sources, self.main, self.projects, self.files,
            self.connectors, self.actions,
        )  # fmt: skip
        self.api = Api(
            self.hub, self.settings, self.chats, self.replies, self.sources, self.main, self.projects, self.connectors
        )
        self.connectors_api = ConnectorsApi(self.connectors, self.actions, self.replies)
        search = Search(self.store, self.projects, self.main)
        self.notes_api = NotesApi(self.chats, self.main, self.projects, self.files, search)
        self.models_api = ModelsApi(self.sources, self.replies)

    def app(self, keys: Keys, port: int, page: Path) -> ASGIApp:
        self.connectors.port = port
        routes = [
            *self.api.routes(), *self.models_api.routes(), *self.notes_api.routes(), *self.connectors_api.routes()
        ]  # fmt: skip
        return build(keys, port, page, self.settings.look, routes, self.start)

    async def start(self) -> None:
        self._watching = asyncio.create_task(self.main.watch())

    async def end(self) -> None:
        """Called while the server still runs, so that open pages hear about it."""
        if self._watching:
            self._watching.cancel()
        await self.replies.end()
        await self.connectors.end()
        await self.downloads.end()
        await self.server.end()
        self.hub.close()

    def close(self) -> None:
        self.store.close()
