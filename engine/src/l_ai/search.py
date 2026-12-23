"""Finds words in everything: chats, what was said in them, projects and the main file."""

import re
from typing import Any

from .mainfile import MainFile
from .projects import Projects
from .store import Store
from .words import as_written, pieces, plain, wanted

MOST = 40


SIGNS = re.compile(
    r"\*\*|~~|`|(?<!\S)(?:#{1,6}|\*) (?!\d)|"
    r"(?<![\w*])\*(?=\w)|(?<=[\w.!?,:)])\*(?![\w*])|"  # around slanted words
    r"\\(?=[$*_~`#\[\]])"
)


class Search:
    def __init__(self, store: Store, projects: Projects, main: MainFile) -> None:
        self.store = store
        self.projects = projects
        self.main = main

    def find(self, query: str) -> dict[str, Any]:
        words = wanted(query)
        if not words:
            return {"chats": [], "messages": [], "projects": [], "main": []}
        return {
            "chats": self._chats(words),
            "messages": self._messages(words),
            "projects": [
                {"id": one["id"], "pieces": pieces(one["name"], words)}
                for one in self.projects.all()
                if all(word in plain(one["name"]) for word in words)
            ],
            "main": self._main(words),
        }

    def _chats(self, words: list[str]) -> list[dict[str, Any]]:
        rows = self.store.all("SELECT id, title FROM chats WHERE deleted_at IS NULL ORDER BY updated_at DESC")
        found = []
        for row in rows:
            title = plain(row["title"])
            if all(word in title for word in words):
                begins = all(f" {word}" in title for word in words)
                found.append((not begins, {"id": row["id"], "pieces": pieces(row["title"], words)}))
        return [one for _, one in sorted(found, key=lambda one: one[0])[:MOST]]

    def _messages(self, words: list[str]) -> list[dict[str, Any]]:
        long = [word for word in words if len(word) >= 3]  # shorter ones are not in the index
        tests, values = [], []
        if long:
            tests.append("said.id IN (SELECT rowid FROM said_index WHERE said_index MATCH ?)")
            values.append(" AND ".join('"' + word.replace('"', '""') + '"' for word in long))
        for word in words:
            if len(word) < 3:
                # One or two letters are in nearly every text. Only words that begin with them help.
                tests.append("instr(said.plain, ?) > 0")
                values.append(f" {word}")
        score = " + ".join("(instr(said.plain, ?) > 0)" for _ in words)
        rows = self.store.all(
            f"SELECT said.message, {score} AS begins FROM said JOIN messages ON messages.id = said.message "
            f"JOIN chats ON chats.id = messages.chat WHERE {' AND '.join(tests)} AND chats.deleted_at IS NULL "
            "ORDER BY begins DESC, messages.created_at DESC LIMIT ?",
            *[f" {word}" for word in words], *values, MOST,
        )  # fmt: skip
        return [self._message(row["message"], words) for row in rows]

    def _message(self, id: str, words: list[str]) -> dict[str, Any]:
        row = self.store.one(
            "SELECT messages.chat, messages.role, messages.created_at, chats.title, group_concat(parts.text, char(10) "
            "ORDER BY parts.position) AS text FROM messages JOIN chats ON chats.id = messages.chat "
            "JOIN parts ON parts.message = messages.id AND parts.kind IN ('text', 'file', 'facts') "
            "WHERE messages.id = ?",
            id,
        )
        assert row is not None
        return {
            "id": id,
            "chat": row["chat"],
            "title": row["title"],
            "role": row["role"],
            "when": row["created_at"],
            "pieces": _as_read(pieces(row["text"], words)),
            "marks": as_written(row["text"], words),
        }

    def _main(self, words: list[str]) -> list[dict[str, Any]]:
        lines = (line.strip() for line in self.main.text.split("\n"))
        return [{"pieces": pieces(line, words)} for line in lines if all(word in plain(line) for word in words)][:5]


def _as_read(found: list[list[str | bool]]) -> list[list[str | bool]]:
    """Without the Markdown signs that nobody sees in the chat itself."""
    read: list[list[str | bool]] = []
    for at, (text, hit) in enumerate(found):
        # What was searched for stands beside it, so the piece begins or ends within a line.
        before, after = "x" if at and found[at - 1][1] else "", "x" if at + 1 < len(found) and found[at + 1][1] else ""
        shown = str(text) if hit else SIGNS.sub("", f"{before}{text}{after}")[len(before) :]
        read.append([shown[: len(shown) - len(after)] if after and not hit else shown, hit])
    return read
