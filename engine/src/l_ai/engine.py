"""Puts the parts together."""

from pathlib import Path

from starlette.types import ASGIApp

from .api import Api
from .chats import Chats
from .context import Memory
from .guard import Keys
from .hub import Hub
from .replies import Replies
from .server import build
from .settings import Settings
from .sources import Sources
from .store import Store


class Engine:
    def __init__(self, folder: Path) -> None:
        self.store = Store(folder)
        self.hub = Hub()
        self.settings = Settings(self.store, self.hub)
        self.chats = Chats(self.store, self.hub)
        self.chats.recover()
        self.chats.clear_deleted()
        self.sources = Sources(self.store)
        self.replies = Replies(self.chats, Memory(self.store), self.settings, self.sources.find)
        self.api = Api(self.store, self.hub, self.settings, self.chats, self.replies, self.sources)

    def app(self, keys: Keys, port: int, page: Path) -> ASGIApp:
        return build(keys, port, page, self.settings.look, self.api.routes())

    async def end(self) -> None:
        """Called while the server still runs, so that open pages hear about it."""
        await self.replies.end()
        self.hub.close()

    def close(self) -> None:
        self.store.close()
