"""What the engine and the desktop shell tell each other: the icon beside the clock, the quick box, the start together
with the computer, the place of the window, and newer versions.

The shell knows nothing by heart. It gets everything that was chosen, with the words for it, at the start and after
every change, and says what became of it. Without a shell, when L-Ai runs for a browser, all of this is silent.
"""

import asyncio
import contextlib
import logging
import os
import shlex
import sys
import time
from collections.abc import Callable
from typing import Any

from . import __version__
from .hub import Hub
from .local import LocalServer
from .settings import Settings
from .store import Store
from .window import Window

log = logging.getLogger(__name__)
FIRST_LOOK, EVERY = 60, 6 * 3600  # seconds
WORDS = ("open", "new", "pause", "quit", "stays_title", "stays_tray", "stays")
REPORTED = {"tray": bool, "shortcut": str, "start": str, "program": str}
BUSY = ("looking", "fetching", "installing")


class Desktop:
    def __init__(
        self,
        store: Store,
        hub: Hub,
        settings: Settings,
        server: LocalServer,
        pause: Callable[[bool], object],
        tell: Callable[..., object] | None,
        window: Window,
    ) -> None:
        self.store = store
        self.hub = hub
        self.settings = settings
        self.server = server
        self.pause = pause
        self._tell = tell
        self.window = window
        self._said: dict[str, Any] = {}
        self.shell: dict[str, Any] = {"tray": True, "shortcut": "off", "start": "works", "program": ""}
        self.update: dict[str, Any] = {"state": "unknown"}
        before = store.setting("version")
        self.microphone = self.speaker = False  # whether the engine can record and play in the place of the window
        self.updated = before not in (None, __version__)
        if before != __version__:
            store.set("version", __version__)
        hub.heard.append(self._heard)

    def as_data(self) -> dict[str, Any]:
        program = self.shell["program"]
        return {
            "here": self._tell is not None,
            "tray": self.shell["tray"], "shortcut": self.shell["shortcut"], "start": self.shell["start"],
            "command": f"{'l-ai' if program == '/usr/bin/l-ai' else shlex.quote(program)} --quick" if program else "",
            "update": self.update, "updated": self.updated, "microphone": self.microphone, "speaker": self.speaker,
        }  # fmt: skip

    def _changed(self) -> None:
        self.hub.tell("desktop", desktop=self.as_data())

    # --- to the shell

    def tell(self) -> None:
        """Everything that was chosen. Said again only when it is something new."""
        if not self._tell:
            return
        chosen = {
            "words": {name: self.settings.say(f"tray.{name}") for name in WORDS},
            "paused": self._paused, "keys": self.settings["shortcut"],
            "start": self.settings["start_with_system"], "keep": self.settings["keep_running"],
            "prepare": self._box_is_used(), "told": self.store.setting("told_that_it_stays", False),
            "place": self.store.setting("window"), "updated": self.updated,
            "mode": "system" if self.window.to else self.settings["mode"], "zoom": self.settings["zoom"],
        }  # fmt: skip
        if chosen != self._said:
            self._said = chosen
            self._tell(desktop=chosen)

    @property
    def _paused(self) -> bool:
        return self.window.paused if self.window.to else self.server.paused

    def _box_is_used(self) -> bool:
        """Being ready for the quick box takes some memory. On Wayland only the person can set its keys up, outside of
        L-Ai, so there it is ready from the first time on."""
        if sys.platform == "linux" and os.environ.get("WAYLAND_DISPLAY"):
            return bool(self.store.setting("quick_box_used", False))
        return self.settings["shortcut"] is not None

    def _heard(self, kind: str) -> None:
        if kind in ("settings", "local"):
            self.tell()

    def do(self, what: str, **more: Any) -> None:
        if not self._tell:
            return
        if what in ("look", "install"):
            if self.update["state"] in BUSY:
                return
            self.update = {**self.update, "state": "looking" if what == "look" else "fetching", "part": 0}
            self._changed()
        self._tell(do=what, **more)

    def seen(self) -> None:
        """The person knows that this is a newer version now."""
        self.updated = False
        self._changed()

    async def watch(self) -> None:
        """Looks for a newer version a few times a day, also when the computer sleeps in between."""
        await asyncio.sleep(FIRST_LOOK)
        while True:
            with contextlib.suppress(Exception):
                if self.settings["look_for_updates"] and time.time() - self.store.setting("looked_at", 0) > EVERY:
                    self.store.set("looked_at", time.time())
                    self.do("look")
            await asyncio.sleep(900)

    # --- from the shell

    def hear(self, message: dict[str, Any]) -> None:
        if message.get("want") == "ticket" and message.get("for") == "quick":
            self.store.set("quick_box_used", True)
        if isinstance(message.get("pause"), bool):
            if self.window.to:
                self.window.pause_soon(not self._paused)
            else:
                self.pause(not self._paused)
        said = message.get("shell")
        if not isinstance(said, dict):
            return
        if isinstance(said.get("place"), dict):
            self.store.set("window", said["place"])
            self._said = {**self._said, "place": said["place"]}
        if said.get("told") is True:
            self.store.set("told_that_it_stays", True)
            self._said = {**self._said, "told": True}
        known = {name: said[name] for name, kind in REPORTED.items() if isinstance(said.get(name), kind)}
        if isinstance(said.get("update"), dict):
            self.update = said["update"]
            log.info("updates: %s", self.update.get("state"))
        self.shell |= known
        if known or "update" in said:
            self._changed()
