"""Whether the last words of a reply can stay.

Models say that something was done, looked up or isn't there when nobody has looked. Then they hear why that isn't so.
"""

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from . import dates, facts, toolbox
from .builtin import IDS, REMINDERS, WEB
from .claims import (
    DENIES,
    DOESNT_KNOW,
    HONEST,
    NO_ACCESS,
    NO_RESULT,
    NONE_AT_ALL,
    ONE,
    OUT_OF_REACH,
    SAYS_IT_CANT,
    TURN_IT_ON,
    called_late,
    claims_a_change,
    claims_a_lookup,
    claims_it_can_search,
    claims_it_saved,
    claims_it_searched,
    claims_it_wrote,
    claims_to_know,
    claims_what_was_refused,
    found_none,
    is_raw,
    promises_more,
    says_none_is_late,
    says_nothing_is_there,
    says_what_is_there,
    tells_a_number,
)
from .connectors import is_the_web as _is_the_web
from .questions import (
    MINE,
    ONLY_HOW_MANY,
    OWN_DAY,
    WANTS_RAW,
    WHAT_WAS_DONE,
    asks_beside_an_order,
    asks_how_many,
    asks_to_remember,
    gives_an_order,
    the_count,
)
from .reach import QUIET, speaks_of
from .remarks import (
    EMPTY_SEARCH,
    IT_IS_ON,
    IT_WORKS,
    LOOK_FIRST,
    NEVER_LOOKED,
    NO_TOOL,
    NOT_ANSWERED,
    NOT_CHANGED,
    NOT_DONE,
    NOT_EMPTY,
    NOT_LATE,
    NOT_LATER,
    NOT_LOOKED,
    NOT_NAMED,
    NOT_NOTHING,
    NOT_OFFERED,
    NOT_OVERDUE,
    NOT_RAW,
    NOT_SAVED,
    NOT_SEEN,
    NOTHING_LOOKED_UP,
    PART_OF_IT,
    SAID_NO,
    STILL_TO_DO,
    WRONG_COUNT,
    WRONG_VALUES,
    quoted,
)
from .seen import FROM, ISO_DAY, Seen, dated, first_day
from .toolbox import FIND
from .words import COUNTS, LATE, is_about_their_day, plain


