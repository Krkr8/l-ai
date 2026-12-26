"""What was looked up and changed, and what waits for a yes.

A change happens only after a click on its card: one yes, one action, with exactly the values that stand there. They are
read from the database, where nobody can exchange them any more.
"""

import contextlib
import json
import re
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from .builtin import SCREEN, Asker
from .chats import Chats, NotFound
from .connectors import Connectors
from .origins import BUDGET, REFILL
from .store import Store, new_id
from .toolbox import Usable
from .words import visible

if TYPE_CHECKING:
    from .files import Files
    from .link import Outcome

SHOWN = 30_000  # letters of a result that are kept
OPEN = ("asking", "running")
IDS = re.compile(r"(?:^|[_-])id$|I[dD]$")
AGAIN = 24 * 60 * 60  # seconds in which the same change once more is worth a warning


class Actions:
    def __init__(self, store: Store, chats: Chats, connectors: Connectors) -> None:
        self.store = store
        self.chats = chats
        self.connectors = connectors
        self.files: Files | None = None

    def recover(self) -> None:
        """After a crash, nobody knows how a change ended that was on its way. It must not simply be done again."""
        for row in self.store.all("SELECT * FROM actions WHERE state = 'running'"):
            self.save(row["id"], "unsure" if row["changes"] else "stopped")
        self.store.run(
            "UPDATE messages SET state = 'interrupted' WHERE state = 'waiting' AND NOT EXISTS "
            "(SELECT 1 FROM actions WHERE message = messages.id AND state = 'asking')"
        )

    def row(self, id: str) -> Any:
        row = self.store.one("SELECT * FROM actions WHERE id = ?", id)
        if row is None:
            raise NotFound(id)
        return row

    def of(self, message: str) -> list[Any]:
        return self.store.all("SELECT * FROM actions WHERE message = ? ORDER BY created_at, rowid", message)

    def add(
        self,
        usable: Usable,
        values: dict[str, Any],
        chat: str,
        message: str,
        call: str,
        state: str,
        spent: float = 0,
        **more: Any,
    ) -> str:
        """Writes down what is about to happen, or to be asked, and shows it."""
        id, now, text = new_id(), time.time(), _json(values)
        if usable.changes and state == "asking" and (at := self._done_before(usable.connector, usable.name, values)):
            more["again"] = at
        data = {
            "action": id, "connector": usable.connector, "where": usable.connector_name, "tool": usable.name,
            "title": usable.title, "changes": usable.changes, "input": exact(values), "state": state, **more,
        }  # fmt: skip
        with self.store.together():
            part = self.chats.new_part(chat, message, "action", "", data)
            self.store.run(
                "INSERT INTO actions (id, connector, connector_name, tool, title, print, changes, input, chat, "
                f"message, part, call, state, created_at, private, spent) VALUES ({', '.join('?' * 16)})",
                id, usable.connector, usable.connector_name, usable.name, usable.title, usable.print, usable.changes,
                text, chat, message, part, call, state, now, usable.private, spent,
            )  # fmt: skip
        return id

    def _done_before(self, connector: str, tool: str, values: dict[str, Any]) -> float | None:
        """When exactly this change was made, or may have been, if that is not long ago."""
        earlier = self.store.all(
            "SELECT input, ifnull(finished_at, decided_at) AS at FROM actions WHERE connector = ? AND tool = ? "
            "AND state IN ('done', 'unsure', 'running') AND at > ? ORDER BY at DESC",
            connector, tool, time.time() - AGAIN,
        )  # fmt: skip
        return next((float(row["at"]) for row in earlier if json.loads(row["input"]) == values), None)

    def still_free(self, chat: str) -> float:
        """How many bits models may still choose by themselves in a chat, whichever version of it is shown."""
        events = [(row["created_at"], REFILL) for row in self.store.all(
            "SELECT created_at FROM messages WHERE chat = ? AND role = 'person'", chat)]  # fmt: skip
        for row in self.store.all("SELECT * FROM actions WHERE chat = ? AND NOT changes", chat):
            # After a yes, the person has seen what is sent.
            seen = row["decided_at"] is not None and row["state"] != "no"
            events.append((row["decided_at"], BUDGET) if seen else (row["created_at"], -row["spent"]))
        left = BUDGET
        for _, bits in sorted(events):
            left = min(BUDGET, left + bits)
        return left

    def save(self, id: str, state: str, text: str | None = None, problem: str | None = None) -> None:
        row = self.row(id)
        ended = None if state in OPEN else time.time()
        self.store.run("UPDATE actions SET state = ?, finished_at = ? WHERE id = ?", state, ended, id)
        part = self.store.one("SELECT data FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
        if part is None or row["message"] is None:
            return  # the chat is gone, only the activity is left
        if text:
            self.store.run("UPDATE parts SET text = ? WHERE id = ?", text[:SHOWN], row["part"])
        data = {**json.loads(part["data"]), "state": state}
        if problem:
            data["problem"] = problem
        self.chats.set_part(row["chat"], row["message"], row["part"], data)

    def finish(self, id: str, outcome: "Outcome") -> None:
        if outcome.pictures:
            self._keep_pictures(id, outcome.pictures)
        self.save(id, outcome.state, outcome.text, outcome.problem.code if outcome.problem else None)

    def result(self, row: Any) -> str:
        part = self.store.one("SELECT text FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
        return str(part["text"]) if part else ""

    def said_by(self, connector: str) -> list[str]:
        """What a connector answered lately, in all chats, the newest first."""
        rows = self.store.all(
            "SELECT parts.text FROM actions JOIN parts ON parts.id = actions.part AND parts.message = actions.message "
            "WHERE connector = ? AND state = 'done' ORDER BY actions.created_at DESC LIMIT 60", connector,
        )  # fmt: skip
        return [str(row["text"]) for row in rows]

    def problem(self, row: Any) -> str:
        part = self.store.one("SELECT data FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
        return str(json.loads(part["data"]).get("problem") or "") if part else ""

    # --- the person decides

    def claim(self, id: str, yes: bool) -> bool:
        """True for exactly one answer, however many devices send one at the same time."""
        row = self.row(id)
        if yes and row["changes"] and row["state"] == "asking":
            part = self.store.one("SELECT data FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
            data = json.loads(part["data"]) if part else {}
            at = self._done_before(row["connector"], row["tool"], json.loads(row["input"]))
            if at and at > (data.get("again") or 0) and row["message"]:
                # It was done while this card waited. The person should know that before a second time.
                self.chats.set_part(row["chat"], row["message"], row["part"], {**data, "again": at})
                return False
        changed = self.store.run_surely(
            "UPDATE actions SET state = ?, decided_at = ? WHERE id = ? AND state = 'asking'",
            "running" if yes else "no", time.time(), id,
        ).rowcount  # fmt: skip
        if changed != 1:
            return False
        self.save(id, "running" if yes else "no")
        return True

    def _keep_pictures(self, id: str, pictures: tuple[bytes, ...]) -> None:
        """What was on the screen, or what a connector sent, for the person and for the model."""
        row = self.row(id)
        part = self.store.one("SELECT data FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
        if part is not None and self.files:
            name = "screen" if row["connector"] == SCREEN else visible(row["connector_name"])
            about = [self.files.keep_picture(name, one) for one in pictures]
            self.store.run(
                "UPDATE parts SET data = ? WHERE id = ?",
                _json({**json.loads(part["data"]), "pictures": about}),
                row["part"],
            )

    def pictures(self, row: Any) -> list[str]:
        """The ids of the pictures that an answer brought."""
        part = self.store.one("SELECT data FROM parts WHERE id = ? AND message = ?", row["part"], row["message"])
        return [one["id"] for one in json.loads(part["data"]).get("pictures", [])] if part else []

    async def carry_out(self, id: str) -> None:
        """After a yes. Everything is checked once more, because much can have happened since the card was shown."""
        from .link import LinkProblem, Outcome

        row = self.row(id)
        try:
            if problem := await self.connectors.look(row["connector"]):  # it may have become another tool
                self.save(id, "not_sent", problem=problem.code)
                return
            usable = self.connectors.find_usable(row["connector"], row["tool"])
            if usable is None or usable.print != row["print"]:
                self.save(id, "not_sent", problem=self.connectors.why_not(row["connector"], row["tool"]))
                return
            outcome = await self.connectors.call(usable, json.loads(row["input"]), Asker(row["chat"], away=False))
        except NotFound:
            self.save(id, "not_sent", problem="removed")
            return
        except Exception as error:
            outcome = Outcome("unsure", "", LinkProblem("broken", type(error).__name__))
        self.finish(id, outcome)

    def drop(self, chat: str) -> None:
        """The person wrote something else instead of deciding."""
        for row in self.store.all("SELECT id FROM actions WHERE chat = ? AND state = 'asking'", chat):
            self.save(row["id"], "dropped")
        for row in self.store.all("SELECT id FROM messages WHERE chat = ? AND state = 'waiting'", chat):
            with contextlib.suppress(NotFound):
                self.chats.finish(chat, row["id"], "done")

    def open_in(self, message: str) -> bool:
        return any(row["state"] in OPEN for row in self.of(message))

    # --- looking back

    def activity(self, before: float | None = None, most: int = 60) -> list[dict[str, Any]]:
        rows = self.store.all(
            "SELECT actions.*, chats.title AS chat_title, chats.deleted_at, parts.data FROM actions "
            "LEFT JOIN chats ON chats.id = chat "
            "LEFT JOIN parts ON parts.id = actions.part AND parts.message = actions.message "
            "WHERE actions.created_at < ? ORDER BY actions.created_at DESC LIMIT ?",
            before or time.time() + 1, most,
        )  # fmt: skip
        return [
            {
                "id": row["id"], "connector": row["connector"], "where": row["connector_name"], "tool": row["tool"],
                "title": row["title"],
                "changes": bool(row["changes"]), "input": exact(json.loads(row["input"])), "state": row["state"],
                "created": row["created_at"], "message": row["message"],
                "chat": None if row["deleted_at"] else row["chat"], "chat_title": row["chat_title"],
                "meant": (json.loads(row["data"]) if row["data"] else {}).get("meant") or {},
            }
            for row in rows
        ]  # fmt: skip


def _json(values: Any) -> str:
    return json.dumps(values, ensure_ascii=False, allow_nan=False)


def exact(value: Any) -> Any:
    """For the page, which can't count as far as the engine: long numbers as text, or their last digits change."""
    if isinstance(value, dict):
        return {name: exact(one) for name, one in value.items()}
    if isinstance(value, list):
        return [exact(one) for one in value]
    return str(value) if isinstance(value, int) and abs(value) > 2**53 else value


def meant(values: dict[str, Any], results: Iterable[str]) -> dict[str, str]:
    """What the numbers in some values stand for: `{"id": 13}` says nothing, "Call the plumber" does.

    The names come from what the same connector said before. When it used a number for two things, such as a task and a
    category, or for one without a name, nobody can say which one is meant, and the number has to speak for itself.
    """
    wanted = {
        name: str(value)
        for name, value in values.items()
        if isinstance(value, int | str) and not isinstance(value, bool) and IDS.search(name)
    }
    found: dict[str, set[str | None]] = {name: set() for name in wanted}
    if not wanted:
        return {}

    def look(thing: Any, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(thing, list):
            for one in thing:
                look(one, depth + 1)
        elif isinstance(thing, dict):
            called = next((thing[key] for key in ("title", "name", "subject", "summary") if thing.get(key)), None)
            for name, value in wanted.items():
                # "id" is the number of the thing itself. Others can be, or they point to something else.
                keys = [key for key, one in thing.items() if str(one) == value and (key == name or IDS.search(key))]
                if any(key in ("id", name) for key in keys):
                    found[name].add(called[:120] if isinstance(called, str) else None)
                elif keys and "id" not in thing:
                    found[name].add(None)
            for one in thing.values():
                look(one, depth + 1)

    for text in results:
        with contextlib.suppress(ValueError, RecursionError):
            look(json.loads(text))
    sure = {name: next(iter(names)) for name, names in found.items() if len(names) == 1}
    return {name: called for name, called in sure.items() if called}
