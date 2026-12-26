"""Which tools of the connectors go along with one reply, and which can't be used now."""

from datetime import date, datetime
from typing import Any

from . import dates, tongues, toolbox, topics
from .actions import Actions
from .builtin import APPS, CALENDAR, CHATS, COMPUTER, FILES, IDS, MODELS_TOOL, PROGRAMS, REMINDERS, SCREEN, SUMS, WEB
from .chats import Chats
from .connectors import Connectors
from .connectors import is_the_web as _is_the_web
from .models import Tool
from .origins import Origins, asks_for_search, forbids_search, names_the_web, only_asks_if_it_can
from .questions import ASKS_IF_IT_CAN, THEIRS, asks_how_many
from .remarks import CANT_SEARCH, quoted
from .store import Store
from .toolbox import Usable
from .turns import Turns
from .words import LATE, is_about_their_day, names_it, plain

QUIET = (COMPUTER, SUMS, SCREEN, APPS, PROGRAMS)  # nobody's memory: nothing that the person wants to know stands there
BY_NAME = (WEB, FILES, CHATS, CALENDAR)  # of L-Ai's own tools, those that people speak of as places


def speaks_of(text: str, one: Usable) -> bool:
    """Whether a text names this connector. "Your computer" alone isn't "Computer specs" yet."""
    if one.connector in IDS:
        return all(names_it(text, word) for word in one.connector_name.split())
    return names_it(text, one.connector_name)


def _own_words(name: str) -> list[str]:
    """The words of a connector's name that say which one it is: "Exa" of "Web search with Exa"."""
    return [word for word in name.split() if plain(word).strip() not in ("search", "with", "for", "the", "and")]


