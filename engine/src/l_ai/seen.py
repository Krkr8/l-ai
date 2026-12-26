"""What was looked up for one reply: what the model hears about it, and which days it covers.

Small models count wrongly and take the wrong day, so the app works out what it can and says it beside a result.
"""

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any

from . import dates, facts, toolbox
from .context import shorten, tokens
from .models import Turn
from .origins import words_of
from .questions import (
    ABOUT_A_PLAN,
    ASKS_WHAT_WAS_DONE,
    EVERY,
    HOW_MANY_THERE,
    OTHER_THINGS,
    WHAT_IS_LEFT,
    asked_in,
    asks_beside_an_order,
    by_day,
    gives_an_order,
    the_count,
    told_in,
)
from .reach import Reach
from .remarks import (
    BESIDE_A_PLAN,
    LATE_BEFORE,
    NONE_BEFORE,
    NOT_SEEN,
    ON_THE_PLAN,
    PART_OF_IT,
    SOME_BEFORE,
    STAYS,
    STAYS_HERE,
    THE_REST,
    quoted,
)
from .toolbox import stems
from .turns import Kept, wrapped
from .words import LATE, plain

FROM = re.compile(
    r"(?:^|_)(?:from|after|since|start|min|gte)(?:$|_)|(?:From|After|Since|Start|Min)(?:$|[A-Z])", re.ASCII
)
ISO_DAY = re.compile(r"\d{4}-\d\d-\d\d")


