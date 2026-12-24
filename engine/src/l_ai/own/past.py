"""Looks into earlier chats, for "what did we say about the trip?"."""

import re
from datetime import datetime
from typing import Any

from ..store import Store
from ..toolbox import SMALL
from ..words import plain
from . import NotThere

MOST = 8
AROUND = 260  # letters around a hit
PART = 12_000  # letters of one chat
# A reply that used something private, or was written by somebody who knew it, never leaves for a cloud.
OPEN_CHATS = (
    " AND NOT EXISTS (SELECT 1 FROM messages AS other WHERE other.chat = chats.id AND (other.private OR EXISTS "
    "(SELECT 1 FROM turns WHERE turns.message = other.id AND turns.private) OR EXISTS "
    "(SELECT 1 FROM actions WHERE actions.message = other.id AND actions.private)))"
)


def search(store: Store, words: str, now: str | None, cloud: bool) -> str:
    """[now] is the chat that this is asked in, which the model knows already."""
    wanted = [
        word for word in dict.fromkeys(re.findall(r"[^\W_]+", plain(words))) if word not in SMALL and len(word) > 1
    ]
    if not wanted:
        raise NotThere("There are no words to look for.")
    wanted = wanted[:8]
    score = " + ".join("(instr(said.plain, ?) > 0)" for _ in wanted)
    rows = store.all(
        f"SELECT * FROM (SELECT said.message, messages.chat, messages.role, messages.created_at AS at, chats.title, "
        f"{score} AS hits FROM said JOIN messages ON messages.id = said.message JOIN chats ON chats.id = messages.chat "
        f"WHERE chats.deleted_at IS NULL AND chats.id IS NOT ?{OPEN_CHATS if cloud else ''}) "
        "WHERE hits > 0 ORDER BY hits DESC, at DESC LIMIT 60",
        *wanted, now,
    )  # fmt: skip
    best = rows[0]["hits"] if rows else 0
    lines: list[str] = []
    seen: dict[str, int] = {}
    for row in rows:
        if row["hits"] < max(1, best - 1) or seen.get(row["chat"], 0) >= 2:
            continue
        seen[row["chat"]] = seen.get(row["chat"], 0) + 1
        who = "the person" if row["role"] == "person" else "you"
        when = datetime.fromtimestamp(row["at"]).strftime("%Y-%m-%d")
        lines.append(
            f'- Chat "{row["title"]}" (chat_id {row["chat"]}), {when}, {who}: {_around(store, row["message"], wanted)}'
        )
        if len(lines) >= MOST:
            break
    return "\n".join(lines) if lines else "Nothing found."


def _text(store: Store, message: str) -> str:
    row = store.one(
        "SELECT group_concat(text, char(10) ORDER BY position) AS text FROM parts WHERE message = ? AND kind IN "
        "('text', 'quote', 'facts')", message,
    )  # fmt: skip
    return str(row["text"] or "") if row else ""


def _around(store: Store, message: str, wanted: list[str]) -> str:
    text = " ".join(_text(store, message).split())
    if len(text) <= AROUND:
        return text
    said = plain(text)
    at = min((found for word in wanted if (found := said.find(word)) >= 0), default=0)
    first = max(0, at - AROUND // 3)
    return f"{'…' if first else ''}{text[first : first + AROUND]}…"


def read(store: Store, chats: Any, id: str, cloud: bool) -> str:
    row = store.one(
        f"SELECT id, title FROM chats WHERE id = ? AND deleted_at IS NULL{OPEN_CHATS if cloud else ''}", id.strip()
    )
    if row is None:
        raise NotThere("There is no chat with this id. Search for it first.")
    said, size = [], 0
    for one in reversed(chats.path(row["id"])):
        text = _text(store, one["id"]).strip()
        if not text:
            continue
        who = "The person" if one["role"] == "person" else "You"
        said.append(f"{who}, {datetime.fromtimestamp(one['created']):%Y-%m-%d %H:%M}:\n{text[:4000]}")
        size += min(len(text), 4000)
        if size > PART:
            said.append("[The beginning was left out.]")
            break
    return f'Chat "{row["title"]}":\n\n' + "\n\n".join(reversed(said))