class Reach:
    """What can be used for one reply. Each of the classes on top of it adds one topic; `Dealing` is the whole."""

    def __init__(
        self,
        store: Store,
        chats: Chats,
        connectors: Connectors,
        actions: Actions,
        turns: Turns,
        chat: str,
        message: str,
    ) -> None:
        self.store = store
        self.chats = chats
        self.connectors = connectors
        self.actions = actions
        self.turns = turns
        self.chat = chat
        self.message = message
        self.away = True
        self.sees = False  # whether the model can look at pictures
        self.allowed: list[str] | None = None
        self.said = ""  # the newest message of the person
        self.reminded = False  # once in a reply, that a change was asked for
        self.count: dict[str, Any] | None = None  # what the app says when the model can't count
        self.with_files = False  # whether files came along with it
        self.in_files = False  # whether it is about something that stands in the files of the project
        self.file_names: set[str] = set()  # of all files that the model got to read
        self.when = datetime.now()
        self.origins = Origins()
        self.known_dates: set[date] = set()
        self.sticky: list[str] = []
        self.offer = toolbox.Offer((), {}, False)
        self.room = 0
        self.doubted: set[str] = set()

    @property
    def names(self) -> str:
        """The connectors of the person. What L-Ai brings along is told in other words."""
        theirs = (one for one in self.offer.by_name.values() if one.connector not in IDS)
        return ", ".join(dict.fromkeys(f'"{one.connector_name}"' for one in theirs))

    @property
    def built_in(self) -> set[str]:
        """The ids of the tools that L-Ai brings along and that go with this answer."""
        return {one.connector for one in self.offer.by_name.values()} & set(IDS)

    def choose(self, room: int) -> None:
        """Picks the tools that go along, for a model that has [room] tokens for them."""
        self.room = room
        usable = self.connectors.usable(self.allowed, self.away)
        if self.no_to_looking() and not any(self._wants_search(one) for one in usable):
            # Each of these would only lead to the same question again.
            usable = [one for one in usable if one.changes or not one.only_asked]
        if words := forbids_search(self.said):
            usable = [one for one in usable if one.changes or not self._is_meant(one, words)]
        if self.elsewhere():
            usable = []
        if only_asks_if_it_can(self.said):  # a small model would search for anything, just to show it
            usable = []
        if (self.with_files or self.in_files) and not asks_for_search(self.said) and not names_the_web(self.said):
            # What somebody asks about a file stands in the file. Each of these would bring a card for nothing.
            usable = [one for one in usable if one.changes or not one.only_asked]
        # Nobody here can tell what a message in Spanish is about, so the model decides.
        unread = tongues.is_another(self.origins.person)
        usable = [
            one for one in usable if self.fits(one.connector) or (unread and (one.connector != SCREEN or self.sees))
        ]
        if not topics.about_models(self.origins.person):  # or a small model tells about them to everybody
            usable = [one for one in usable if one.name != MODELS_TOOL or one.connector != COMPUTER]
        self.offer = toolbox.offer(usable, room, self.said, self.sticky)

    def fits(self, connector: str) -> bool:
        """Whether one of L-Ai's own tools has to do with what the person says. A small model would look at the computer
        after every "hello"."""
        if connector == SCREEN and not self.sees:
            return False
        if connector == CALENDAR and self.asks_for_their_day():
            return True
        if connector == COMPUTER and topics.asks_what_it_can(self.said):
            return True
        return topics.about(connector, self.origins.person)

    def tools(self) -> tuple[Tool, ...]:
        return self.offer.tools

    def silent(self) -> list[tuple[str, str, str]]:
        """The connectors that can't be used now, as (what is wrong, id, name)."""
        off = [("is_off", *one) for one in self.connectors.turned_off(self.allowed)]
        off += [("waits", *one) for one in self.connectors.waiting(self.allowed)]
        return off + [("not_here", *one) for one in self.connectors.left_out(self.allowed)]

    def elsewhere(self) -> list[tuple[str, str, str]]:
        """Those of them that the person speaks of, and of none that works. Nothing is looked for or done in another
        place then: a note for one app would end up as a task in the other, or in a search of the web.

        "What do I have to do tomorrow?" speaks of the task list without its name. Somebody who hears "nothing" then
        misses what is due."""
        silent = self.silent()
        usable = self.connectors.usable(self.allowed, self.away) if silent else []
        if any(speaks_of(self.said, one) for one in usable):
            return []
        if meant := [one for one in silent if names_it(self.said, one[2])]:
            return meant
        if not self.asks_for_their_day():
            return []
        days = self.connectors.with_days()
        return [] if any(one.connector in days for one in usable) else [one for one in silent if one[1] in days]

    def asks_for_their_day(self) -> bool:
        asks = plain(self.said)
        named = bool(dates.find(self.said, self.when.date()))
        about = is_about_their_day(self.said) or asks_how_many(self.said)
        return about or bool(LATE.search(asks) or (named and THEIRS.search(asks)))

    def no_to_looking(self) -> bool:
        """Whether the person said no to a lookup in this reply. One no is enough."""
        return any(row["state"] == "no" and not row["changes"] for row in self.actions.of(self.message))

    def can_change(self) -> bool:
        return any(usable.changes for usable in self.offer.by_name.values())

    def can_search(self) -> bool:
        usable = self.connectors.usable(self.allowed, self.away)
        return any(one.only_asked or _is_the_web(one.connector_name) for one in usable)

    def _cant_search(self) -> str:
        """Why the web can't be searched for this answer. "" when it can."""
        if self.can_search():
            return ""
        silent = [name for _, _, name in self.silent() if _is_the_web(name)]
        return CANT_SEARCH.format(why=f", because {quoted(silent)} can't be used now" if silent else "")

    def can_be_used(self) -> str:
        """The connectors that somebody asks about and that work now. From earlier answers a model believes that one is
        still off."""
        if not ASKS_IF_IT_CAN.search(plain(self.said)):
            return ""
        web = names_the_web(self.said)
        return quoted(dict.fromkeys(
            one.connector_name for one in self.connectors.usable(self.allowed, self.away)
            if (one.connector in BY_NAME or one.connector not in IDS)
            and (names_it(self.said, one.connector_name)
                 or (web and (one.only_asked or _is_the_web(one.connector_name))))
        ))  # fmt: skip

    def wants_no_search(self) -> bool:
        return forbids_search(self.said) != ""

    def _is_meant(self, usable: Usable, words: str) -> bool:
        """Whether "don't search the web" is about this connector."""
        web = _is_the_web(usable.connector_name)
        named = any(names_it(words, word) for word in _own_words(usable.connector_name))
        others = self._places()
        if (
            not named
            and not names_the_web(words)
            and any(names_it(words, one) for one in others if one != usable.connector_name)
        ):
            return False
        return named or web or usable.only_asked

    def _places(self) -> set[str]:
        """The names of what a search can be about: the person's connectors, their files, their calendar."""
        usable = self.connectors.usable(self.allowed, self.away)
        return {one.connector_name for one in usable if one.connector in BY_NAME or one.connector not in IDS}

    def _wants_search(self, usable: Usable) -> bool:
        """Whether the person told it to search there. "Search my tasks" is no order to send that to the web."""
        if not asks_for_search(self.said):
            return False
        own = _own_words(usable.connector_name)
        if any(names_it(self.said, word) for word in own) or names_the_web(self.said):
            return True
        others = self._places()
        return not any(names_it(self.said, name) for name in others - {usable.connector_name})

    def _about_days(self) -> set[str]:
        """The connectors that can tell what is due, and those that the person names."""
        named = {
            one.connector for one in self.connectors.usable(self.allowed, self.away)
            if names_it(self.said, one.connector_name)
        }  # fmt: skip
        reminders = {one.connector for one in self.offer.by_name.values()} & {REMINDERS}
        return self.connectors.with_days() | named | reminders
