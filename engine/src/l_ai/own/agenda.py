"""Reads a calendar from its private link, the kind that Google, Outlook, iCloud and others give out (.ics).

It can only read. The link is a secret, because whoever has it sees the whole calendar, so it lies with the keys.
"""

import asyncio
import json
import time
from datetime import date, datetime, timedelta, tzinfo
from typing import Any
from urllib.parse import urlsplit

from .. import dates
from . import NotThere

LARGEST = 20_000_000  # bytes
FRESH = 300  # seconds
MOST = 120  # entries in one answer
FAR = 370  # days at once
SECRET = "calendar:link"  # noqa: S105 - only what it is called in the vault


class BadLink(Exception):
    """[code] is a word for the page."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def tidy(link: str) -> str:
    link = link.strip()
    if link.lower().startswith(("webcal://", "webcals://")):
        link = f"https://{link.split('://', 1)[1]}"
    parts = urlsplit(link)
    local = parts.scheme == "http" and parts.hostname in ("127.0.0.1", "localhost")
    if (parts.scheme != "https" and not local) or not parts.hostname or any(sign.isspace() for sign in link):
        raise BadLink("calendar_link")
    return link


class Agenda:
    def __init__(self) -> None:
        self._kept: tuple[str, float, bytes] | None = None

    def forget(self) -> None:
        self._kept = None

    async def fetch(self, link: str, fresh: bool = False) -> bytes:
        if self._kept and self._kept[0] == link and not fresh and time.monotonic() - self._kept[1] < FRESH:
            return self._kept[2]
        import httpx2

        parts, size = [], 0
        try:
            async with (
                httpx2.AsyncClient(timeout=30, follow_redirects=True, max_redirects=5) as http,
                http.stream("GET", link, headers={"Accept": "text/calendar"}) as answer,
            ):
                if answer.status_code in (401, 403, 404, 410):
                    raise BadLink("calendar_gone")
                answer.raise_for_status()
                async for part in answer.aiter_bytes():
                    parts.append(part)
                    size += len(part)
                    if size > LARGEST:
                        raise BadLink("calendar_none")
        except (httpx2.HTTPError, ValueError) as error:
            raise BadLink("calendar_away") from error
        content = b"".join(parts)
        if b"BEGIN:VCALENDAR" not in content[:2000].upper():
            raise BadLink("calendar_none")
        self._kept = (link, time.monotonic(), content)
        return content

    async def look(self, link: str, first: str, last: str, words: str = "") -> str:
        today = date.today()
        try:
            begin = date.fromisoformat(first[:10]) if first else today
            end = date.fromisoformat(last[:10]) if last else begin + timedelta(0 if first else 7)
        except ValueError as error:
            raise NotThere("Write the days as YYYY-MM-DD.") from error
        if end < begin:
            begin, end = end, begin
        if (end - begin).days > FAR:
            raise NotThere("That is too long. Look at one year at most.")
        try:
            content = await self.fetch(link)
            found = await asyncio.to_thread(entries, content, begin, end)
        except BadLink as problem:
            why = {
                "calendar_gone": "The link of the calendar doesn't work any more. The person can enter a new one in "
                "the settings, under Connectors.",
            }.get(problem.code, "The calendar can't be reached right now.")
            raise NotThere(why) from problem
        if words:
            from ..words import plain

            wanted = plain(words).split()
            found = [
                one for one in found if all(word in plain(f"{one['title']} {one.get('place', '')}") for word in wanted)
            ]
        if not found:
            return "[]"
        more = len(found) - MOST
        said = json.dumps(found[:MOST], ensure_ascii=False)
        return f"{said}\n… and {more} more. Look at fewer days." if more > 0 else said


def entries(content: bytes, first: date, last: date, here: tzinfo | None = None) -> list[dict[str, Any]]:
    """What stands in a calendar from the first day to the last, in the time of this computer."""
    from icalendar import Calendar

    try:
        calendars = Calendar.from_ical(content, multiple=True)
    except (ValueError, KeyError, IndexError) as error:
        raise BadLink("calendar_none") from error
    events: list[Any] = [event for calendar in calendars for event in calendar.walk("VEVENT")]
    moved: dict[str, set[Any]] = {}  # the days of a series that stand there once more by themselves
    for event in events:
        if "RECURRENCE-ID" in event:
            moved.setdefault(str(event.get("UID")), set()).add(_bare(event["RECURRENCE-ID"].dt, here))
    found: list[tuple[Any, dict[str, Any]]] = []
    for event in events:
        if str(event.get("STATUS", "")).upper() == "CANCELLED" or "DTSTART" not in event:
            continue
        try:
            found += _one(event, first, last, moved, here)
        except (ValueError, TypeError, OverflowError, AttributeError, KeyError):
            continue  # one entry that makes no sense is no reason to lose the others
    found.sort(key=lambda one: one[0])
    return [one for _, one in found]


def _bare(when: date, here: tzinfo | None) -> date:
    """Without a time zone, as the clock here shows it. A day stays a day."""
    if isinstance(when, datetime):
        return when.astimezone(here).replace(tzinfo=None) if when.tzinfo else when
    return when


def _one(
    event: Any, first: date, last: date, moved: dict[str, set[Any]], here: tzinfo | None
) -> list[tuple[Any, dict[str, Any]]]:
    start = event["DTSTART"].dt
    whole = not isinstance(start, datetime)
    if "DTEND" in event:
        length = event["DTEND"].dt - start
    elif "DURATION" in event:
        length = event["DURATION"].dt
    else:
        length = timedelta(1) if whole else timedelta(0)
    length = max(length, timedelta(0))
    single = "RECURRENCE-ID" in event
    taken = set() if single else moved.get(str(event.get("UID")), set())
    found = []
    for begin in [start] if single else _times(event, start, first, last, length):
        bare = _bare(begin, here)
        if bare in taken:
            continue
        end = bare + length if whole else _bare(begin + length, here)
        opens = bare.date() if isinstance(bare, datetime) else bare
        closes = end - timedelta(1) if whole and length else end
        closes = closes.date() if isinstance(closes, datetime) else closes
        if isinstance(end, datetime) and end.time() == datetime.min.time() and end > bare:
            closes -= timedelta(1)
        if opens > last or closes < first:
            continue
        said: dict[str, Any] = {"title": " ".join(str(event.get("SUMMARY", "")).split())[:200] or "(without a title)",
                                "date": str(opens), "day": dates.named(opens)}  # fmt: skip
        if whole:
            said["time"] = "all day"
        else:
            said["time"] = f"{bare:%H:%M}"
            if length and opens == closes:
                said["end"] = f"{end:%H:%M}"
        if closes > opens:
            said["until"] = str(closes) + ("" if whole else f" {end:%H:%M}")
        if place := " ".join(str(event.get("LOCATION", "")).split()):
            said["place"] = place[:200]
        order = bare if isinstance(bare, datetime) else datetime.combine(bare, datetime.min.time())
        found.append(((order, not whole), said))
    return found


def _times(event: Any, start: Any, first: date, last: date, length: timedelta) -> list[Any]:
    """When an entry begins, each time. A series is worked out in its own time zone, so 9 o'clock stays 9 o'clock."""
    from dateutil.rrule import rrulestr  # type: ignore[import-untyped]

    whole = not isinstance(start, datetime)
    zone = None if whole else start.tzinfo
    base = datetime.combine(start, datetime.min.time()) if whole else start.replace(tzinfo=None)

    def bare(when: Any) -> datetime:
        if not isinstance(when, datetime):
            return datetime.combine(when, datetime.min.time())
        return when.astimezone(zone).replace(tzinfo=None) if when.tzinfo and zone else when.replace(tzinfo=None)

    low = datetime.combine(first, datetime.min.time()) - length - timedelta(2)
    high = datetime.combine(last, datetime.max.time()) + timedelta(2)
    found = {base} if low <= base <= high else set()
    for rule in event.rrules:
        rule = dict(rule)
        until = rule.pop("UNTIL", None)
        text = ";".join(f"{name}={','.join(_ruled(one) for one in values)}" for name, values in rule.items())
        end = (
            min(
                high,
                bare(until[0])
                + (timedelta(1) - timedelta(seconds=1) if not isinstance(until[0], datetime) else timedelta(0)),
            )
            if until
            else high
        )
        for count, one in enumerate(rrulestr(text, dtstart=base)):
            if one > end or count > 50_000:
                break
            if one >= low:
                found.add(one)
    for when, _ in event.rdates:
        if low <= bare(when) <= high:
            found.add(bare(when))
    found -= {bare(one) for one in event.exdates}
    return [one.date() if whole else one.replace(tzinfo=zone) for one in sorted(found)]


def _ruled(value: Any) -> str:
    return value.to_ical().decode() if hasattr(value, "to_ical") else str(value)
