"""Which lookup a scheduled message does at a connector, when nobody is there to choose: code picks it once and for all.

The person sees what was picked, and can pick something else. Dates are kept as words such as "today", and become real
ones at the moment of the lookup.
"""

import re
from datetime import date, datetime, time
from typing import Any

from . import dates, toolbox
from .toolbox import Usable

GOOD = {
    "overview": 5, "agenda": 5, "upcoming": 5, "today": 4, "due": 4, "briefing": 4, "list": 3, "events": 3, "event": 2,
    "tasks": 3, "todos": 3, "task": 2, "todo": 2, "appointments": 3, "reminders": 3, "calendar": 2, "schedule": 2,
    "open": 2, "unread": 3, "messages": 1, "mails": 1, "emails": 1, "mail": 1, "all": 1, "find": 0, "search": 0,
}  # fmt: skip
BAD = {
    "categories", "category", "tags", "labels", "users", "user", "settings", "projects", "project", "subtasks",
    "subtask", "attachments", "attachment", "templates", "archive", "archived", "deleted", "trash", "history", "log",
    "schema", "help", "profile", "calendars", "colors", "permissions", "versions",
}  # fmt: skip
FROM = re.compile(r"(?:^|_)(?:from|after|since|start|min|begin)(?:_|$)", re.I)
TO = re.compile(r"(?:^|_)(?:to|before|until|till|end|max)(?:_|$)", re.I)
STILL = ("open", "todo", "pending", "active", "upcoming", "incomplete", "not_completed", "needsaction", "unread")
EVENTS = re.compile(r"event|calendar|agenda|appointment|meeting", re.I)


def choose(tools: list[Usable], ahead: int) -> tuple[Usable, dict[str, Any]] | None:
    """The tool that tells best what is on, and what to send. Nothing when every tool needs to know more."""
    best: tuple[int, Usable, dict[str, Any]] | None = None
    for one in tools:
        if one.changes or (values := fill(one, ahead)) is None:
            continue
        parts = toolbox.parts_of(one.name)
        score = sum(GOOD.get(part, 0) for part in parts) - sum(6 for part in parts if part in BAD)
        score += 2 * any(_is_day(value) for value in values.values())
        if best is None or score > best[0]:
            best = (score, one, values)
    return (best[1], best[2]) if best else None


def _is_day(value: Any) -> bool:
    return value == "today" or (isinstance(value, str) and value.startswith("in "))


def fill(tool: Usable, ahead: int) -> dict[str, Any] | None:
    """Values for everything that has to be given, and for what makes the answer fit the day. None if that can't be."""
    about = tool.inputs.get("properties")
    about = about if isinstance(about, dict) else {}
    needed = tool.inputs.get("required")
    needed = needed if isinstance(needed, list) else []
    values: dict[str, Any] = {}
    for name, free in about.items():
        free = free if isinstance(free, dict) else {}
        must = name in needed
        low = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
        options = free.get("enum")
        if isinstance(options, list):
            still = next((one for one in options if isinstance(one, str) and one.lower() in STILL), None)
            if still is not None:
                values[name] = still
            elif must:
                values[name] = free.get("default", options[0] if options else None)
        elif dates.is_date(low, free) and free.get("type", "string") == "string" and "time of day" not in str(free):
            if TO.search(low):
                values[name] = _in(ahead + 1)  # some servers leave out the last day. What is too much is dropped later
            elif FROM.search(low):
                if must or EVENTS.search(tool.name):
                    values[name] = "today"  # otherwise what is overdue would be missing
            elif must:
                values[name] = "today"
        elif must and "default" in free:
            values[name] = free["default"]
        elif must:
            return None
    return values if all(name in values for name in needed) else None


def _in(days: int) -> str:
    return "today" if days == 0 else "tomorrow" if days == 1 else f"in {days} days"


def last_day(values: dict[str, Any], today: date) -> date | None:
    """The last day that a lookup shows with these values. None when nothing in them says so."""
    days = []
    for name, value in dates.put_right(values, None, today).items():
        if TO.search(re.sub(r"([a-z])([A-Z])", r"\1_\2", name)) and isinstance(value, str) and dates.ISO.match(value):
            days.append(date.fromisoformat(value[:10]))
    return min(days, default=None)


def ready(values: dict[str, Any], schema: dict[str, Any], day: date) -> tuple[dict[str, Any], str]:
    """The values as they are sent on [day], and what is wrong with them, if anything."""
    values = dates.put_right(values, schema, day)
    about = schema.get("properties")
    for name, free in (about if isinstance(about, dict) else {}).items():
        value = values.get(name)
        if not isinstance(free, dict) or free.get("format") != "date-time" or not isinstance(value, str):
            continue
        if re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            end = bool(TO.search(re.sub(r"([a-z])([A-Z])", r"\1_\2", name)))
            moment = datetime.combine(date.fromisoformat(value), time.max if end else time.min)
            values[name] = moment.replace(microsecond=0).astimezone().isoformat()
    fitting, wrong = toolbox.checked(values, schema)
    return fitting, wrong or ""