class Seen(Reach):
    """What came back during one reply and before it, and what the model hears about it."""

    def take(self, message: str) -> None:
        """What came back during this reply or an earlier one, at once or after a yes. The model knows it."""
        for row in self.actions.of(message):
            self._heard(row["connector"], self.actions.result(row))
        for one in self.turns.of(message):
            self.sticky += [
                name for name in (*one.found, *(call.name for call in one.turn.calls)) if name not in self.sticky
            ]

    def _heard(self, connector: str, text: str) -> None:
        if text:
            self.origins.results.setdefault(connector, []).append(text)
            self.known_dates |= dates_in(text)

    def so_far(self, limit: int) -> list[Turn]:
        """The turns of this reply up to now, with what came out of everything that waited."""
        kept = self.turns.of(self.message)
        turns = self.answered(kept, self.message)
        budget = limit * 45 // 100
        sizes = [tokens(turn.text) for turn in turns if turn.role == "tool"]
        if sum(sizes) <= budget:
            return turns
        # The newest results matter most. The older ones share what is left.
        left, found = budget, []
        for turn in reversed(turns):
            if turn.role == "tool":
                most = max(150, left * 6 // 10)
                turn = replace(turn, text=shorten(turn.text, most))
                left = max(0, left - tokens(turn.text))
            found.append(turn)
        return found[::-1]

    def answered(self, kept: list[Kept], message: str) -> list[Turn]:
        """Every call needs an answer, also one that was interrupted."""
        given = {one.turn.answers for one in kept if one.turn.role == "tool"}
        rows = {row["call"]: row for row in self.actions.of(message)}
        turns: list[Turn] = []
        private = self.connectors.private() if self.away else set()
        for one in kept:
            # The person may have said "only with local models" after this was looked up.
            stays = self.away and (one.private or one.connector in private) and one.turn.role == "tool"
            turns.append(replace(one.turn, text=STAYS) if stays else one.turn)
            for call in one.turn.calls:
                if call.id not in given:
                    text, failed = self.told(rows.get(call.id))
                    turns.append(Turn("tool", text, answers=call.id, failed=failed))
        # The answers of one round stand together, right after it.
        order = {call.id: place for place, call in enumerate(c for turn in turns for c in turn.calls)}
        result: list[Turn] = []
        for turn in turns:
            if turn.role == "assistant":
                result.append(turn)
                mine = [call.id for call in turn.calls]
                result += sorted((one for one in turns if one.answers in mine and one.role == "tool"),
                                 key=lambda one: order[one.answers])  # fmt: skip
        return result

    def told(self, row: Any) -> tuple[str, bool]:
        """What the model hears about a change or a lookup that had to wait, and whether it failed."""
        if row is None:
            return "Nothing came back. It was interrupted.", True
        where, said = row["connector_name"], self.actions.result(row)
        if said and self.away and (row["private"] or row["connector"] in self.connectors.private()):
            said = STAYS
        result = wrapped(where, row["tool"], said) if said else ""
        match row["state"]:
            case "done":
                today = self.when.date()
                notes = [
                    dates.weekdays(said, today),
                    "" if row["changes"] else _after_looking(row, said, self._free(row), self._needed(row)),
                ]
                if LATE.search(plain(self.said)):
                    notes.insert(1, _what_is_late(said, where, today))
                    if first := self._hides_what_is_late(row):
                        notes.insert(1, LATE_BEFORE.format(day=first))
                if not row["changes"]:
                    notes.insert(1, self._on_named_days(row, said) or self._on_all(row, said))
                    if self.asks_for_their_day() and self._asks_about_a_plan():
                        notes.append(self.on_the_plan() or BESIDE_A_PLAN)
                return "\n".join(one for one in (result, *notes) if one) or "Done.", False
            case "no" if not row["changes"]:
                return (
                    "The person pressed No, so nothing was looked up. That was their decision and no error. Don't ask "
                    "for it again. Answer what you know yourself, as you would without any tool: what something "
                    "means, how something is done, ideas, sums. Only two kinds of things you don't know now: what "
                    "stands in the person's own lists, and what changes with time (who holds an office, prices, news, "
                    "weather, opening times). For those, say in one or two sentences that you didn't look it up, so "
                    "you can't say. Give no name and no number for them, not even an old one, and don't say that there "
                    "is nothing."
                ), False
            case "no":
                return (
                    "The person pressed No, so it didn't happen. That was their decision and no error, and nobody "
                    "else refused it. Accept that, and don't offer it again."
                    + (f" {THE_REST}" if asks_beside_an_order(self.said) else "")
                    + f"\n{PART_OF_IT if self.saw_only_a_part() else self._on_the_whole()}".rstrip()
                ), False
            case "dropped":
                return "The person didn't decide and went on. It didn't happen.", False
            case "refused":
                return (
                    f"{where} refused this. Nothing was changed. {result}{_why(self.actions.problem(row), where)}",
                    True,
                )
            case "not_sent":
                return (
                    f"This was not sent. Nothing was changed.{_why(self.actions.problem(row), where)} It isn't tried "
                    "again by itself: the person can ask again."
                ), True
            case "unsure" if self.actions.problem(row) == "said_error":
                return (
                    f"{where} answered with an error. {result}\nProbably nothing was changed, but that isn't certain. "
                    "Tell the person what it said. Only if it clearly names a wrong value, call the tool again with "
                    "the right one; the app asks the person again."
                ), True
            case "unsure" | "running" if row["changes"]:
                return (
                    f"Nobody can tell whether this went through. Never call it again by yourself. Tell the person to "
                    f"look in {where} before trying again."
                ), True
            case _:
                return "Nothing came back. It was interrupted.", True

    def _lookups(self) -> list[Any]:
        return [row for row in self.actions.of(self.message) if not row["changes"]]

    def _changes(self) -> list[Any]:
        return [row for row in self.actions.of(self.message) if row["changes"]]

    def _refused(self) -> bool:
        """Whether the person said no to every change of this reply."""
        return bool(self._changes()) and all(row["state"] == "no" for row in self._changes())

    def _needed(self, row: Any) -> list[str]:
        """The names of the values that the tool can't do without."""
        usable = self.connectors.find_usable(row["connector"], row["tool"])
        needed = usable.inputs.get("required") if usable else None
        return needed if isinstance(needed, list) else []

    def _free(self, row: Any) -> list[str]:
        """The names of the values with words of its own in them, not with days or a choice from a few."""
        usable = self.connectors.find_usable(row["connector"], row["tool"])
        about = usable.inputs.get("properties") if usable else None
        about = about if isinstance(about, dict) else {}
        return [
            name for name, value in json.loads(row["input"]).items()
            if isinstance(value, str) and not dates.ISO.search(value)
            and not (isinstance(about.get(name), dict) and "enum" in about[name])
        ]  # fmt: skip

    def _seen_today(self) -> list[Any]:
        """What was looked up in this chat since the day began."""
        return [
            row for one in self.chats.path(self.chat) for row in self.actions.of(one["id"])
            if row["state"] == "done" and not row["changes"]
            and datetime.fromtimestamp(row["created_at"]).date() >= self.when.date()
        ]  # fmt: skip

    def _covers(self, row: Any, first: date, last: date) -> bool:
        """Whether all of these days were asked for in a lookup."""
        values = json.loads(row["input"])
        for name, value in values.items():
            if ISO_DAY.match(str(value)):
                limit = str(value)[:10]
                if limit > str(first) if FROM.search(name) else limit < str(last):
                    return False
        # Words of the person's own ("dentist") are what they asked for. "Friday" or "tasks" in no title means nothing.
        # In "complete the dentist, and how many are left?" they stand in the other half.
        said = ". ".join(the_count(self.said)) if first == date.min and gives_an_order(self.said) else self.said
        own = {stem for word in words_of(dates.without(said, self.when.date())) for stem in (word, *stems(word))}
        return all(any({word, *stems(word)} & own for word in words_of(values[name])) for name in self._free(row))

    def _never_looked(self) -> bool:
        """Whether the person said no each time when something was to be looked up in this chat."""
        looked = [row for one in self.chats.path(self.chat) for row in self.actions.of(one["id"]) if not row["changes"]]
        return bool(looked) and all(row["state"] == "no" for row in looked)

    def _nothing_came(self) -> str:
        """Why nobody can say that there is nothing: each lookup of this reply was refused, or brought no answer."""
        looked = self._lookups()
        if not looked or any(row["state"] in ("done", "running", "asking") for row in looked):
            return ""
        if any(row["state"] == "no" for row in looked):
            return NOT_SEEN.format(why="the person said no to that")
        return NOT_SEEN.format(why=f"{looked[-1]['connector_name']} couldn't be reached")

    def _hides_what_is_late(self, row: Any) -> str:
        """The first day that was asked for, when nothing in this reply was looked up without one."""
        rows = [one for one in self.actions.of(self.message) if one["state"] == "done" and not one["changes"]]
        first = [first_day(one) for one in rows if one["connector"] == row["connector"]]
        return min(first) if first and all(first) else ""

    def _on_named_days(self, row: Any, said: str) -> str:
        """What is there on "Friday", when the person named that day. A small model takes the next one that has
        something, or says no and yes in one answer."""
        named = {
            (one.first, one.last) for one in dates.find(self.said, self.when.date()) if (one.last - one.first).days < 32
        }
        if days_between := dates.span(self.said, self.when.date()):
            named = {days_between}
        if (days := dates.limit(self.said, self.when.date())) is not None:  # "before Monday" isn't about Monday
            named = {(self.when.date(), self.when.date() + timedelta(days))}
        if not 0 < len(named) <= 5 or facts.entries(said, "") is None or self._free(row):
            return ""
        found, parts = dated(said, ""), []
        limits = [
            (FROM.search(name) is not None, str(value)[:10])
            for name, value in json.loads(row["input"]).items() if ISO_DAY.match(str(value))
        ]  # fmt: skip
        for first, last in sorted(named):
            if any(limit > str(first) if starts else limit < str(last) for starts, limit in limits):
                continue  # not all of it was asked for
            there = [one.title for one in found if one.day and first <= one.day <= last]
            when = f"on {dates.named(first)}"
            late = [one.title for one in found if one.day and one.day < first] if days is not None else []
            if late and not any(starts for starts, _ in limits):
                there, count = late + there, len(late) + len(there)
                when = f"up to {dates.named(last)}, {count} in all, and {quoted(late)} of them overdue"
            elif first != last:
                when = f"from {dates.named(first)} to {dates.named(last)}, {len(there)} in all"
            parts.append(f"{when}: {quoted(there) or 'nothing'}")
        return f"[Worked out by the app, for what the person asked: {'; '.join(parts)}.]" if parts else ""

    def _asked_days(self) -> list[tuple[date, date]]:
        """A list is read from today on: what was due before is another question."""
        today = self.when.date()
        if days := dates.span(self.said, today):
            return [days]
        found = dates.find(self.said, today)
        return [(max(one.first, today) if one.last >= today else one.first, one.last) for one in found]

    def _told_now(self) -> bool:
        """Whether the person told what is on those days themselves, or asks about a file or a plan of theirs."""
        if self.with_files or self._asks_about_a_plan():
            return True
        today = self.when.date()
        texts = [*map(told_in, self.origins.person), *self.origins.notes]
        told = [one for text in texts for one in dates.find(text, today)]
        return any(one.first <= last and first <= one.last for one in told for first, last in self._asked_days())

    def told_before(self) -> bool:
        """Whether a plan of several days stands in this chat."""
        return any(self._is_plan(text) for text in (*map(told_in, self.origins.person), *self.origins.files))

    def _is_plan(self, text: str) -> bool:
        return len({one.first for one in dates.find(text, self.when.date())}) > 1

    def _asks_about_a_plan(self) -> bool:
        in_it = self._is_plan(told_in(self.said))
        return in_it or (ABOUT_A_PLAN.search(plain(self.said)) is not None and self.told_before())

    def on_the_plan(self) -> str:
        """What the person's own plan has on the days they ask about. A small model puts Saturday's walk on Friday."""
        if not self._asks_about_a_plan():
            return ""
        today = self.when.date()
        plans = [text for text in map(told_in, self.origins.person) if self._is_plan(text)]
        asked = [one for part in asked_in(self.said) for one in dates.find(part, today)]
        if not plans or not asked or len(asked) > 7 or EVERY.search(plain(plans[-1])):
            return ""
        entries = by_day(plans[-1], today)
        parts = []
        for one in asked:
            if not one.exact:
                return ""
            there = [text for day, text in entries if day == one.first]
            parts.append(
                f"{dates.named(one.first)}: {quoted(there) or 'nothing stands there, so it is free in that plan'}"
            )
        return ON_THE_PLAN.format(days="; ".join(dict.fromkeys(parts)))

    def _asks_for_all(self) -> bool:
        """ "How many tasks are left?", without a day: only the whole list can tell."""
        asks, order, counts = plain(self.said), gives_an_order(self.said), ". ".join(the_count(self.said))
        if LATE.search(asks) or OTHER_THINGS.search(plain(counts)) or self.with_files:
            return False
        if (
            dates.find(counts, self.when.date()) if order else self._asked_days()
        ):  # "add it for tomorrow" asks for no day
            return False
        if dates.month(self.said, self.when.date()) or self.told_before() or dates.THIS_MONTH.search(asks):
            return False
        beside = (self._changes() or order) and asks_beside_an_order(self.said) and WHAT_IS_LEFT.search(asks)
        return bool(beside or HOW_MANY_THERE.search(asks))

    def saw_only_a_part(self) -> bool:
        """Whether nothing that was looked up since the last change shows the whole list, when that was asked for."""
        about = self._about_days()
        can = any(not one.changes and one.connector in about for one in self.offer.by_name.values())
        if not can or self.no_to_looking() or not self._asks_for_all():
            return False
        tried = [row for row in self._lookups() if row["connector"] in about and self.actions.problem(row)]
        return not tried and not self._whole_lists()

    def _whole_lists(self) -> list[Any]:
        """The lookups of today that show everything there is, without those from before a change."""
        about = self._about_days()
        rows = [row for one in self.chats.path(self.chat) for row in self.actions.of(one["id"])]
        changed = max((row["decided_at"] or 0 for row in rows if row["changes"] and row["state"] == "done"), default=0)
        return [
            row for row in self._seen_today()
            if row["connector"] in about and row["created_at"] >= changed
            and not self._needed(row) and self._covers(row, date.min, date.max)
        ]  # fmt: skip

    def _on_the_whole(self) -> str:
        """The count of a list that was looked up already, for whoever asks how many are left."""
        rows = self._whole_lists() if self._asks_for_all() else []
        return self._on_all(rows[-1], self.actions.result(rows[-1])) if rows else ""

    def _on_all(self, row: Any, said: str) -> str:
        """The whole list in order, for somebody who asks how many there are. A small model counts wrongly, and calls
        what is overdue "due in the future"."""
        if not self._asks_for_all() or self._free(row) or not self._covers(row, date.min, date.max):
            return ""
        found, today = [one for one in facts.entries(said, "") or [] if not one.done], self.when.date()
        if not found:
            return ""
        parts = {
            "overdue": [one for one in found if one.day and one.day < today],
            "due today": [one for one in found if one.day == today],
            "due later": [one for one in found if one.day and one.day > today],
            "without a date": [one for one in found if not one.day],
        }
        told = "; ".join(
            f"{name}: {len(those)}, {quoted(one.title for one in those)}" for name, those in parts.items() if those
        )
        return f"[Worked out by the app, for what the person asked: {len(found)} in all. {told}.]"

    def what_was_looked_up(self, only_when_sent: bool = False) -> str:
        """All that was looked up in this chat, for somebody who asks about it. A model remembers it wrongly."""
        if not ASKS_WHAT_WAS_DONE.search(plain(self.said)):
            return ""
        rows = [row for one in self.chats.path(self.chat) for row in self.actions.of(one["id"]) if not row["changes"]]
        kinds: dict[str, list[str]] = {}
        for row in rows:
            hidden = self.away and (row["private"] or row["connector"] in self.connectors.private())
            values = ", ".join(str(value)[:80] for value in json.loads(row["input"]).values())
            what = f"{row['connector_name']} ({STAYS_HERE if hidden else values or 'everything'})"
            kinds.setdefault({"done": "done", "no": "no"}.get(row["state"], "failed"), []).append(what)
        if only_when_sent and "done" not in kinds:
            return ""
        names = {"done": "sent and answered", "no": "never sent, because the person said no", "failed": "not answered"}
        parts = [f"{name}: {'; '.join(kinds[kind][-20:])}" for kind, name in names.items() if kind in kinds]
        return ". ".join(parts) or "nothing at all"


def first_day(row: Any) -> str:
    """From which day on a lookup asked, if it did. A day that is long over hides nothing."""
    values = json.loads(row["input"]).items()
    first = min(
        (str(value)[:10] for name, value in values if FROM.search(name) and ISO_DAY.match(str(value))), default=""
    )
    return first if first > str(date.today() - timedelta(60)) else ""


def dated(said: str, where: str) -> list[facts.Entry]:
    return [one for one in facts.entries(said, where) or [] if one.day and not one.done]


def _what_is_late(said: str, where: str, today: date) -> str:
    """Small models call a task of today or tomorrow overdue as soon as one in the list really is."""
    days = dates_in(said)
    if not days or min(days) >= today:
        return NONE_BEFORE if days else ""
    found = dated(said, where)
    late = [f"{quoted([one.title])} ({_ago(one.day, today)})" for one in found if one.day and one.day < today]
    ahead = [one.title for one in found if one.day and one.day >= today]
    return SOME_BEFORE.format(late=", ".join(late[:20]), ahead=quoted(ahead) or "nothing in this") if late else ""


def _ago(day: date, today: date) -> str:
    ago = (today - day).days
    return "due yesterday" if ago == 1 else f"due {ago} days ago, on {dates.named(day)}"


def _after_looking(row: Any, said: str, free: list[str], needed: list[str]) -> str:
    """Small models say "done" after a lookup, and give up when their words weren't found."""
    days = [str(value)[:10] for value in json.loads(row["input"]).values() if dates.ISO.search(str(value))]
    if toolbox.found_nothing(said) and days and not free:
        return (
            f"[Nothing is there for these days ({' to '.join(sorted(set(days)))}). That is the answer for them, so "
            "don't look again. If the person asked about them, say that nothing is there, and don't take another "
            "day for it.]"
        )
    if toolbox.found_nothing(said) and free and set(free) <= set(needed):
        return (
            "[Nothing was found for these words, but that doesn't mean that there is nothing at all. You can try once "
            "with one other word. Then say only that you found nothing about that.]"
        )
    if toolbox.found_nothing(said) and free:
        less = f"without {' and '.join(f'"{name}"' for name in free)}"
        return (
            f"[Nothing fits these values, but that doesn't mean that it isn't there: entries can be in another "
            f"language or use other words. Before you answer, call the same tool again {less} and look through what "
            "comes back.]"
        )
    if len(said) < 60 and not said.lstrip().startswith(("{", "[")):
        return (
            "[This is all that came back. If the answer isn't in it, say that nothing useful came back, and never fill "
            "it in yourself.]"
        )
    return "[This only looked something up. Nothing has been changed.]"


def _why(problem: str, where: str) -> str:
    said = {
        "sign_in": f" The person has to sign in to {where} first, in the settings under Connectors.",
        "sign_in_ended": f" The sign-in to {where} has ended. The person can sign in again in the settings.",
        "more_access": f" The sign-in to {where} doesn't allow this. The person can sign in again in the settings.",
        "unreachable": f" {where} can't be reached right now.",
        "slow": f" {where} didn't answer in time.",
        "removed": f" {where} was removed from L-Ai.",
        "switched_off": f" The person has switched {where} off.",
        "tool_off": f" The person has switched this tool of {where} off.",
        "tool_changed": f" {where} has changed this tool. The person has to look at it in the settings first.",
    }
    return said.get(problem, "")


def dates_in(text: str) -> set[date]:
    found = set()
    for match in dates.ISO.finditer(text):
        try:
            found.add(date(int(match[1]), int(match[2]), int(match[3])))
        except ValueError:
            continue
    return found
