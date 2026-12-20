"""Keeps keys and tokens encrypted.

On Windows, the account of the person protects them (DPAPI). On Linux, a key in the keyring of the desktop does. Where
there is no keyring, the person is asked first; only then the key lies in a file that nobody else can read.
"""

import asyncio
import sys
import threading
import time
from pathlib import Path
from typing import Protocol

from .store import Store, new_id


class NoKeyring(Exception):
    """There is nowhere safe to keep a secret, unless the person agrees to a file."""


class Box(Protocol):
    name: str

    def seal(self, secret: bytes) -> bytes: ...

    def open(self, sealed: bytes) -> bytes: ...


class Vault:
    def __init__(self, store: Store) -> None:
        self.store = store
        self._boxes: dict[str, Box] = {}
        self._one_at_a_time = threading.Lock()

    async def keep(self, name: str, secret: str, until: float | None = None) -> None:
        """[until] is when it stops being good, in seconds since 1970."""
        install = self._install()
        plain_file = bool(self.store.setting("keys_in_file", False))
        box = await asyncio.to_thread(self._best, install, plain_file)
        self.store.run(
            "INSERT OR REPLACE INTO secrets (name, box, value, until) VALUES (?, ?, ?, ?)",
            name, box.name, box.seal(secret.encode()), until,
        )  # fmt: skip

    async def get(self, name: str) -> str | None:
        """None when there is none, or when it can't be opened any more, for example on another computer."""
        row = self.store.one(
            "SELECT box, value FROM secrets WHERE name = ? AND (until IS NULL OR until >= ?)", name, time.time()
        )
        if row is None:
            return None
        install = self._install()
        box = await asyncio.to_thread(self._box, row["box"], install)
        try:
            return box.open(row["value"]).decode()
        except Exception:
            return None

    def forget(self, name: str) -> None:
        self.store.run("DELETE FROM secrets WHERE name = ?", name)

    def clear(self) -> None:
        """Throws away what isn't good any more."""
        self.store.run("DELETE FROM secrets WHERE until < ?", time.time())

    async def ready(self) -> None:
        """Complains now, before there is a secret to keep."""
        await asyncio.to_thread(self._best, self._install(), bool(self.store.setting("keys_in_file", False)))

    def _install(self) -> str:
        """Tells two data folders of the same person apart."""
        known = self.store.setting("install")
        if not known:
            known = new_id()
            self.store.set("install", known)
        return str(known)

    def _best(self, install: str, plain_file: bool) -> Box:
        if sys.platform == "win32":
            return self._box("windows", install)
        try:
            return self._box("keyring", install)
        except NoKeyring:
            if plain_file:
                return self._box("file", install)
            raise

    def _box(self, name: str, install: str) -> Box:
        with self._one_at_a_time:  # the keyring may ask for a password, and once is enough
            if name not in self._boxes:
                self._boxes[name] = _make(name, install, self.store.folder)
            return self._boxes[name]


def _make(name: str, install: str, folder: Path) -> Box:
    if sys.platform == "win32":
        from .windows import Account

        return Account()
    else:
        from .linux import file_box, keyring_box

        return keyring_box(install) if name == "keyring" else file_box(folder / "secrets.key")
