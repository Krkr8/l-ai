"""What came out of lookups, as entries that code can count, sort and date.

Connectors answer in their own shapes. Here they become plain entries: a title, maybe a day and a time. Titles, dates
and counts in a scheduled message come only from here, never from a model.
"""

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from .dates import ISO
from .words import visible

TITLES = ("title", "name", "subject", "summary", "text", "content", "task", "event", "headline")
WHEN = re.compile(r"^(?:due|deadline|start|when|date|day|at|scheduled|begin|time)", re.I)
WHEN_ANY = re.compile(r"(?:due|deadline|start|when|date|day|begin|scheduled)", re.I)
NOT_WHEN = re.compile(
    r"(?:creat|updat|modif|chang|complet|done|finish|clos|end|until|added|seen|synced|birth|sent|received)", re.I
)
DUE = re.compile(r"due|deadline", re.I)
CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::\d\d(?:\.\d+)?)?$")
MOMENT = re.compile(r"^\d{4}-\d\d-\d\d[T ]\d\d:\d\d")
DONE_WORDS = {"done", "completed", "complete", "closed", "finished", "cancelled", "canceled", "archived", "resolved"}
DETAILS = ("priority", "category", "project", "list", "location", "place", "from", "sender", "tags")
BULLET = re.compile(r"^\s*(?:[-*•–]|\d{1,3}[.)])\s+(?:\[([ xX])\]\s*)?(.+)$")
LONGEST = 160  # letters of a title
SHOWN = 12  # entries of a group that stand in the message
MOST_SHOWN = 40  # when somebody asked about days with more than that
DEEPEST = 8


@dataclass(frozen=True)
class Entry:
    title: str
    source: str  # the name of the connector
    day: date | None = None
    time: str = ""
    done: bool = False
    done_on: date | None = None
    owed: bool = False  # something to be done, which doesn't go away when its day is over
    details: str = ""


@dataclass(frozen=True)
class Group:
    what: str  # overdue, today, next, undated, done
    entries: tuple[Entry, ...]


def entries(text: str, source: str) -> list[Entry] | None:
    """The entries in an answer. None when it isn't a list of things, but for example a text."""
    try:
        thing = json.loads(text)
    except (ValueError, RecursionError):
        return _lines(text, source)
    if isinstance(thing, str):
        return _lines(thing, source)
    lists = list(_lists(thing))
    if not lists:
        return None
    read = [[one for one in (_entry(item, source) for item in items) if one] for items in lists]
    # A list of categories says nothing about the day when there is also a list of things with dates.
    telling = [found for found in read if any(one.day or one.owed or one.done for one in found)]
    found = [one for group in telling or read for one in group]
    if not found and any(lists):
        return None
    return list(dict.fromkeys(found))


def _lists(thing: Any, depth: int = 0) -> Iterator[list[Any]]:
    if depth > DEEPEST:
        return
    if isinstance(thing, list):
        if not thing or any(isinstance(one, dict) and _title(one) for one in thing):
            yield thing  # what lies inside an entry belongs to it
            return
        for one in thing:
            yield from _lists(one, depth + 1)
    elif isinstance(thing, dict):
        for one in thing.values():
            yield from _lists(one, depth + 1)


def _title(thing: dict[str, Any]) -> str:
    low = {key.lower(): value for key, value in thing.items()}
    for name in TITLES:
        value = low.get(name)
        if isinstance(value, str) and value.strip():
            return clipped(visible(value))
    return ""


def clipped(text: str, most: int = LONGEST) -> str:
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "…"


