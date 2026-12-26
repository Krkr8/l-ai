"""Puts the parts together."""

import asyncio
import webbrowser
from collections.abc import Callable
from pathlib import Path

from starlette.types import ASGIApp

from .actions import Actions
from .api import Api
from .api_backup import BackupApi
from .api_connectors import ConnectorsApi
from .api_devices import DevicesApi
from .api_models import ModelsApi
from .api_notes import NotesApi
from .api_scheduled import ScheduledApi
from .api_speech import SpeechApi
from .backups import Backups
from .builtin import BuiltIn
from .chats import Chats
from .connectors import Connectors
from .context import Memory
from .deleted import Deleted
from .desktop import Desktop
from .devices import Devices
from .downloads import Downloads
from .files import Files
from .guard import Keys
from .hub import Hub
from .imports import Imports
from .local import LocalServer
from .mainfile import MainFile
from .own.programs import Programs
from .own.reminders import Reminders
from .own.speech import Microphone, Speech
from .own.voice import Speaker, Voice
from .projects import Projects
from .prompts import Prompts
from .remote import Remote
from .replies import Replies
from .report import Report
from .scheduled import Scheduled, local_now
from .search import Search
from .server import build
from .settings import Settings
from .sources import Sources
from .store import Store
from .usage import Usage
from .vault import Vault
from .window import Window


