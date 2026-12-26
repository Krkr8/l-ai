"""What was said between the model and the tools, as it is kept."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass

from .models import ToolCall, Turn
from .store import Store
from .words import MARKS

HIDDEN = re.compile(f"[{MARKS[MARKS.index(chr(0x200C)) :]}\u200b\ufeff\u00ad\U000e0000-\U000e007f]")


@dataclass(frozen=True)
class Kept:
    """One turn between the model and the tools, as it lies in the database."""

    turn: Turn
    connector: str | None
    private: bool
    found: tuple[str, ...]  # tools that were found for the model


class Turns:
    def __init__(self, store: Store) -> None:
        self.store = store

    def keep(self, message: str, turn: Turn, connector: str | None = None, private: bool = False,
             found: Iterable[str] = ()) -> None:  # fmt: skip
        data = {
            "calls": [[call.id, call.name, call.raw] for call in turn.calls],
            "answers": turn.answers,
            "failed": turn.failed,
            "replay": turn.replay,
            "found": list(found),
        }
        self.store.run(
            "INSERT INTO turns (message, role, text, data, connector, private) VALUES (?, ?, ?, ?, ?, ?)",
            message, turn.role, turn.text, json.dumps(data), connector, private,
        )  # fmt: skip

    def of(self, message: str) -> list[Kept]:
        found = []
        for row in self.store.all("SELECT * FROM turns WHERE message = ? ORDER BY id", message):
            data = json.loads(row["data"])
            turn = Turn(
                row["role"], row["text"], calls=tuple(ToolCall(*call) for call in data["calls"]),
                answers=data["answers"], failed=data["failed"], replay=data["replay"],
            )  # fmt: skip
            found.append(Kept(turn, row["connector"], bool(row["private"]), tuple(data["found"])))
        return found


def wrapped(where: str, tool: str, text: str) -> str:
    """A result inside marks that nothing in it can end, and without letters that nobody can see."""
    text = HIDDEN.sub("", text)
    text = "".join(letter if letter.isprintable() or letter in "\n\t" else " " for letter in text)
    text = re.sub(r"<(?=/?(?:result|file|main_file)\b)", "‹", text, flags=re.I)
    quiet = [re.sub(r'["<>\n]', "'", one) for one in (where, tool)]
    return f'<result from="{quiet[0]}" tool="{quiet[1]}">\n{text}\n</result>'
