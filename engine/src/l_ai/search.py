"""Finds words in everything: chats, what was said in them, files, projects and the main file."""

import re
from typing import Any

from .files import OVER, SLICE
from .mainfile import MainFile
from .projects import Projects
from .store import Store
from .words import as_written, pieces, plain, wanted

MOST = 40
MOST_FILES = 20
AROUND = 150  # letters
INDEXED = 3  # letters: shorter words are not in an index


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
            return {"chats": [], "messages": [], "files": [], "projects": [], "main": []}
        return {
            "chats": self._chats(words),
            "messages": self._messages(words),
            "files": self._files(words),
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
        long = [word for word in words if len(word) >= INDEXED]
        tests, values = [], []
        if long:
            tests.append("said.id IN (SELECT rowid FROM said_index WHERE said_index MATCH ?)")
            values.append(" AND ".join(map(_quoted, long)))
        for word in words:
            if len(word) < INDEXED:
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

    def _files(self, words: list[str]) -> list[dict[str, Any]]:
        """Files with all the words, and the place where the most of them are close together."""
        long = [word for word in words if len(word) >= INDEXED]
        if not long:
            return []
        hits = " UNION ALL ".join(
            f"SELECT rowid, {n} FROM files_index WHERE files_index MATCH ?" for n in range(len(long))
        )
        rows = self.store.all(
            f"WITH hits (piece, word) AS ({hits}), "
            "slices AS (SELECT file, at, count(*) AS there FROM hits JOIN file_pieces ON id = piece GROUP BY piece), "
            "whole AS (SELECT file FROM hits JOIN file_pieces ON id = piece GROUP BY file "
            "HAVING count(DISTINCT word) = ?) "
            # The first of the best slices, and the name only when nothing else is as good.
            "SELECT file, at, max(there * 10000000 - iif(at < 0, 9000000, at)), files.name, files.hash "
            "FROM slices JOIN files ON files.id = file WHERE file IN whole GROUP BY file "
            "ORDER BY files.created_at DESC",
            *map(_quoted, long), len(long),
        )  # fmt: skip
        found: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row["hash"] in found or not (place := self._place(row["file"])):
                continue
            only_named = all(word in plain(row["name"]) for word in words)
            if place["message"] and only_named and row["at"] < 0:
                continue  # its message is found by that
            text = row["name"] if row["at"] < 0 else self._slice(row["file"], row["at"])
            if all(f" {word}" in plain(text) for word in words if len(word) < INDEXED):
                found[row["hash"]] = {
                    "file": row["file"], "name": row["name"], **place, "pieces": pieces(text, words),
                }  # fmt: skip
            if len(found) == MOST_FILES:
                break
        return list(found.values())

    def _slice(self, file: str, at: int) -> str:
        """With some words around it, for when the place is at its end."""
        start = max(0, at - AROUND)
        row = self.store.one(
            "SELECT substr(text, ?, ?) AS text FROM files WHERE id = ?",
            start + 1, at - start + SLICE + OVER + AROUND, file,
        )  # fmt: skip
        assert row is not None
        return str(row["text"])

    def _place(self, file: str) -> dict[str, Any] | None:
        """Where the file is used: its project, or the newest message with it."""
        if row := self.store.one(
            "SELECT projects.id, projects.name FROM project_files JOIN projects ON projects.id = project "
            "WHERE file = ? AND deleted_at IS NULL",
            file,
        ):
            return {"project": row["id"], "chat": None, "message": None, "title": row["name"]}
        if row := self.store.one(
            "SELECT messages.id, chat, title FROM parts JOIN messages ON messages.id = message "
            "JOIN chats ON chats.id = chat WHERE parts.kind = 'file' AND json_extract(data, '$.id') = ? "
            "AND chats.deleted_at IS NULL ORDER BY shown DESC, messages.created_at DESC LIMIT 1",
            file,
        ):
            return {"project": None, "chat": row["chat"], "message": row["id"], "title": row["title"]}
        return None

    def _main(self, words: list[str]) -> list[dict[str, Any]]:
        lines = (line.strip() for line in self.main.text.split("\n"))
        return [{"pieces": pieces(line, words)} for line in lines if all(word in plain(line) for word in words)][:5]


def _quoted(word: str) -> str:
    return '"' + word.replace('"', '""') + '"'


def _as_read(found: list[list[str | bool]]) -> list[list[str | bool]]:
    """Without the Markdown signs that nobody sees in the chat itself."""
    read: list[list[str | bool]] = []
    for at, (text, hit) in enumerate(found):
        # What was searched for stands beside it, so the piece begins or ends within a line.
        before, after = "x" if at and found[at - 1][1] else "", "x" if at + 1 < len(found) and found[at + 1][1] else ""
        shown = str(text) if hit else SIGNS.sub("", f"{before}{text}{after}")[len(before) :]
        read.append([shown[: len(shown) - len(after)] if after and not hit else shown, hit])
    return read