class Checks(Seen):
    """Whether the words of one reply can stay."""

    def untrue(self, text: str) -> tuple[str, str]:
        """What the model hears when its last words can't stay, and what to do if it says so again: "note" tells the
        person that nothing was changed, "drop" leaves only the card, which says it right, "cut" takes out the sentences
        that nobody can know, "unseen" tells that nothing was looked up, "count" lets the app say the number, "broken"
        is no answer."""
        if is_raw(text) and not WANTS_RAW.search(plain(self.said)):
            return NOT_RAW, "broken"
        if self.only_says_so(text):
            return NOT_DONE, "note"
        if not text.strip():
            only_looked = bool(self._lookups()) and not self._changes()
            lost = only_looked or (self._refused() and asks_beside_an_order(self.said))
            return (self._miscounted(text) or NOT_ANSWERED, "count") if lost else ("", "")
        if any(name in text and name not in self.said for name in ("suggest_for_main_file", FIND.name)):
            return NOT_NAMED, ""
        if self._suggested() and claims_it_saved(text):
            return NOT_SAVED, "drop"
        if not self._suggested() and claims_it_wrote(text):
            return NOT_OFFERED, "note"
        if not self.reminded and self._left_undone(text):
            self.reminded = True
            return STILL_TO_DO, ""
        for says, why in self._groundless():
            if says(text):
                return why, "cut"
        if not self._lookups() and SAYS_IT_CANT.search(plain(text)) and (names := self.can_be_used()):
            return IT_WORKS.format(names=names), ""
        if not self._lookups() and (names := self._called_off(text)):
            return IT_IS_ON.format(names=names), ""
        if self.no_to_looking() and NO_ACCESS.search(plain(text)):
            return SAID_NO, ""
        if (row := self._only_wrong_values()) and OUT_OF_REACH.search(plain(text)):
            return WRONG_VALUES.format(name=row["connector_name"], said=self.actions.result(row)[:300]), ""
        if self.saw_only_a_part() and not HONEST.search(plain(text)):
            return PART_OF_IT, "unseen"
        if right := self._miscounted(text):
            return right, "count"
        if self._searched_in_vain() and not NO_RESULT.search(plain(text)):
            return EMPTY_SEARCH, "in_vain"
        if self._gives_up(text):
            return self._look_first(), ""
        if self._hides_that_nobody_looked(text) and (why := self._day_unseen()):
            return why, "unseen"
        if DENIES.search(plain(text)) and not claims_it_searched(text) and (done := self.what_was_looked_up(True)):
            return NOT_NOTHING.format(done=done), ""
        if wrong := self._wrongly_late(text):
            return wrong, ""
        if promises_more(text) and not self._reminds():
            return NOT_LATER, ""
        if says_none_is_late(text) and self._only_ahead():
            return NOT_OVERDUE, ""
        if LATE.search(plain(self.said)) and LATE.search(plain(text)) and self._only_from_a_day():
            return NOT_OVERDUE, ""
        if self._found_only_nothing() and NONE_AT_ALL.search(plain(text)):
            return NOT_EMPTY, ""
        return "", ""

    def counts_itself(self, text: str) -> dict[str, Any] | None:
        """What the app says when these words don't tell the right number, and somebody asked for it."""
        return self.count if self._miscounted(text) else None

    def without_groundless(self, text: str) -> str:
        """The answer without the sentences that nobody can know."""
        tests = [says for says, _ in self._groundless()]
        parts = re.findall(r"[^.!?؟\n]*(?:[.!?؟]+(?=\s|$)[ \t]*|\n+|$|[.!?؟]+)", text)
        return re.sub(r"\n{3,}", "\n\n", "".join(one for one in parts if not any(says(one) for says in tests))).strip()

    def tells_why(self) -> bool:
        """Whether the chat shows already why nothing was looked up: a card with No, or a line about a connector."""
        return bool(self._lookups() or self._refused() or self.elsewhere())

    def mistaken_for_a_change(self) -> bool:
        """Asks once in a reply whether a line for the main file wasn't meant for a connector."""
        if "main file" in self.doubted or not self.can_change() or asks_to_remember(self.said):
            return False
        self.doubted.add("main file")
        return True

    def only_says_so(self, text: str) -> bool:
        """The model says that it changed something, but it never even tried."""
        if not self.can_change() or not claims_a_change(text) or self._suggested():
            return False
        return not any(row["changes"] for row in self.actions.of(self.message))

    def _suggested(self) -> bool:
        return any(part["kind"] == "suggestion" for part in self.chats.message(self.message)["parts"])

    def _groundless(self) -> list[tuple[Callable[[str], bool], str]]:
        """What can't be said in this answer, because nobody has looked, and what the model hears then."""
        found: list[tuple[Callable[[str], bool], str]] = []
        if self._refused():
            found.append((claims_what_was_refused, f"{NOT_CHANGED}\n{self._on_the_whole()}".strip()))
        if self.saw_only_a_part():
            found.append((tells_a_number, PART_OF_IT))
        if self._never_looked():
            found.append((claims_a_lookup, NEVER_LOOKED))
        elif not any(row["state"] != "no" for row in self._lookups()) and not WHAT_WAS_DONE.search(plain(self.said)):
            off = self.connectors.switched_off(self.allowed)
            why = NOT_LOOKED.format(names=quoted(off)) if off else self._nothing_came() or self._look_first()
            found.append((claims_a_lookup, why))
        if why := self._cant_search():
            found.append((claims_it_can_search, why))
        if self.asks_for_their_day() and (why := self._day_unseen()):
            found.append((says_nothing_is_there, why))
            if self.elsewhere():
                found.append((claims_to_know, why))
            if asks_how_many(self.said):
                found.append((tells_a_number, why))
        elif why := self._nothing_came():
            found.append((found_none, why))
        return found

    def _left_undone(self, text: str) -> bool:
        """Whether the model found what was to be changed, and then called nothing for it."""
        if not self.can_change() or self._changes() or not gives_an_order(self.said) or re.search(r"[?؟]\s*$", text):
            return False
        looked = [row for row in self._lookups() if row["state"] == "done"]
        can = {one.connector for one in self.offer.by_name.values() if one.changes}
        return any(row["connector"] in can and not toolbox.found_nothing(self.actions.result(row)) for row in looked)

    def _searched_in_vain(self) -> bool:
        """Whether the web was searched for this answer, and brought nothing at all."""
        rows = [row for row in self._lookups() if row["state"] == "done"]
        if not rows or not all(_is_the_web(row["connector_name"]) for row in rows):
            return False
        return all(toolbox.found_nothing(self.actions.result(row)) for row in rows)

    def _called_off(self, text: str) -> str:
        """The connectors that work, while the answer says that they are off or have to be switched on."""
        said = [one for one in map(plain, re.split(r"[.!?؟\n]+", text)) if TURN_IT_ON.search(one)]
        return quoted(dict.fromkeys(
            one.connector_name for one in self.connectors.usable(self.allowed, self.away)
            if any(speaks_of(sentence, one) for sentence in said)
        ))  # fmt: skip

    def _only_wrong_values(self) -> Any:
        """The last lookup, when each one of this reply came back with "there is no such category" or the like."""
        rows = self._lookups()
        return rows[-1] if rows and all(row["state"] == "refused" for row in rows) else None

    def _miscounted(self, text: str) -> str:
        """The right count, when the answer to a plain "how many tasks are left?" has only other numbers."""
        asked = the_count(self.said)
        words = [word for one in asked for word in plain(one).split()]
        if not asked or not all(map(ONLY_HOW_MANY.fullmatch, words)) or not self._asks_for_all():
            return ""
        rows = [
            row for row in self._whole_lists()
            if all(value in ("open", "all") for value in json.loads(row["input"]).values() if isinstance(value, str))
        ]  # fmt: skip
        if len({row["connector"] for row in rows}) != 1:
            return ""
        there = [one for one in facts.entries(self.actions.result(rows[-1]), "") or [] if not one.done]
        told = {COUNTS.get(word) or (int(word) if word.isdecimal() else 0) for word in plain(text).split()} - {0}
        if (
            not there
            or len(there) in told
            or (len(there) == 1 and ONE.search(plain(text)))
            or HONEST.search(plain(text))
        ):
            return ""
        self.count = {"what": "counted", "name": rows[-1]["connector_name"], "count": len(there)}
        return WRONG_COUNT.format(right=self._on_the_whole())

    def _hides_that_nobody_looked(self, text: str) -> bool:
        """An answer about somebody's own day has to say so, in whatever words it says the rest: "Overdue: None"."""
        if not self.asks_for_their_day():
            return False
        if says_what_is_there(text):
            return True
        said = plain(self.said)
        own = is_about_their_day(self.said) or LATE.search(said) or OWN_DAY.search(said)
        return bool(own and self.connectors.with_days() and not HONEST.search(plain(text)))

    def _look_first(self, days: str = "") -> str:
        """What the model hears when it could have looked, or that it can't."""
        can = [
            one for one in self.offer.by_name.values()
            if not one.changes and one.connector not in QUIET
            and not (days and one.connector in IDS and one.connector not in self._about_days())
            and (one.connector != WEB or self._wants_search(one))
        ]  # fmt: skip
        names = quoted(dict.fromkeys(one.connector_name for one in can))
        if can and not self.no_to_looking():
            return LOOK_FIRST.format(names=names, days=days)
        return NOTHING_LOOKED_UP if self.built_in and not self.names else NO_TOOL

    def _gives_up(self, text: str) -> bool:
        """ "I don't know your garage code", when it could have looked in the notes."""
        if self._lookups() or self.origins.files or self.wants_no_search() or not re.search(r"[?؟]", self.said):
            return False
        can = any(
            not one.changes and not one.only_asked and one.connector not in QUIET for one in self.offer.by_name.values()
        )
        return can and bool(MINE.search(plain(self.said)) and DOESNT_KNOW.search(plain(text)))

    def _day_unseen(self) -> str:
        """Why nobody can say what is there on the days that the person asks about.

        "" when somebody can: it was looked up now or earlier today, or it stands in what the person told or gave."""
        silent = self.elsewhere()
        if self._told_now() or (silent and self.told_before()):
            return ""
        if silent:
            return NOT_SEEN.format(why=f"{quoted(name for _, _, name in silent)} can't be used now")
        if why := self._nothing_came():
            return why
        asked = self._asked_days()
        rows = [row for row in self._seen_today() if row["connector"] in self._about_days()]
        if not asked:
            return "" if rows else self._look_first(" ")
        unseen = [(first, last) for first, last in asked if not any(self._covers(row, first, last) for row in rows)]
        if not unseen:
            return ""
        names = [dates.named(a) if a == b else f"{dates.named(a)} to {dates.named(b)}" for a, b in unseen]
        return self._look_first(f" ({', '.join(names)})")

    def _wrongly_late(self, text: str) -> str:
        """What the model hears when it calls something overdue that is due today or later."""
        today = self.when.date()
        rows = [row for row in self.actions.of(self.message) if row["state"] == "done" and not row["changes"]]
        found = [one for row in rows for one in dated(self.actions.result(row), row["connector_name"])]
        late = {one.title for one in found if one.day and one.day < today}
        ahead = {one.title for one in found if one.day and one.day >= today} - late
        wrong = called_late(text, ahead, today)
        if not wrong:
            return ""
        return NOT_LATE.format(late=quoted(sorted(late)) or "nothing", ahead=quoted(wrong))

    def _only_from_a_day(self) -> bool:
        rows = [one for one in self.actions.of(self.message) if one["state"] == "done" and not one["changes"]]
        return bool(rows) and all(first_day(one) for one in rows)

    def _found_only_nothing(self) -> bool:
        """Whether everything in this reply was a search for some words, and found nothing."""
        rows = [one for one in self.actions.of(self.message) if one["state"] == "done" and not one["changes"]]
        return bool(rows) and all(self._free(one) and toolbox.found_nothing(self.actions.result(one)) for one in rows)

    def _only_ahead(self) -> bool:
        """Whether everything that was looked up now begins today or later, so nothing overdue can be in it."""
        looked = [one for one in self.actions.of(self.message) if one["state"] == "done" and not one["changes"]]
        today = datetime.now().date().isoformat()
        return bool(looked) and all(
            any(FROM.search(name) and ISO_DAY.match(str(value)) and str(value)[:10] >= today for name, value in values)
            for values in (json.loads(one["input"]).items() for one in looked)
        )

    def _reminds(self) -> bool:
        """Whether a reminder was set in this chat, or could be. Then "I'll remind you" is true."""
        rows = [row for one in self.chats.path(self.chat) for row in self.actions.of(one["id"])]
        return any(row["connector"] == REMINDERS and row["state"] == "done" for row in rows)