class Engine:
    def __init__(
        self,
        folder: Path,
        addresses: dict[str, str] | None = None,
        open_page: Callable[[str], object] = webbrowser.open,
        notify: Callable[[str, str, str], object] = lambda *_: None,
        shell: Callable[..., object] | None = None,
    ) -> None:
        """[addresses] puts test servers in the place of Ollama, LM Studio and the clouds. [open_page] shows an
        address in the browser of the person, [notify] a title and a text on the desktop that lead to a chat.
        [shell] says something to the desktop app."""
        self.store = Store(folder)
        self.hub = Hub()
        self.settings = Settings(self.store, self.hub)
        self.chats = Chats(self.store, self.hub)
        self.chats.recover()
        self.files = Files(self.store, folder)
        self.projects = Projects(self.store, self.hub, self.files)
        self.deleted = Deleted(self.store, self.hub, self.files)
        self.deleted.end_temporary()  # those that were open when L-Ai ended without a goodbye
        self.deleted.tidy()
        self.prompts = Prompts(self.store, self.hub)
        self.main = MainFile(self.store, self.hub, folder, self.settings.say)
        self._watching: list[asyncio.Task[None]] = []
        addresses = addresses or {}
        self.downloads = Downloads(self.hub, addresses.get("files"))
        self.server = LocalServer(self.hub, self.settings, self.downloads, folder)
        vault = Vault(self.store)
        self.sources = Sources(self.store, self.hub, self.settings, vault, self.server, self.downloads, addresses)
        self.sources.unfinished()
        self.connectors = Connectors(self.store, self.hub, vault, open_page)
        self.reminders = Reminders(self.store, self.hub, self.settings.say, notify, local_now)
        self.connectors.own = BuiltIn(
            self.store, self.files, self.chats, self.reminders, Programs(folder, self.downloads),
            self.settings.say, self.sources.models_folder, addresses,
        )  # fmt: skip
        self.connectors.own.secret = vault.get
        self.connectors.own.prepare()
        self.actions = Actions(self.store, self.chats, self.connectors)
        self.actions.files = self.files
        self.actions.recover()
        self.replies = Replies(
            self.chats, Memory(self.store), self.settings, self.sources, self.main, self.projects, self.files,
            self.connectors, self.actions,
        )  # fmt: skip
        self.scheduled = Scheduled(
            self.hub, self.chats, self.replies, self.connectors, self.settings, self.main, notify
        )  # fmt: skip
        self.speech, self.microphone = Speech(folder, self.hub, self.downloads), Microphone()
        self.voice, self.speaker = Voice(folder, self.hub, self.downloads), Speaker()
        self._pausing: asyncio.Task[None] | None = None
        self.devices = Devices(self.store, self.hub, folder)
        self.window = Window(self.store, self.hub, self.settings, lambda: self.desktop.as_data(), self.devices)
        self.devices.far = lambda: self.window.far
        self.desktop = Desktop(self.store, self.hub, self.settings, self.server, self._pause, shell, self.window)
        self.window.changed = self.desktop.tell
        self.desktop.microphone, self.desktop.speaker = self.microphone.can(), self.speaker.can()
        self.scheduled.asleep = self.reminders.asleep = lambda: self.window.to is not None
        self.remote = Remote(self.store, self.hub, open_page)
        self.scheduled_api = ScheduledApi(self.scheduled)
        self.api = Api(
            self.hub, self.settings, self.chats, self.replies, self.sources, self.main, self.projects, self.connectors,
            self.scheduled.all, self.desktop, self.remote, self.window,
        )  # fmt: skip
        self.connectors_api = ConnectorsApi(self.connectors, self.actions, self.replies, self.settings)
        search = Search(self.store, self.projects, self.main)
        self.notes_api = NotesApi(self.chats, self.main, self.projects, self.files, search, self.prompts)
        self.models_api = ModelsApi(self.sources, self.replies, Usage(shell is not None))
        self.backups = Backups(
            self.store, self.hub, self.settings, self.chats, self.main, self.files, self.projects, self.sources, vault,
            folder,
        )  # fmt: skip
        self.imports = Imports(self.backups)
        self.api.backups, self.api.imports = self.backups, self.imports
        self.api.deleted = self.deleted
        self.api.report = Report(self.store, self.sources, self.connectors, self.settings, self.desktop)
        self.api.prompts = self.prompts
        self.api.speech, self.api.voice = self.speech, self.voice
        self.api.devices = self.devices
        self.devices_api = DevicesApi(self.devices)
        self.speech_api = SpeechApi(self.speech, self.microphone, self.voice, self.speaker, self.settings)
        self.backup_api = BackupApi(self.backups, self.imports, self.chats, self.projects, self.settings)

    def app(self, keys: Keys, port: int, page: Path) -> ASGIApp:
        self.connectors.port = self.remote.port = self.devices.port = port
        routes = [
            *self.api.routes(), *self.models_api.routes(), *self.notes_api.routes(), *self.connectors_api.routes(),
            *self.scheduled_api.routes(), *self.backup_api.routes(), *self.speech_api.routes(),
            *self.devices_api.routes(),
        ]  # fmt: skip
        return build(keys, port, page, self.settings, routes, self.start, self._door, self.window, self.devices.lets_in)

    def _door(self, host: str, path: str, logins: list[str]) -> str | None:
        """For the person's other devices. A window has none: it would lead on to a third computer."""
        return None if self.window.to else self.remote.door(host, path, logins)

    def _pause(self, on: bool) -> None:
        """From the icon beside the clock."""
        if on:
            self.replies.stop_here()
            self._pausing = asyncio.create_task(self.sources.pause())
        else:
            self.server.resume()

    async def start(self) -> None:
        watching = (
            self.main.watch(), self.scheduled.watch(), self.desktop.watch(), self.remote.watch(), self.backups.watch(),
            self.reminders.watch(), self.deleted.watch(),
        )  # fmt: skip
        self.devices.settle()
        self._watching = [asyncio.create_task(one) for one in watching]

    async def end(self) -> None:
        """Called while the server still runs, so that open pages hear about it."""
        for task in self._watching:
            task.cancel()
        self.imports.stop()
        await self.scheduled.end()
        await self.remote.end()
        await self.window.end()
        await self.devices.end()
        await self.replies.end()
        self.deleted.end_temporary()
        await self.connectors.end()
        await self.microphone.stop()
        await self.speaker.stop()
        await self.voice.end()
        await self.downloads.end()
        await self.server.end()
        self.hub.close()

    def close(self) -> None:
        self.store.close()