def _entry(thing: Any, source: str) -> Entry | None:
    if not isinstance(thing, dict) or not (title := _title(thing)):
        return None
    found: list[tuple[int, str, date, str]] = []
    clock = ""
    for key, value in thing.items():
        name = re.sub(r"([a-z])([A-Z])", r"\1_\2", key)
        if NOT_WHEN.search(name) or (not WHEN_ANY.search(name) and not WHEN.search(name)):
            continue
        if isinstance(value, dict):  # as calendars do: {"start": {"dateTime": …}}
            value = value.get("dateTime") or value.get("date") or value.get("datetime")
        if not isinstance(value, str):
            continue
        if day := _moment(value):
            rank = 0 if DUE.search(name) else 1 if WHEN.search(name) else 2
            found.append((rank, name, *day))
        elif match := CLOCK.match(value.strip()):
            clock = clock or f"{int(match[1]):02}:{match[2]}"
    first = min(found, key=lambda one: one[0], default=None)
    status = str(thing.get("status") or thing.get("state") or "").lower()
    ticked = [key for key in ("done", "completed", "is_completed", "isCompleted", "finished") if thing.get(key) is True]
    ended = next(
        (
            moment[0]
            for key, value in thing.items()
            if re.search(r"complet|finish|done", key, re.I) and isinstance(value, str) and (moment := _moment(value))
        ),
        None,
    )
    details = [
        f"{key}: {', '.join(map(str, value)) if isinstance(value, list) else value}"
        for key, value in thing.items()
        if key.lower() in DETAILS and isinstance(value, str | int | list) and value not in ("", [], "normal")
    ]
    return Entry(
        title, source, first[2] if first else None, (first[3] or clock) if first else clock,
        bool(ticked) or status in DONE_WORDS or bool(ended), ended,
        bool(status or ticked or any(DUE.search(key) for key in thing)),
        clipped(visible("; ".join(details)), 120),
    )  # fmt: skip


def _moment(text: str) -> tuple[date, str] | None:
    """The day and the time of something like 2026-03-19T14:30:00Z, as it is here."""
    text = text.strip()
    try:
        if MOMENT.match(text):
            then = datetime.fromisoformat(text)
            if then.tzinfo:
                then = then.astimezone()
            return then.date(), "" if then.time() == datetime.min.time() and not then.tzinfo else f"{then:%H:%M}"
        return (date.fromisoformat(text), "") if re.fullmatch(r"\d{4}-\d\d-\d\d", text) else None
    except (ValueError, OverflowError):
        return None


def _lines(text: str, source: str) -> list[Entry] | None:
    """A list that was written as text. At least two lines have to look like it."""
    matches = [match for line in text.splitlines() if (match := BULLET.match(line))]
    if len(matches) < 2:
        return None
    found = []
    for match in matches:
        line = clipped(visible(re.sub(r"[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", match[2])))
        days = [day for one in ISO.finditer(line) if (day := _moment(one[0]))]
        clock = re.search(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", line)
        if line:
            found.append(
                Entry(
                    line,
                    source,
                    days[0][0] if days else None,
                    f"{int(clock[1]):02}:{clock[2]}" if clock else "",
                    (match[1] or " ") in "xX",
                    owed=match[1] is not None or bool(DUE.search(line)),
                )
            )
    return found


def groups(found: list[Entry], today: date, ahead: int) -> list[Group]:
    """Sorts entries by when they matter. What lies outside of the days that were asked for is left out."""
    sorted_: dict[str, list[Entry]] = {name: [] for name in ("overdue", "today", "next", "undated", "done")}
    for one in found:
        if one.done:
            if one.done_on == today:
                sorted_["done"].append(one)
        elif one.day is None:
            sorted_["undated"].append(one)
        elif one.day < today:
            if one.owed:
                sorted_["overdue"].append(one)
        elif one.day == today:
            sorted_["today"].append(one)
        elif one.day <= today + timedelta(ahead):
            sorted_["next"].append(one)
    for name in ("overdue", "today", "next"):
        sorted_[name].sort(key=lambda one: (one.day, one.time or "99"))
    return [Group(name, tuple(some)) for name, some in sorted_.items() if some]


def _shown(group: Group, days: Sequence[tuple[date, date]]) -> list[Entry]:
    """The first ones, and before them those of the days that somebody asked about. All in their order."""
    if group.what == "undated":
        return list(group.entries[:5])
    asked = [
        number for number, one in enumerate(group.entries)
        if one.day and any(first <= one.day <= last for first, last in days)
    ][:MOST_SHOWN]  # fmt: skip
    others = [number for number in range(len(group.entries)) if number not in asked]
    return [group.entries[number] for number in sorted(asked + others[: max(SHOWN - len(asked), 0)])]


def as_data(found: list[Group], days: Sequence[tuple[date, date]] = ()) -> list[dict[str, Any]]:
    """For the page, which has the words for it. The [days] are those that somebody asked about."""
    return [
        {
            "what": group.what,
            "count": len(group.entries),
            "entries": [
                {
                    "title": one.title, "from": one.source, "time": one.time,
                    "day": one.day.isoformat() if one.day else None,
                }
                for one in _shown(group, days)
            ],
        }
        for group in found
    ]  # fmt: skip
