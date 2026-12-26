"""What was deleted. It stays for some days, so that it can be taken back, and then nothing of it is left."""

import asyncio
import logging
import math
import sqlite3
import time
from typing import Any

from .chats import KEEP_DELETED, TEMPORARY, NotFound
from .files import Files
from .hub import Hub
from .store import Store

log = logging.getLogger(__name__)

DAY = 24 * 60 * 60  # seconds
EVERY = 60 * 60
SILENT = 12 * 60 * 60  # after so long without a message, a temporary chat is over


class Deleted:
    def __init__(self, store: Store, hub: Hub, files: Files) -> None:
        self.store = store
        self.hub = hub
        self.files = files

    def as_data(self) -> dict[str, Any]:
        """The newest first, each with the days that are left to take it back."""
        rows = self.store.all(
            "SELECT 'chat' AS kind, id, title AS name, deleted_at FROM chats WHERE deleted_at IS NOT NULL UNION ALL "
            "SELECT 'project', id, name, deleted_at FROM projects WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC"
        )
        now = time.time()
        found = [
            {
                "kind": row["kind"],
                "id": row["id"],
                "name": row["name"],
                "at": row["deleted_at"],
                "left": max(1, math.ceil((row["deleted_at"] + KEEP_DELETED - now) / DAY)),
            }
            for row in rows
        ]
        return {"days": KEEP_DELETED // DAY, "deleted": found}

    def forget(self, id: str | None = None) -> None:
        """For good, and at once: one of them, or all."""
        if id and not any(one["id"] == id for one in self.as_data()["deleted"]):
            raise NotFound(id)
        self._clear(time.time() + DAY, id)

    def tidy(self) -> None:
        """Lets go of what was deleted long ago. A computer can run for weeks, so this isn't only done at the start."""
        self._clear(time.time() - KEEP_DELETED)
        self.end_temporary(before=time.time() - SILENT)
        self.files.clear_unused()

    def end_temporary(self, chat: str | None = None, before: float | None = None) -> None:
        """Temporary chats are gone at once when they end, without a way back: one of them, those that nobody wrote in
        since [before], or all."""
        rows = self.store.all(
            "SELECT id FROM chats WHERE kind = ? AND (? IS NULL OR id = ?) AND (? IS NULL OR updated_at < ?)",
            TEMPORARY, chat, chat, before, before,
        )  # fmt: skip
        for row in rows:
            # What was looked up says what the chat was about. What was changed elsewhere stays changed, so the person
            # can still see it in the activity.
            self.store.run("DELETE FROM actions WHERE chat = ? AND NOT changes", row["id"])
            self.store.run("UPDATE chats SET deleted_at = ? WHERE id = ?", time.time(), row["id"])
            self._clear(time.time() + DAY, row["id"])
            self.hub.tell("chat_gone", chat=row["id"])
        if rows:
            self.store.settle()

    def _clear(self, before: float, id: str | None = None) -> None:
        chosen = "deleted_at < ? AND (? IS NULL OR id = ?)"
        files = self.store.all(
            "SELECT json_extract(data, '$.id') AS id FROM parts JOIN messages ON messages.id = message "
            f"WHERE parts.kind = 'file' AND chat IN (SELECT id FROM chats WHERE {chosen}) UNION "
            "SELECT json_extract(one.value, '$.id') FROM parts JOIN messages ON messages.id = message, "
            "json_each(data, '$.pictures') AS one WHERE parts.kind = 'action' "
            f"AND chat IN (SELECT id FROM chats WHERE {chosen}) UNION "
            "SELECT one.value FROM ahead, json_each(ahead.files) AS one "
            f"WHERE chat IN (SELECT id FROM chats WHERE {chosen}) UNION "
            f"SELECT file FROM project_files WHERE project IN (SELECT id FROM projects WHERE {chosen})",
            *(before, id, id) * 4,
        )
        with self.store.together():
            for table in ("chats", "projects"):
                self.store.run(f"DELETE FROM {table} WHERE {chosen}", before, id, id)
        self.files.forget([row["id"] for row in files if row["id"]])

    async def watch(self) -> None:
        while True:
            await asyncio.sleep(EVERY)
            try:
                self.tidy()
            except sqlite3.Error:  # such as a full disk. It is tried again in an hour
                log.exception("Couldn't clear what was deleted")
