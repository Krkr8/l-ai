"""Chats, their messages and the versions of those messages."""

import json
import sqlite3
import time
from dataclasses import dataclass
from typing import Any, Literal

from .hub import Hub
from .store import Store, new_id
from .words import plain

Row = sqlite3.Row
State = Literal["writing", "waiting", "done", "stopped", "failed", "interrupted"]

KEEP_DELETED = 7 * 24 * 60 * 60  # seconds
TEMPORARY = "temporary"  # the kind of a chat that isn't kept
KEPT = "chats.deleted_at IS NULL AND chats.kind IS NOT 'temporary'"  # for whatever looks through all of them
LONGEST = 1_000_000  # letters in one message
MOST_FILES = 20  # along with one message
MOST_QUOTES = 20

# From the first message down, always following the version that is shown.
PATH = """
WITH RECURSIVE path (id, depth) AS (
  SELECT id, 0 FROM messages WHERE chat = ? AND parent IS NULL AND shown = 1
  UNION ALL
  SELECT m.id, depth + 1 FROM messages m JOIN path ON m.parent = path.id WHERE m.shown = 1
)
"""


class NotFound(Exception):
    pass


@dataclass(frozen=True)
class Kept:
    """All that a message says, to put it back when writing it once more went wrong."""

    parts: list[Row]
    turns: list[Row]
    finished: float
    usage: str | None = None

    def data(self, kind: str) -> Any:
        """What belongs to the first part of a kind. None when there is no such part."""
        return next((json.loads(part["data"]) for part in self.parts if part["kind"] == kind), None)


