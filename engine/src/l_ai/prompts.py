"""Saved prompts: texts that the person uses again and again, each with a short name to find it by."""

import time
from typing import Any

from .chats import NotFound
from .hub import Hub
from .projects import CantAdd
from .store import Store, new_id

MOST = 200
LONGEST_NAME = 60
LONGEST = 20_000  # letters


class Prompts:
    def __init__(self, store: Store, hub: Hub) -> None:
        self.store = store
        self.hub = hub

    def all(self) -> list[dict[str, Any]]:
        rows = self.store.all("SELECT id, name, text FROM prompts ORDER BY created_at, rowid")
        return sorted(map(dict, rows), key=lambda one: one["name"].casefold())

    def add(self, name: str, text: str) -> dict[str, Any]:
        count = self.store.one("SELECT count(*) AS count FROM prompts")
        if count and count["count"] >= MOST:
            raise CantAdd("too_many_prompts")
        made = {"id": new_id(), "name": _line(name), "text": text}
        self.store.run(
            "INSERT INTO prompts (id, name, text, created_at) VALUES (?, ?, ?, ?)",
            made["id"], made["name"], text, time.time(),
        )  # fmt: skip
        self._tell()
        return made

    def change(self, id: str, name: str, text: str) -> None:
        if not self.store.all("UPDATE prompts SET name = ?, text = ? WHERE id = ? RETURNING id", _line(name), text, id):
            raise NotFound(id)
        self._tell()

    def remove(self, id: str) -> None:
        if not self.store.all("DELETE FROM prompts WHERE id = ? RETURNING id", id):
            raise NotFound(id)
        self._tell()

    def _tell(self) -> None:
        self.hub.tell("prompts", prompts=self.all())


def _line(name: str) -> str:
    return " ".join(name.split())
