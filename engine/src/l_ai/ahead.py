"""The next message, written while a reply is still being written.

It waits in the database until `replies` sends it, so it is there on every device and after a restart.
"""

import json
from typing import Any

from .chats import LONGEST, MOST_FILES, MOST_QUOTES
from .files import Files
from .hub import Hub
from .store import Store


class TooMuch(Exception):
    """More than one message can hold."""


class Ahead:
    def __init__(self, store: Store, hub: Hub, files: Files) -> None:
        self.store = store
        self.hub = hub
        self.files = files

    def kept(self, chat: str) -> dict[str, Any] | None:
        row = self.store.one("SELECT * FROM ahead WHERE chat = ?", chat)
        if row is None:
            return None
        return {
            "text": row["text"],
            "files": json.loads(row["files"]),
            "quotes": json.loads(row["quotes"]),
            "key": row["sent_key"],
        }

    def as_data(self, chat: str) -> dict[str, Any] | None:
        kept = self.kept(chat)
        if kept is None:
            return None
        return {
            "text": kept["text"],
            "files": [self.files.brief(one) for one in kept["files"]],
            "quotes": kept["quotes"],
        }

    def add(self, chat: str, text: str, files: list[str], quotes: list[dict[str, str]], key: str) -> None:
        """Keeps it, below what waits already. The same [key] never counts twice."""
        before = self.kept(chat) or {"text": "", "files": [], "quotes": [], "key": ""}
        if before["key"] == key:
            return
        text = "\n\n".join(one for one in (before["text"], text.strip()) if one)
        files = list(dict.fromkeys([*before["files"], *files]))
        quotes = [*before["quotes"], *quotes]
        if len(text) > LONGEST or len(files) > MOST_FILES or len(quotes) > MOST_QUOTES:
            raise TooMuch(chat)
        for file in files:
            self.files.row(file)  # complains when it isn't there
        self.store.run(
            "INSERT OR REPLACE INTO ahead (chat, text, files, quotes, sent_key) VALUES (?, ?, ?, ?, ?)",
            chat, text, json.dumps(files), json.dumps(quotes), key,
        )  # fmt: skip
        self._tell(chat)

    def take(self, chat: str) -> dict[str, Any] | None:
        """It doesn't wait any more: it was sent, or the person took it back."""
        found = self.as_data(chat)
        if found:
            self.store.run("DELETE FROM ahead WHERE chat = ?", chat)
            for file in found["files"]:
                self.files.let_go(file["id"])  # as if it was just added, so that it isn't tidied away
            self._tell(chat)
        return found

    def _tell(self, chat: str) -> None:
        self.hub.tell("ahead", chat=chat, ahead=self.as_data(chat))