class Chats:
    """Changes are written first and told to the pages right after."""

    def __init__(self, store: Store, hub: Hub) -> None:
        self.store = store
        self.hub = hub

    def recover(self) -> None:
        """After a crash: nothing is being written any more, whatever the database says."""
        for row in self.store.all("SELECT id FROM messages WHERE state = 'writing'"):
            self.index(row["id"])
        self.store.run(
            "UPDATE messages SET state = 'interrupted', finished_at = ? WHERE state = 'writing'", time.time()
        )

    # --- chats

    def briefs(self) -> list[dict[str, Any]]:
        rows = self.store.all(
            "SELECT * FROM chats WHERE deleted_at IS NULL ORDER BY pinned_at IS NULL, pinned_at, updated_at DESC"
        )
        busy: dict[str, set[str]] = {}
        for one in self.store.all("SELECT chat, state FROM messages WHERE state IN ('writing', 'waiting') AND shown"):
            busy.setdefault(one["chat"], set()).add(one["state"])
        return [self._brief(row, busy.get(row["id"], set())) for row in rows]

    def _brief(self, row: Row, busy: set[str]) -> dict[str, Any]:
        return {
            "id": row["id"],
            "title": row["title"],
            "project": row["project"],
            "model": row["model"],
            "think": None if row["think"] is None else bool(row["think"]),
            "pinned": row["pinned_at"] is not None,
            "archived": row["archived_at"] is not None,
            "today": row["kind"] == "today",
            "temporary": row["kind"] == TEMPORARY,
            "updated": row["updated_at"],
            "writing": "writing" in busy,
            "waiting": "waiting" in busy,
        }

    def row(self, chat: str) -> Row:
        row = self.store.one("SELECT * FROM chats WHERE id = ? AND deleted_at IS NULL", chat)
        if row is None:
            raise NotFound(chat)
        return row

    def brief(self, chat: str) -> dict[str, Any]:
        states = self.store.all(
            "SELECT state FROM messages WHERE chat = ? AND state IN ('writing', 'waiting') AND shown", chat
        )
        return self._brief(self.row(chat), {one["state"] for one in states})

    def tell_chat(self, chat: str) -> None:
        self.hub.tell("chat", chat=self.brief(chat))

    def create(
        self,
        model: str | None = None,
        project: str | None = None,
        think: bool | None = None,
        kind: str | None = None,
        title: str = "",
    ) -> str:
        chat, now = new_id(), time.time()
        self.store.run(
            "INSERT INTO chats (id, title, titled_by, model, project, think, kind, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            chat, title, "person" if title else "nobody", model, project, think, kind, now, now,
        )  # fmt: skip
        self.tell_chat(chat)
        return chat

    def change(self, chat: str, **values: Any) -> None:
        self.row(chat)
        self._change(chat, values)
        self.tell_chat(chat)

    def _change(self, chat: str, values: dict[str, Any]) -> None:
        allowed = {"title", "titled_by", "project", "model", "think", "pinned_at", "archived_at"}
        assert values.keys() <= allowed, values
        # What is pinned stands on top of the list, and what is archived isn't in it.
        for one, other in (("pinned_at", "archived_at"), ("archived_at", "pinned_at")):
            if values.get(one):
                values = {**values, other: None}
        names = ", ".join(f"{name} = ?" for name in values)
        self.store.run(f"UPDATE chats SET {names} WHERE id = ?", *values.values(), chat)

    def delete(self, chat: str) -> None:
        """Out of sight, and gone for good some time later, so that it can be taken back."""
        self.row(chat)
        self._delete(chat)
        self.hub.tell("chat_gone", chat=chat)

    def _delete(self, chat: str) -> None:
        self.store.run("UPDATE chats SET deleted_at = ? WHERE id = ?", time.time(), chat)

    def restore(self, chat: str) -> None:
        self._restore(chat)
        self.tell_chat(chat)

    def _restore(self, chat: str) -> None:
        # There is one chat for today. When a new one was begun in the meantime, the old one comes back as a usual chat.
        self.store.run(
            "UPDATE chats SET kind = NULL WHERE id = ? AND EXISTS "
            "(SELECT 1 FROM chats WHERE kind = 'today' AND deleted_at IS NULL)", chat,
        )  # fmt: skip
        self.store.run("UPDATE chats SET deleted_at = NULL WHERE id = ?", chat)

    def several(self, chats: list[str], deleted: bool | None, **values: Any) -> int:
        """Changes, deletes or restores all of these at once, and tells about it once. Says how many there were.

        One that is gone or stands somewhere else in the meantime is no reason to leave the others."""
        there = {
            row["id"]
            for row in self.store.all(
                "SELECT id FROM chats WHERE kind IS NULL AND (deleted_at IS NOT NULL) = ? "
                "AND id IN (SELECT value FROM json_each(?))", deleted is False, json.dumps(chats),
            )
        }  # fmt: skip
        with self.store.together():
            for chat in there:
                if deleted is None:
                    self._change(chat, values)
                else:
                    (self._delete if deleted else self._restore)(chat)
        gone = sorted(there) if deleted else []
        self.hub.tell("chats", chats=[self.brief(chat) for chat in there if not deleted], gone=gone)
        return len(there)

    def open(self, chat: str) -> dict[str, Any]:
        """Everything a page needs to show a chat, and the number of the last event that is part of it."""
        return {"chat": self.brief(chat), "messages": self.path(chat), "now": self.hub.now}

    # --- messages

    def path(self, chat: str) -> list[dict[str, Any]]:
        """The messages that are shown, in order, each with its parts and its versions."""
        rows = self.store.all(PATH + "SELECT messages.* FROM path JOIN messages USING (id) ORDER BY depth", chat)
        parts: dict[str, list[dict[str, Any]]] = {}
        for part in self.store.all(
            PATH + "SELECT parts.* FROM path JOIN parts ON parts.message = path.id ORDER BY parts.position",
            chat,
        ):
            parts.setdefault(part["message"], []).append(_part(part))
        versions: dict[str | None, list[str]] = {}
        for row in self.store.all("SELECT id, parent FROM messages WHERE chat = ? ORDER BY created_at, rowid", chat):
            versions.setdefault(row["parent"], []).append(row["id"])
        return [_message(row, parts.get(row["id"], []), versions[row["parent"]]) for row in rows]

    def message(self, message: str) -> dict[str, Any]:
        row = self.message_row(message)
        parts = self.store.all("SELECT * FROM parts WHERE message = ? ORDER BY position", message)
        versions = self.store.all(
            "SELECT id FROM messages WHERE chat = ? AND parent IS ? ORDER BY created_at, rowid",
            row["chat"], row["parent"],
        )  # fmt: skip
        return _message(row, [_part(part) for part in parts], [version["id"] for version in versions])

    def message_row(self, message: str) -> Row:
        row = self.store.one(
            "SELECT messages.* FROM messages JOIN chats ON chats.id = chat WHERE messages.id = ? "
            "AND deleted_at IS NULL",
            message,
        )
        if row is None:
            raise NotFound(message)
        return row

    def tell_message(self, message: str) -> None:
        found = self.message(message)
        self.hub.tell("message", chat=found["chat"], message=found)

    def last_shown(self, chat: str) -> str | None:
        row = self.store.one(PATH + "SELECT id FROM path ORDER BY depth DESC LIMIT 1", chat)
        return row["id"] if row else None

    def add(
        self,
        chat: str,
        parent: str | None,
        role: Literal["person", "assistant"],
        state: State,
        parts: list[tuple[str, str, Any]] | None = None,
        model: str | None = None,
        sent_key: str | None = None,
    ) -> str:
        """Adds a message as the shown version below [parent]. [parts] are (kind, text, data)."""
        message, now = new_id(), time.time()
        with self.store.together():
            self.store.run("UPDATE messages SET shown = 0 WHERE chat = ? AND parent IS ?", chat, parent)
            self.store.run(
                "INSERT INTO messages (id, chat, parent, role, state, model, sent_key, created_at, finished_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                message, chat, parent, role, state, model, sent_key, now, None if state == "writing" else now,
            )  # fmt: skip
            for position, (kind, text, data) in enumerate(parts or []):
                self._insert_part(message, position, kind, text, data)
            self.store.run("UPDATE chats SET updated_at = ? WHERE id = ?", now, chat)
            if role == "person":  # whoever writes in it isn't done with it
                self.store.run("UPDATE chats SET archived_at = NULL WHERE id = ?", chat)
            self.index(message)
        return message

    def keep(self, chat: str) -> None:
        """Makes a usual chat of a temporary one. From now on it is in the list, and can be found."""
        self.store.run("UPDATE chats SET kind = NULL WHERE id = ? AND kind = ?", chat, TEMPORARY)
        for row in self.store.all("SELECT id FROM messages WHERE chat = ? AND state != 'writing'", chat):
            self.index(row["id"])
        self.tell_chat(chat)

    def index(self, message: str) -> None:
        """Makes the words of a message findable, unless they are nobody's business."""
        if self.store.one(
            "SELECT 1 FROM messages JOIN chats ON chats.id = chat WHERE messages.id = ? AND kind = ?",
            message, TEMPORARY,
        ):  # fmt: skip
            return
        rows = self.store.all(
            "SELECT text FROM parts WHERE message = ? AND kind IN ('text', 'file', 'facts') ORDER BY position", message
        )
        words = plain("\n".join(row["text"] for row in rows))
        if words.strip():
            self.store.run(
                "INSERT INTO said (message, plain) VALUES (?, ?) "
                "ON CONFLICT (message) DO UPDATE SET plain = excluded.plain",
                message, words,
            )  # fmt: skip

    def _insert_part(self, message: str, position: int, kind: str, text: str, data: Any) -> int:
        row = self.store.run(
            "INSERT INTO parts (message, position, kind, text, data) VALUES (?, ?, ?, ?, ?)",
            message, position, kind, text, None if data is None else json.dumps(data),
        )  # fmt: skip
        assert row.lastrowid is not None
        return row.lastrowid

    def show(self, message: str) -> None:
        """Goes to another version. What was said after it comes back along with it."""
        row = self.message_row(message)
        with self.store.together():
            self.store.run("UPDATE messages SET shown = 0 WHERE chat = ? AND parent IS ?", row["chat"], row["parent"])
            self.store.run("UPDATE messages SET shown = 1 WHERE id = ?", message)
        self.tell_path(row["chat"])

    def reveal(self, message: str) -> str:
        """Makes sure that a message can be seen: it may belong to a version that isn't shown. Says in which chat."""
        row = self.message_row(message)
        chat, changed = str(row["chat"]), False
        with self.store.together():
            while True:
                if not row["shown"]:
                    self.store.run(
                        "UPDATE messages SET shown = 0 WHERE chat = ? AND parent IS ?", row["chat"], row["parent"]
                    )
                    self.store.run("UPDATE messages SET shown = 1 WHERE id = ?", row["id"])
                    changed = True
                if row["parent"] is None:
                    break
                row = self.message_row(row["parent"])
        if changed:
            self.tell_path(chat)
        return chat

    def tell_path(self, chat: str) -> None:
        """For changes of more than one message: the page gets the whole conversation again."""
        self.hub.tell("path", chat=chat, messages=self.path(chat))

    # --- what is being written

    def new_part(self, chat: str, message: str, kind: str, text: str = "", data: Any = None) -> int:
        row = self.store.one("SELECT count(*) AS count FROM parts WHERE message = ?", message)
        assert row is not None
        part = self._insert_part(message, row["count"], kind, text, data)
        self.hub.tell("part", chat=chat, message=message, part=self._read_part(part))
        return part

    def _read_part(self, part: int) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM parts WHERE id = ?", part)
        assert row is not None
        return _part(row)

    def write(self, chat: str, message: str, part: int, text: str) -> None:
        self.store.run("UPDATE parts SET text = text || ? WHERE id = ?", text, part)
        self.hub.tell("text", chat=chat, message=message, part=part, text=text)

    def set_part(self, chat: str, message: str, part: int, data: Any) -> None:
        self.store.run("UPDATE parts SET data = ? WHERE id = ?", json.dumps(data), part)
        self.hub.tell("part", chat=chat, message=message, part=self._read_part(part))

    def drop_part(self, message: str, part: int) -> None:
        """Takes back something that turned out to be wrong while the reply is still being written."""
        self.store.run("DELETE FROM parts WHERE id = ? AND message = ?", part, message)
        self.tell_message(message)

    def settle(self, message: str, part: int, text: str, step: int) -> None:
        """Exchanges the words of a part, or takes it out when there are none, and takes out [step]. All at once, so
        that nobody sees anything in between."""
        with self.store.together():
            if text:
                self.store.run("UPDATE parts SET text = ? WHERE id = ? AND message = ?", text, part, message)
            else:
                self.store.run("DELETE FROM parts WHERE id = ? AND message = ?", part, message)
            self.store.run("DELETE FROM parts WHERE id = ? AND message = ?", step, message)
        self.tell_message(message)

    def empty(self, message: str, keep: str) -> None:
        """Takes everything out of a message except parts of the kind [keep], to write it once more."""
        with self.store.together():
            self.store.run("UPDATE actions SET part = NULL WHERE message = ?", message)  # its number is given again
            self.store.run("DELETE FROM parts WHERE message = ? AND kind != ?", message, keep)
            self.store.run("DELETE FROM turns WHERE message = ?", message)
            self.store.run("UPDATE messages SET usage = NULL WHERE id = ?", message)

    def kept(self, message: str) -> Kept:
        return Kept(
            self.store.all("SELECT * FROM parts WHERE message = ? ORDER BY position", message),
            self.store.all("SELECT * FROM turns WHERE message = ? ORDER BY id", message),
            self.message_row(message)["finished_at"] or time.time(),
            self.message_row(message)["usage"],
        )

    def put_back(self, message: str, kept: Kept) -> None:
        """Without the notes, which were about the last try."""
        parts = [part for part in kept.parts if part["kind"] != "note"]
        with self.store.together():
            self.store.run("UPDATE actions SET part = NULL WHERE message = ?", message)
            self.store.run("UPDATE messages SET usage = ? WHERE id = ?", kept.usage, message)
            for table, rows in (("parts", parts), ("turns", kept.turns)):
                self.store.run(f"DELETE FROM {table} WHERE message = ?", message)
                for row in rows:
                    names = [name for name in row.keys() if name != "id"]  # noqa: SIM118
                    marks = ", ".join("?" * len(names))
                    values = (row[name] for name in names)
                    new = self.store.run(
                        f"INSERT INTO {table} ({', '.join(names)}) VALUES ({marks})", *values
                    ).lastrowid
                    if table == "parts" and row["kind"] == "action":
                        id = json.loads(row["data"])["action"]
                        self.store.run("UPDATE actions SET part = ? WHERE id = ?", new, id)
        self.tell_message(message)

    def begin_again(self, message: str) -> None:
        """A reply that waited, or broke off, goes on."""
        self.store.run(
            "UPDATE messages SET state = 'writing', problem = NULL, finished_at = NULL WHERE id = ?", message
        )
        self.tell_message(message)
        self.tell_chat(self.message_row(message)["chat"])

    def used(self, message: str, more: dict[str, float]) -> None:
        """Adds what one answer of the model took. A reply can need several, with a question to the person between.
        The time is only known when it is known of each."""
        so_far = json.loads(self.message_row(message)["usage"] or "{}")
        whole = {name: so_far.get(name, 0) + more.get(name, 0) for name in (so_far | more)}
        if any("seconds" not in one for one in (so_far, more) if one):
            whole.pop("seconds", None)
        self.store.run("UPDATE messages SET usage = ? WHERE id = ?", json.dumps(whole), message)

    def finish(self, chat: str, message: str, state: State, problem: Any = None) -> None:
        now = time.time()
        with self.store.together():
            self.store.run(
                "UPDATE messages SET state = ?, problem = ?, finished_at = ? WHERE id = ?",
                state, None if problem is None else json.dumps(problem), now, message,
            )  # fmt: skip
            self.store.run("UPDATE chats SET updated_at = ? WHERE id = ?", now, chat)
            self.index(message)
        self.tell_message(message)
        self.tell_chat(chat)


def _part(row: Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "text": row["text"],
        "data": json.loads(row["data"]) if row["data"] else None,
    }


def _message(row: Row, parts: list[dict[str, Any]], versions: list[str]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "chat": row["chat"],
        "parent": row["parent"],
        "role": row["role"],
        "state": row["state"],
        "problem": json.loads(row["problem"]) if row["problem"] else None,
        "model": row["model"],
        "private": bool(row["private"]),  # from a backup: it read something that stays on this computer
        "created": row["created_at"],
        "usage": json.loads(row["usage"]) if row["usage"] else None,
        "parts": parts,
        "versions": versions,
    }
