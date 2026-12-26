"""Reminders: at a time that the person chose, L-Ai says a line on the desktop and in every open page."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from .. import dates
from ..hub import Hub
from ..store import Store
from . import NotThere

log = logging.getLogger(__name__)
WRITTEN = "%Y-%m-%d %H:%M:%S"
MOST = 200
LONGEST = 300  # letters
LOOK = 30.0  # seconds. A computer that slept, or a new time zone, is noticed after that at the latest
AGAIN = ("day", "weekday", "week")
LATER = 10  # minutes


class Reminders:
    def __init__(
        self,
        store: Store,
        hub: Hub,
        say: Callable[..., str],
        notify: Callable[[str, str, str], object],
        now: Callable[[], datetime],
    ) -> None:
        self.store = store
        self.hub = hub
        self.say = say
        self.notify = notify
        self.now = now
        self.asleep: Callable[[], bool] = lambda: False
        self._changed = asyncio.Event()

    def _here(self) -> datetime:
        return self.now().replace(tzinfo=None)

    def all(self) -> list[dict[str, Any]]:
        """For the page: those that were just said first, then the next ones."""
        return [
            {
                "id": row["id"], "text": row["text"], "at": row["at"][:16].replace(" ", "T"), "again": row["again"],
                "chat": row["chat"], "told": row["told"] is not None,
            }
            for row in self.store.all("SELECT * FROM reminders ORDER BY told IS NULL, at, id")
        ]  # fmt: skip

    def tell(self) -> None:
        self.hub.tell("reminders", reminders=self.all())

    # --- what the model can do

    def add(self, text: str, day: str, clock: str, minutes: int | None, again: str, chat: str | None) -> str:
        text = " ".join(text.split())[:LONGEST]
        if not text:
            raise NotThere("There is nothing to remind them of. Say what it is about.")
        if self.store.one("SELECT count(*) AS count FROM reminders")["count"] >= MOST:  # type: ignore[index]
            raise NotThere("There are too many reminders already. The person can remove some.")
        at = self.when(day, clock, minutes, again)
        same = self.store.one("SELECT id FROM reminders WHERE text = ? AND at = ? AND told IS NULL", text, written(at))
        if not same:
            self.store.run(
                "INSERT INTO reminders (text, at, again, chat, created_at) VALUES (?, ?, ?, ?, ?)",
                text, written(at), again, chat, time.time(),
            )  # fmt: skip
        self._changed.set()
        self.tell()
        often = {
            "day": ", and then every day",
            "weekday": ", and then from Monday to Friday",
            "week": ", and then every week",
        }
        return f"The reminder is set for {dates.named(at.date())} at {at:%H:%M}{often.get(again, '')}: {text}"

    def when(self, day: str, clock: str, minutes: int | None, again: str = "") -> datetime:
        now = self._here()
        if minutes is not None:
            if not 1 <= minutes <= 60 * 24 * 366:
                raise NotThere("in_minutes must be a number of minutes from 1 on.")
            return (now + timedelta(minutes=minutes)).replace(microsecond=0)
        if not clock:
            raise NotThere("A time is missing. If the person didn't say when, ask them.")
        try:
            hour, minute = (int(part) for part in clock.strip()[:5].split(":"))
            chosen = date.fromisoformat(day[:10]) if day else now.date()
            at = datetime(chosen.year, chosen.month, chosen.day, hour, minute)
        except ValueError as error:
            raise NotThere("Write the day as YYYY-MM-DD and the time as HH:MM, from 00:00 to 23:59.") from error
        if at <= now:
            if day and chosen < now.date() and not again:
                raise NotThere(f"{day} is over already. Today is {dates.named(now.date())}, {now.date()}.")
            if day and chosen == now.date() and not again:
                raise NotThere(f"It is {now:%H:%M} now, so {clock} is over for today. Ask the person what they mean.")
            at = datetime.combine(now.date(), at.time())
            at = at if at > now else at + timedelta(1)
        while again == "weekday" and at.weekday() > 4:
            at += timedelta(1)
        return at

    def listed(self) -> str:
        rows = self.store.all("SELECT * FROM reminders WHERE told IS NULL ORDER BY at, id")
        if not rows:
            return "There are no reminders."
        return json.dumps(
            [
                {"id": row["id"], "title": row["text"], "at": row["at"][:16],
                 **({"again": f"every {row['again']}"} if row["again"] else {})}
                for row in rows
            ],
            ensure_ascii=False,
        )  # fmt: skip

    def remove(self, id: int) -> str:
        row = self.store.one("SELECT text FROM reminders WHERE id = ?", id)
        if row is None:
            raise NotThere(f"There is no reminder with the id {id}. Look at the list first.")
        self.drop(id)
        return f"The reminder was removed: {row['text']}"

    # --- what the person does

    def drop(self, id: int) -> None:
        self.store.run("DELETE FROM reminders WHERE id = ?", id)
        self._changed.set()
        self.tell()

    def seen(self, id: int, later: bool) -> None:
        """The person has read it, or wants to hear it again in a while."""
        row = self.store.one("SELECT * FROM reminders WHERE id = ? AND told IS NOT NULL", id)
        if row is None:
            return
        if later:
            again = (self._here() + timedelta(minutes=LATER)).replace(microsecond=0)
            # The next time of one that repeats was written down when this one rang. Now it is only about this once.
            self.store.run("UPDATE reminders SET at = ?, told = NULL, again = '' WHERE id = ?", written(again), id)
        else:
            self.store.run("DELETE FROM reminders WHERE id = ?", id)
        self._changed.set()
        self.tell()

    # --- the clock

    async def watch(self) -> None:
        while True:
            self._changed.clear()
            pause: float = LOOK  # after a mistake too: what is due stays due, and would be tried without a break
            try:
                if not self.asleep():
                    self.look()
                    pause = self._pause()
            except Exception:
                log.exception("the clock of the reminders")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), pause)

    def _pause(self) -> float:
        row = self.store.one("SELECT min(at) AS at FROM reminders WHERE told IS NULL")
        if row is None or row["at"] is None:
            return LOOK
        return max(0.05, min(LOOK, (datetime.strptime(row["at"], WRITTEN) - self._here()).total_seconds() + 0.02))

    def look(self) -> None:
        """Says everything that is due, once. What came while the computer was off is said now."""
        now = self._here()
        due = self.store.all("SELECT * FROM reminders WHERE told IS NULL AND at <= ? ORDER BY at", written(now))
        for row in due:
            at = datetime.strptime(row["at"], WRITTEN)
            self.store.run("UPDATE reminders SET told = ? WHERE id = ?", written(now), row["id"])
            if row["again"]:
                self.store.run(
                    "INSERT INTO reminders (text, at, again, chat, created_at) VALUES (?, ?, ?, ?, ?)",
                    row["text"], written(following(at, now, row["again"])), row["again"], row["chat"],
                    row["created_at"],
                )  # fmt: skip
            late = now - at > timedelta(minutes=5)
            title = self.say("reminder.late", when=f"{at:%H:%M}") if late else self.say("reminder.now")
            self.notify(title, row["text"], row["chat"] or "")
        if due:
            # Of one that comes again and again, only the newest is still news.
            self.store.run(
                "DELETE FROM reminders WHERE told IS NOT NULL AND again != '' AND id NOT IN (SELECT max(id) FROM "
                "reminders WHERE told IS NOT NULL GROUP BY text, again)"
            )
            self.tell()


def written(at: datetime) -> str:
    return at.strftime(WRITTEN)


def following(at: datetime, now: datetime, again: str) -> datetime:
    step = timedelta(7 if again == "week" else 1)
    while at <= now or (again == "weekday" and at.weekday() > 4):
        at += step
    return at
