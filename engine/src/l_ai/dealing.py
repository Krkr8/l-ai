"""What one reply does with the tools of the connectors: what may happen at once, what must wait.

The model only asks. Whether something happens is decided here and in `actions`, by code.
"""

import asyncio
import json
import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from . import dates, toolbox, topics
from .actions import meant
from .builtin import IDS, ONLY_HERE, PROGRAMS, SCREEN, WEB, Asker
from .checks import Checks
from .models import ToolCall, Turn
from .origins import words_of
from .own import NotThere
from .questions import ASKS_WHAT_WAS_DONE, asks_for_a_change
from .remarks import A_FILE, ONLY_ASKED, ONLY_BEFORE
from .toolbox import FIND, Usable, stems
from .words import plain

if TYPE_CHECKING:
    from .link import Outcome

ASKS = {SCREEN: "screen", PROGRAMS: "program"}  # each time, whoever wants it
MOST_CARDS = 10  # in one reply
MOST_WORDS = 300  # that are marked on a card
ID = re.compile(r"(?:^|[_-])(?:ids?|key|uuid)$|I[dD]s?$")


class Dealing(Checks):
    """Belongs to one reply, from its first word to its last, also when days lie in between."""

    async def deal(self, text: str, calls: list[ToolCall], replay: Any, suggest: Any) -> bool:
        """Does what may be done at once. True when something has to wait for the person."""
        used = {call.id for kept in self.turns.of(self.message) for call in kept.turn.calls}
        fresh: list[ToolCall] = []
        for number, call in enumerate(calls):
            if call.id in used or any(call.id == other.id for other in fresh):
                call = replace(call, id=f"{call.id}_{len(used) + number}")
            fresh.append(call)
        self.turns.keep(self.message, Turn("assistant", text, calls=tuple(fresh), replay=replay))
        await asyncio.gather(*(self._one(call, suggest) for call in fresh))
        return self.actions.open_in(self.message)

    def _answer(self, call: ToolCall, text: str, failed: bool = False, **more: Any) -> None:
        self.turns.keep(self.message, Turn("tool", text, answers=call.id, failed=failed), **more)

    async def _one(self, call: ToolCall, suggest: Any) -> None:
        values = call.values()
        if values is None:
            return self._answer(call, "The values were not valid JSON. Try again.", True)
        if call.name == "suggest_for_main_file":
            return self._answer(call, *suggest(values))
        if call.name == FIND.name:
            return self._find(call, str(values.get("what") or ""))
        offered = self.offer.by_name.get(call.name)
        # Asked again at this moment: the person may have turned it off, and the server may have changed it.
        usable = self.connectors.find_usable(offered.connector, offered.name) if offered else None
        if offered is None or usable is None or usable.print != offered.print:
            return self._answer(call, f"There is no tool called {call.name}.", True)
        if usable.private and self.away:
            return self._answer(call, "This connector works only with models on the person's computer.", True)
        values = dates.put_right(values, usable.inputs, self.when.date())
        values, wrong = toolbox.checked(values, usable.inputs)
        if wrong:
            return self._answer(call, f"Nothing was sent, because the values don't fit: {wrong}", True)
        if usable.connector == WEB and self._is_a_file(str(values.get("address") or "")):
            return self._answer(call, A_FILE, True)
        if doubt := self._guessed(usable, values) or self._odd_date(usable, values) or self._made_up(usable, values):
            return self._answer(call, doubt, True)
        more: dict[str, Any] = {}
        if usable.connector in IDS and self.connectors.own:
            try:
                values, more = await self.connectors.own.before(usable.name, values)
            except NotThere as problem:
                return self._answer(call, f"Nothing was done. {problem}", True)
        mine = [row for row in self.actions.of(self.message) if row["connector"] == usable.connector]
        # After a change, the same list is another one. The change itself stays where it is, so nothing is done twice.
        changed = max((n for n, row in enumerate(mine) if row["changes"] and row["state"] == "done"), default=-1)
        since = mine if usable.changes else mine[changed + 1 :]
        if any(row["tool"] == usable.name and json.loads(row["input"]) == values for row in since):
            return self._answer(call, "You asked for exactly this before. Use what came out of it.", True)
        own = self.origins.results.get(usable.connector, [])
        if usable.changes:
            if self.no_to_looking() and not asks_for_a_change(self.said):
                return self._answer(call, ONLY_ASKED, True)
            if sum(row["changes"] for row in mine) >= MOST_CARDS:
                return self._answer(call, "That is enough for one reply. Tell the person what is left.", True)
            if usable.connector in IDS and topics.orders(usable.name, self.origins.person):
                return await self._look_up(call, usable, values, 0)  # it is what they just said, so a card adds nothing
            names = meant(values, reversed(own))
            names |= self._seen_elsewhere(usable, {name: values[name] for name in values if name not in names}, own)
            self.actions.add(
                usable, values, self.chat, self.message, call.id, "asking",
                meant=names, **self._about(usable, values, names), **self._worth_knowing(usable, values, names),
                **more,
            )  # fmt: skip
            return None
        why, spent = self._reason_to_ask(usable, values)
        if why and ASKS_WHAT_WAS_DONE.search(plain(self.said)):
            return self._answer(call, ONLY_BEFORE, True)
        if why and self.no_to_looking():
            return self._answer(call, "The person said no to looking something up. Answer without it.", True)
        if why:
            self.actions.add(usable, values, self.chat, self.message, call.id, "asking", why=why)
            return None
        await self._look_up(call, usable, values, spent)

    def _is_a_file(self, address: str) -> bool:
        kind, _, name = address.strip().rpartition("://")
        return kind.lower() == "file" or unquote(name).strip("/").casefold() in self.file_names

    async def _look_up(self, call: ToolCall, usable: Usable, values: dict[str, Any], spent: float) -> None:
        id = self.actions.add(usable, values, self.chat, self.message, call.id, "running", spent)
        try:
            outcome: Outcome = await self.connectors.call(usable, values, Asker(self.chat, self.away))
        except asyncio.CancelledError:
            self.actions.save(id, "stopped")
            raise
        self.actions.finish(id, outcome)
        row = self.actions.row(id)
        self._heard(usable.connector, self.actions.result(row))  # also what it said about an error
        text, failed = self.told(row)
        self._answer(call, text, failed, connector=usable.connector, private=bool(row["private"]))

    def _find(self, call: ToolCall, what: str) -> None:
        names = toolbox.find(self.offer.by_name, what)
        if not names:
            return self._answer(call, "No tool fits these words. Try others, or tell the person.", True)
        self.sticky = [*(name for name in self.sticky if name not in names), *names]
        lines = [
            f"- {name}: {toolbox.clipped(' '.join(self.offer.by_name[name].description.split()), 160)}"
            for name in names
        ]
        self._answer(call, "You can use these now:\n" + "\n".join(lines), found=names)
        self.choose(self.room)

    def _reason_to_ask(self, usable: Usable, values: dict[str, Any]) -> tuple[dict[str, Any] | None, float]:
        """A lookup sends words away. When the person can't know which ones, they see them first.

        Also how much it may say that nobody sees."""
        if usable.connector in ASKS:
            return {"what": ASKS[usable.connector]}, 0
        if usable.connector in ONLY_HERE:
            return None, 0  # these words go nowhere
        if usable.only_asked and not self._wants_search(usable) and not self._follows(usable, values):
            return {"what": "not_asked"}, 0
        doubt = self.origins.strange(usable.connector, values, usable.inputs, usable.description)
        if doubt.words is None:
            return None, doubt.bits
        return ({"what": "words", "words": doubt.words[:MOST_WORDS]} if doubt.words else {"what": "signs"}), 0

    def _follows(self, usable: Usable, values: dict[str, Any]) -> bool:
        """Whether a page is one that the person named, or that came out of a search with a yes in this reply."""
        address = values.get("address")
        if usable.connector != WEB or not isinstance(address, str) or self.wants_no_search():
            return False
        bare = re.sub(r"^https?://(?:www\.)?|[/#]+$", "", address.strip())
        if len(bare) > 3 and re.search(rf"(?<![\w.@-]){re.escape(bare)}(?![\w-])", self.said):
            return True
        said_yes = any(row["connector"] == WEB and row["state"] == "done" for row in self.actions.of(self.message))
        return said_yes and any(address.strip() in text for text in self.origins.results.get(WEB, []))

    def _about(self, usable: Usable, values: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
        """What the connector itself says about the tool, when something gets lost or the values are only a number."""
        gone = toolbox.removes(usable.name)
        unnamed = any(ID.search(name) and name not in names for name in values)
        about = toolbox.clipped(" ".join(usable.description.split()), 200) if gone or unnamed else ""
        return {**({"removes": True} if gone else {}), **({"about": about} if about else {})}

    def _seen_elsewhere(self, usable: Usable, values: dict[str, Any], own: list[str]) -> dict[str, str]:
        """The names of entries that only another chat has looked up, as they were the last time."""
        found: dict[str, str] = {}
        for name, value in values.items():
            if not ID.search(name) or not isinstance(value, str | int) or any(_has(text, value) for text in own):
                continue
            last = next((text for text in self.actions.said_by(usable.connector) if _has(text, value)), "")
            found |= meant({name: value}, [last])
        return found

    def _worth_knowing(self, usable: Usable, values: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
        """What a person should know before saying yes to a change, because it can't be seen from the values."""
        if self._unknown(usable, values):
            return {"why": {"what": "unknown"}}
        if toolbox.removes(usable.name) and any(ID.search(name) and name not in names for name in values):
            return {"why": {"what": "unnamed"}}
        words, where, _ = self.origins.elsewhere(values, usable.connector)
        if where is None:
            return {}
        return {"why": {"what": "elsewhere", "words": words[:MOST_WORDS], "from": self.name_of(where)}}

    def name_of(self, connector: str) -> str:
        """Of a connector, also one that was removed. "" stands for a file."""
        row = self.store.one(
            "SELECT connector_name FROM actions WHERE connector = ? ORDER BY created_at DESC", connector
        )
        return str(row["connector_name"]) if row else ""

    def source_of(self, line: str) -> dict[str, str]:
        """Where a line for the main file comes from, when it isn't what the person said."""
        _, where, most = self.origins.elsewhere(line)
        return {} if where is None or not most else {"from": self.name_of(where)}

    def _unknown(self, usable: Usable, values: dict[str, Any]) -> tuple[str, str] | None:
        """The number of an entry that stands in nothing the app has seen, with the name of the value."""
        about = usable.inputs.get("properties")
        about = about if isinstance(about, dict) else {}
        own = self.origins.results.get(usable.connector, [])
        known = "\n".join([*self.origins.person, *own, *self.origins.notes])
        for name, value in values.items():
            free = about.get(name)
            if not ID.search(name) or (isinstance(free, dict) and ("enum" in free or "const" in free)):
                continue
            for one in value if isinstance(value, list) else [value]:
                if not isinstance(one, str | int) or isinstance(one, bool) or not str(one).strip():
                    continue
                if not _has(known, one):
                    return name, str(one)
        return None

    def _guessed(self, usable: Usable, values: dict[str, Any]) -> str:
        """Says once when a change is about an entry whose number stands nowhere."""
        key = f"{usable.name} guessed"
        if not usable.changes or key in self.doubted or not (unknown := self._unknown(usable, values)):
            return ""
        self.doubted.add(key)
        return (
            f'Nothing was sent yet. The {unknown[0]} "{unknown[1][:60]}" is a guess: it stands in nothing that you '
            "looked up. Find the entry with a tool first, then call this again with what stands there."
        )

    def _made_up(self, usable: Usable, values: dict[str, Any]) -> str:
        """Says once when a change has texts that nobody asked for. Small models like to fill in everything."""
        key = f"{usable.name} made up"
        if not usable.changes or key in self.doubted:
            return ""
        about = usable.inputs.get("properties")
        about = about if isinstance(about, dict) else {}
        needed = usable.inputs.get("required")
        said = {stem for text in self.origins.person for stem in (*words_of(text), *stems(text))}
        odd = []
        for name, value in values.items():
            found = about.get(name)
            free: dict[str, Any] = found if isinstance(found, dict) else {}
            if not isinstance(value, str) or name in (needed if isinstance(needed, list) else []) or "enum" in free:
                continue
            if dates.is_date(name, free) or re.search(r"(?:^|[_-])(?:id|key|time)$|Id$", name):
                continue
            words = [word for word in words_of(value) if len(word) > 2 and not word.isdecimal()]
            if words and not any({word, *stems(word)} & said for word in words):
                odd.append(f'{name} "{value[:60]}"')
        if not odd:
            return ""
        self.doubted.add(key)
        return (
            f"Nothing was sent yet. The person said nothing about {', '.join(odd)}. Call it again without that, unless "
            "they clearly meant it."
        )

    def _odd_date(self, usable: Usable, values: dict[str, Any]) -> str:
        """Says once when a date fits nothing that was said. Models miscount days."""
        if not usable.changes or usable.name in self.doubted:
            return ""
        named = [one for one in dates.find(self.said, self.when.date()) if one.exact]
        odd = dates.in_values(values, usable.inputs) - self.known_dates
        if not named or not odd:
            return ""
        self.doubted.add(usable.name)
        said = "; ".join(f'"{one.words}" is {one.first} ({dates.DAYS[one.first.weekday()]})' for one in named[:4])
        sent = ", ".join(str(day) for day in sorted(odd))
        return f"Nothing was sent yet. You wrote {sent}, but {said}. Call it again with the right date."


def _has(text: str, number: str | int) -> bool:
    return re.search(rf"(?<!\w){re.escape(str(number))}(?!\w)", text) is not None
