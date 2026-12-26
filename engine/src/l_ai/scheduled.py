"""Messages that come by themselves at a set time, all in the chat "Today".

Code does the lookups, counts and dates; a model only puts them into words. When it can't, the plain list arrives
anyway. Each time of each message is written down before anything else happens, so nothing comes twice: not after a
crash, not when the clock goes back, and not when the computer travels.
"""

import asyncio
import contextlib
import ctypes
import json
import logging
import sqlite3
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from . import dates, facts, lookups, ready, telling, wording
from .chats import Chats, Kept, NotFound
from .connectors import Connectors
from .hub import Hub
from .mainfile import MainFile
from .models import ModelProblem, ToolCall, Turn
from .replies import NoModel, Replies
from .settings import Settings
from .store import new_id
from .turns import wrapped
from .words import HOW_MANY, is_about_their_day, plain, visible

log = logging.getLogger(__name__)

LOOK = 20  # seconds between two looks at the clock. Timers stand still while a computer sleeps, the clock doesn't
USEFUL = (1, 3, 6, 12, 24, 72)  # hours
AHEAD = (0, 1, 7)  # days
AGAIN = (
    5,
    20,
    60,
)  # seconds to wait for a connector that can't be reached: after waking up, the network needs a moment
LONGEST = 2000  # letters of a wish
MOST = 30  # scheduled messages
AWAKE = ("unreachable", "slow")


class CantSchedule(Exception):
    pass


class Speechless(Exception):
    """There is nothing that a model could say. It holds the reason for the page, if that isn't told anyway."""


@dataclass(frozen=True)
class Came:
    """What one lookup brought."""

    where: str
    private: bool
    text: str = ""
    problem: str = ""


def local_now() -> datetime:
    """The time here and now, also when the time zone has changed since the app was started."""
    if sys.platform == "win32":
        ctypes.cdll.ucrtbase._tzset()
    else:
        time.tzset()
    return datetime.now().astimezone()


def slots(days: list[int], clock: str, now: datetime, since: float, useful: int) -> tuple[list[datetime], list[str]]:
    """The times that have come since [since]: those that still make sense, and those that don't any more."""
    due: list[datetime] = []
    missed: list[datetime] = []
    hour, minute = map(int, clock.split(":"))
    here = now.replace(tzinfo=None)
    first = min(datetime.fromtimestamp(since, now.tzinfo).date(), here.date())
    for back in range(min((here.date() - first).days + 1, 14)):
        day = here.date() - timedelta(back)
        slot = datetime(day.year, day.month, day.day, hour, minute)
        if day.weekday() not in days or slot > here or slot.replace(tzinfo=now.tzinfo).timestamp() <= since:
            continue
        (due if here - slot <= timedelta(hours=useful) else missed).append(slot)
    return due, [f"{slot:%Y-%m-%d %H:%M}" for slot in missed]


def coming(days: list[int], clock: str, now: datetime, sent: set[str]) -> datetime | None:
    """The next time."""
    hour, minute = map(int, clock.split(":"))
    here = now.replace(tzinfo=None)
    for later in range(9):
        day = here.date() + timedelta(later)
        slot = datetime(day.year, day.month, day.day, hour, minute)
        if day.weekday() in days and slot > here and f"{slot:%Y-%m-%d %H:%M}" not in sent:
            return slot
    return None


class Scheduled:
    def __init__(
        self,
        hub: Hub,
        chats: Chats,
        replies: Replies,
        connectors: Connectors,
        settings: Settings,
        main: MainFile,
        notify: Callable[[str, str, str], object],
        now: Callable[[], datetime] = local_now,
    ) -> None:
        """[notify] shows a title and a text on the desktop, and opens a chat when it is clicked."""
        self.store = chats.store
        self.hub = hub
        self.chats = chats
        self.replies = replies
        self.connectors = connectors
        self.settings = settings
        self.main = main
        self.notify = notify
        self.now = now
        self.asleep: Callable[[], bool] = lambda: False  # while this L-Ai is only a window to another one
        self.waits = AGAIN
        self._changed = asyncio.Event()
        self._waiting: list[tuple[str, datetime | None]] = []
        self._work: asyncio.Task[None] | None = None
        self._queue: asyncio.Task[None] | None = None
        replies.redo = self.again

    # --- what the person sets

    def all(self) -> list[dict[str, Any]]:
        # With the days that the person chose. How far a wish reaches beyond them is worked out when it is sent.
        return [
            self._brief({**self._here(row), "ahead": row["ahead"]})
            for row in self.store.all("SELECT * FROM scheduled ORDER BY time, created_at")
        ]

    def _brief(self, row: dict[str, Any]) -> dict[str, Any]:
        days = json.loads(row["days"])
        sent = {one["slot"] for one in self.store.all("SELECT slot FROM sent WHERE scheduled = ?", row["id"])}
        next = coming(days, row["time"], self.now(), sent) if row["enabled"] else None
        return {
            "id": row["id"], "name": row["name"], "days": days, "time": row["time"], "wish": row["wish"],
            "lookups": json.loads(row["lookups"]), "ahead": row["ahead"], "model": row["model"],
            "useful": row["useful"], "on": bool(row["enabled"]), "example": row["example"],
            "next": next.isoformat(timespec="minutes") if next else None,
        }  # fmt: skip

    def row(self, id: str) -> dict[str, Any]:
        row = self.store.one("SELECT * FROM scheduled WHERE id = ?", id)
        if row is None:
            raise NotFound(id)
        return self._here(row)

    def _here(self, row: sqlite3.Row) -> dict[str, Any]:
        """As it counts now: a ready message in the language of the app, with all the days that its wish is about."""
        name, wish = ready.here(row["name"], row["wish"], self.settings.language)
        return {**dict(row), "name": name, "wish": wish, "ahead": self._days(row, wish)}

    def _days(self, row: sqlite3.Row, wish: str) -> int:
        """As many days as the wish speaks of, but no more than a lookup shows that somebody filled in themselves."""
        today = self.now().date()
        days = ready.days_for(wish, row["ahead"], today)
        ends = [
            end for one in json.loads(row["lookups"]) if one["tool"] and (end := lookups.last_day(one["values"], today))
        ]
        return max(0, min([days, *((end - today).days for end in ends)]))

    def tell(self) -> None:
        self.hub.tell("scheduled", scheduled=self.all())
        self._changed.set()

    def save(self, values: dict[str, Any], id: str | None = None) -> str:
        """Adds one, or changes the one with [id]. Only what is given changes."""
        known = {**values}
        example = known.pop("example", None)
        columns = self._checked(known)
        now = self.now().timestamp()
        if id is None:
            if not {"name", "days", "time", "wish"} <= columns.keys() or len(self.all()) >= MOST:
                raise CantSchedule
            id = new_id()
            columns |= {"id": id, "since": now, "created_at": now, "example": example if isinstance(example, str) else None}  # fmt: skip  # noqa: E501
            names = ", ".join(columns)
            self.store.run(
                f"INSERT INTO scheduled ({names}) VALUES ({', '.join('?' * len(columns))})", *columns.values()
            )
        else:
            row = self.row(id)
            if any(name in columns and columns[name] != row[name] for name in ("days", "time", "enabled")):
                columns["since"] = now  # a time that has passed today already doesn't count
            names = ", ".join(f"{name} = ?" for name in columns)
            self.store.run(f"UPDATE scheduled SET {names} WHERE id = ?", *columns.values(), id)
        self.tell()
        return id

    def _checked(self, values: dict[str, Any]) -> dict[str, Any]:
        columns: dict[str, Any] = {}
        for name, value in values.items():
            match name, value:
                case "name", str() if value.strip() and len(value) <= 60:
                    columns["name"] = visible(value)
                case "wish", str() if len(value) <= LONGEST:
                    columns["wish"] = value.strip()
                case "time", str() if facts.CLOCK.fullmatch(value) and len(value) == 5:
                    columns["time"] = value
                case "days", list() if value and all(type(one) is int and 0 <= one <= 6 for one in value):
                    columns["days"] = json.dumps(sorted(set(value)))
                case "ahead", int() if value in AHEAD and type(value) is int:
                    columns["ahead"] = value
                case "useful", int() if value in USEFUL:
                    columns["useful"] = value
                case "model", None | str():
                    columns["model"] = value
                case "on", bool():
                    columns["enabled"] = value
                case "lookups", list() if len(value) <= 10:
                    columns["lookups"] = json.dumps([self._lookup(one) for one in value], ensure_ascii=False)
                case _:
                    raise CantSchedule(name)
        if not columns:
            raise CantSchedule
        return columns

    def _lookup(self, about: Any) -> dict[str, Any]:
        if not isinstance(about, dict) or not isinstance(about.get("connector"), str):
            raise CantSchedule
        id, tool, values = about["connector"], about.get("tool"), about.get("values")
        try:
            name = self.connectors.row(id)["name"]
        except NotFound:  # it was removed. The person sees that, and it can still be saved
            name = str(about.get("name") or "")[:80]
        if tool is None:
            return {"connector": id, "name": name, "tool": None, "values": None}
        if not isinstance(tool, str) or not isinstance(values, dict) or len(json.dumps(values)) > 4000:
            raise CantSchedule
        return {"connector": id, "name": name, "tool": tool, "values": values}

    def remove(self, id: str) -> None:
        self.row(id)
        self.store.run("DELETE FROM scheduled WHERE id = ?", id)
        self.tell()

    def preview(self, connector: str, ahead: int) -> dict[str, Any]:
        """What would be looked up there, and what else could be. For the person to see before anything is set."""
        tools = [one for one in self.connectors.usable([connector], False) if not one.changes]
        found = lookups.choose(tools, ahead)
        return {
            "tool": found[0].name if found else None,
            "values": found[1] if found else None,
            "tools": [
                {"name": one.name, "title": one.title, "inputs": one.inputs, "values": lookups.fill(one, ahead) or {}}
                for one in tools
            ],
        }

    # --- the clock

    async def watch(self) -> None:
        self._go_on()
        while True:
            self._changed.clear()
            pause: float = LOOK  # after a mistake too: what is due stays due, and would be tried without a break
            try:
                if not self.asleep():
                    self.look()
                    pause = self._pause()
            except Exception:
                log.exception("the clock of scheduled messages")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), pause)

    def _pause(self) -> float:
        now = self.now().replace(tzinfo=None)
        next = [datetime.fromisoformat(one["next"]) for one in self.all() if one["next"]]
        return max(0.05, min([LOOK, *((one - now).total_seconds() + 0.02 for one in next)]))

    def look(self) -> None:
        """Puts everything that is due now into the queue, once."""
        now, changed = self.now(), False
        for row in self.store.all("SELECT * FROM scheduled WHERE enabled ORDER BY time, created_at"):
            known = {one["slot"] for one in self.store.all("SELECT slot FROM sent WHERE scheduled = ?", row["id"])}
            due, missed = slots(json.loads(row["days"]), row["time"], now, row["since"], row["useful"])
            fresh = [slot for slot in due if f"{slot:%Y-%m-%d %H:%M}" not in known]
            # After some days away only the newest one is still news.
            for slot in [*missed, *(f"{one:%Y-%m-%d %H:%M}" for one in fresh[1:])]:
                if slot not in known:
                    self._note(row["id"], slot, "missed")
                    changed = True
            if fresh and (row["id"], fresh[0]) not in self._waiting:
                self._waiting.append((row["id"], fresh[0]))
                changed = True
        self._send_waiting()
        if changed:
            self.hub.tell("scheduled", scheduled=self.all())

    def _note(self, id: str, slot: str, state: str, message: str | None = None) -> None:
        self.store.run(
            "INSERT INTO sent (scheduled, slot, state, message, at) VALUES (?, ?, ?, ?, ?)",
            id, slot, state, message, time.time(),
        )  # fmt: skip

    def _send_waiting(self) -> None:
        if self._waiting and (self._queue is None or self._queue.done()):
            self._queue = asyncio.create_task(self._send_all())

    async def _send_all(self) -> None:
        while self._waiting:
            id, slot = self._waiting[0]
            try:
                await self._free()
                await self._send(self.row(id), slot)
            except NotFound:
                pass  # it was deleted a moment ago
            except Exception:
                log.exception("a scheduled message failed")
            finally:
                self._waiting.pop(0)
        self.hub.tell("scheduled", scheduled=self.all())

    async def _free(self) -> None:
        """One thing at a time in a chat."""
        while (chat := self.today(make=False)) and (job := self.replies.jobs.get(chat)):
            await asyncio.wait([job.task])

    # --- sending one

    def today(self, make: bool = True) -> str | None:
        row = self.store.one("SELECT id FROM chats WHERE kind = 'today' AND deleted_at IS NULL")
        if row or not make:
            return str(row["id"]) if row else None
        return self.chats.create(kind="today", title="Today")

    async def send_now(self, id: str) -> str:
        """The person wants to see what it is like. It waits for its turn while something else is written there."""
        row = self.row(id)
        chat = self.today()
        assert chat
        if chat not in self.replies.jobs and not self._waiting:
            self._begin(row, None, chat)
        elif (id, None) not in self._waiting:
            self._waiting.append((id, None))
            self._send_waiting()
        return chat

    async def _send(self, row: dict[str, Any], slot: datetime | None) -> None:
        chat = self.today()
        assert chat
        self._begin(row, slot, chat)
        if job := self.replies.jobs.get(chat):
            await asyncio.wait([job.task])

    def _begin(self, row: dict[str, Any], slot: datetime | None, chat: str) -> None:
        about = {
            "scheduled": row["id"], "name": row["name"],
            "slot": slot.isoformat(timespec="minutes") if slot else None, "day": self.now().date().isoformat(),
        }  # fmt: skip
        model = row["model"] or self.settings["model"]
        with self.store.together():
            message = self.chats.add(
                chat, self.chats.last_shown(chat), "assistant", "writing", [("scheduled", "", about)], model=model
            )
            if slot:
                self._note(row["id"], f"{slot:%Y-%m-%d %H:%M}", "begun", message)
        self.chats.tell_message(message)
        self._run(chat, message, model, row, slot is not None)

    def _run(
        self, chat: str, message: str, model: str | None, row: dict[str, Any], quietly: bool, before: Kept | None = None
    ) -> None:
        about = self.chats.kept(message).data("scheduled")
        patient = bool(about and about["slot"]) and before is None  # nobody sits there and waits for it

        async def work() -> None:
            try:
                try:
                    text = await self._write(chat, message, model, row, patient)
                finally:
                    if before:
                        self._put_back(message, before)
            except asyncio.CancelledError as cancelled:
                if before and cancelled.args != ("paused",):
                    return  # it is as if nobody had tried again
                if cancelled.args != ("ending",):  # the person stopped it. Otherwise it is written after the next start
                    self._finished(message)
                raise
            except Exception:
                self._finished(message)
                raise
            self._finished(message)
            if quietly and self.settings["notify"]:
                self.notify(row["name"], text, chat)

        self.replies.speak(chat, message, model, work)

    def _finished(self, message: str) -> None:
        self.store.run("UPDATE sent SET state = 'done' WHERE message = ?", message)

    def _go_on(self) -> None:
        """Messages that were being written when the app ended are written again, in the same place."""
        for one in self.store.all("SELECT * FROM sent WHERE state = 'begun'"):
            with contextlib.suppress(NotFound):
                if one["message"]:
                    self.again(one["message"])

    def again(self, message: str) -> None:
        """Does everything once more, in the place of what stands there."""
        row = self.chats.message_row(message)
        (about,) = (part["data"] for part in self.chats.message(message)["parts"] if part["kind"] == "scheduled")
        scheduled = self.row(about["scheduled"])
        if row["chat"] in self.replies.jobs:
            return
        before = self.chats.kept(message) if row["state"] == "done" else None
        self.chats.empty(message, "scheduled")
        self.chats.begin_again(message)
        self._run(row["chat"], message, scheduled["model"] or self.settings["model"], scheduled, False, before)

    def _put_back(self, message: str, before: Kept) -> None:
        """What stood there comes back when a new try was stopped, or found less than the one before."""
        old, new = before.data("facts"), self.chats.kept(message).data("facts")
        if old is None or (new and len(new["trouble"]) <= len(old["trouble"])):
            return
        note = before.data("note")  # it was tried before already, and that didn't help either
        since = (note or {}).get("since") or before.finished
        self.chats.put_back(message, before)
        if new:
            known = {one["from"] for one in old["trouble"]}
            silent = [one for one in new["trouble"] if one["from"] not in known]
            why = {"problem": silent[0]["problem"], "connector": silent[0]["connector"]} if silent else {}
            note = {"what": "from_before", "name": ", ".join(one["from"] for one in silent), "since": since, **why}
        if note:
            self.chats.new_part(str(self.chats.message_row(message)["chat"]), message, "note", data=note)

    async def _write(self, chat: str, message: str, model: str | None, row: dict[str, Any], patient: bool) -> str:
        """Looks everything up and writes it down. Gives a short text for the desktop."""
        came = await asyncio.gather(
            *(
                self._look_up(chat, message, row, number, one, patient)
                for number, one in enumerate(json.loads(row["lookups"]))
            )
        )
        now = self.now()
        away = self.replies.models.is_away(model)
        shown = self._material(row, list(came), now)
        why, words, missed = "", "", False
        given = [one for one in came if not (away and one.private)]
        material = self._material(row, given, now, whole=len(given) == len(came))
        listed_only = bool(came) and not shown.texts
        plainly = ready.plainly(shown) if listed_only else ""
        try:
            if ready.is_ready(shown):
                words = ready.words(shown)  # no model needed, so nothing leaves this computer either
                raise Speechless("")
            if came and not (material.asked and (material.whole or material.groups or material.texts)):
                # Nothing is known, or only that some of it holds nothing. A model would call that a free day.
                raise Speechless("" if given == came else "private")
            more = telling.wants_more(row["wish"])
            if listed_only and not shown.groups and not more:
                words = plainly  # an empty list needs nobody who words it
                raise Speechless("partly" if words and not telling.is_told_by_nothing(row["wish"], now.date()) else "")
            if not came and is_about_their_day(row["wish"]):
                raise Speechless("nowhere")  # nobody looked, so whatever a model says about the day is a guess
            days = ready.asked_days(row["wish"], now.date())
            by_itself = (
                bool(days)
                or dates.limit(row["wish"], now.date()) is not None
                or ready.is_far(row["wish"], now.date())
                or HOW_MANY.search(plain(row["wish"])) is not None
            )
            if listed_only and plainly and not more and by_itself:
                words = plainly  # a model takes the days it sees for all there is
                judge = telling.is_told if days else telling.is_answered
                looked = all((last - now.date()).days <= row["ahead"] for _, last in days)
                enough = looked and judge(row["wish"], now.date())
                raise Speechless("" if enough else "partly")
            found = self.replies.models.find(model)
            step = self.chats.new_part(chat, message, "step", data={"what": "wording", "state": "busy"})
            try:
                await found.prepare(_no_step)
                if not away or self.settings["main_to_clouds"]:
                    material = replace(material, main=self.main.for_models())
                if listed_only and more:  # the model makes it up, and the app says what there is
                    made_up = await telling.write(found, telling.alone(material), self.settings["name"])
                    words = "\n\n".join(one for one in (made_up, plainly) if one)
                    missed = not made_up or telling.may_miss(row["wish"], "**", now.date())
                else:
                    words = await telling.write(found, material, self.settings["name"])
                    if words:
                        some = telling.SPECIAL.search(plain(row["wish"])) is not None  # whether it chose the right ones
                        missed = listed_only and (some or telling.may_miss(row["wish"], words, now.date()))
                    else:
                        missed = listed_only and not telling.is_answered(row["wish"], now.date())
                    words = words or plainly
                why = "partly" if words and missed else "" if words else "untrue" if came else "nowhere"
            finally:
                self.chats.drop_part(message, step)
        except ModelProblem as problem:
            why = problem.kind
        except NoModel:
            why = "no_model"
        except Speechless as speechless:
            why = str(speechless)
        if telling.cant_know(shown) and why in ("", "partly", "untrue", "nowhere"):
            why = "live"
        if words:
            self.chats.new_part(chat, message, "text", words)
        data = {
            "groups": facts.as_data(shown.groups, ready.asked_days(row["wish"], now.date())),
            "ahead": row["ahead"], "why": why, "looked": bool(came),
            "texts": [{"from": where, "text": text[:1500]} for where, text in shown.texts] if not words else [],
            "trouble": [
                {"from": one.where, "problem": one.problem, "connector": about["connector"]}
                for one, about in zip(came, json.loads(row["lookups"]), strict=True) if one.problem
            ],
        }  # fmt: skip
        missing = [one.where for one in came if one.problem]
        listed = wording.as_text(shown.groups, shown.texts, missing)
        self.chats.new_part(chat, message, "facts", listed, data)
        if came:
            last = now.date() + timedelta(row["ahead"])
            seen = f"[From the app: only what is due up to {dates.named(last)} was looked up.]" if listed_only else ""
            told = "\n\n".join(one for one in (words, listed, seen) if one)
            self.replies.turns.keep(message, Turn("assistant", told))
        if words or shown.numbered:
            return words.replace("**", "").replace("\\", "") or ", ".join(shown.numbered[:4])
        if missing:
            return self.settings.say("today.trouble", names=", ".join(missing))
        return self.settings.say("today.nothing") if came and not shown.texts else ""

    def _material(self, row: dict[str, Any], came: list[Came], now: datetime, whole: bool = True) -> wording.Material:
        """[whole] says that nothing was held back from the model."""
        found: list[facts.Entry] = []
        texts = []
        for one in came:
            if one.problem:
                continue
            entries = facts.entries(one.text, one.where)
            if entries is None:
                if one.text.strip():
                    texts.append((one.where, one.text))
            else:
                found += entries
        groups = facts.groups(found, now.date(), row["ahead"])
        asked = any(not one.problem for one in came)
        whole = whole and not any(one.problem for one in came)
        return wording.Material(row["wish"], now, groups, texts, asked, row["ahead"], whole=whole)

    async def _look_up(
        self, chat: str, message: str, row: dict[str, Any], number: int, about: dict[str, Any], patient: bool
    ) -> Came:
        """One lookup. Only tools that look things up, whatever stands in the database."""
        id, where = about["connector"], about["name"]
        try:
            where = self.connectors.row(id)["name"]
            tools = [one for one in self.connectors.usable([id], False) if not one.changes]
        except NotFound:
            return Came(where, False, problem="removed")
        private = id in self.connectors.private()
        if about["tool"] is None:
            chosen = lookups.choose(tools, row["ahead"])
        else:
            chosen = next(((one, about["values"]) for one in tools if one.name == about["tool"]), None)
        if chosen is None:
            return Came(where, private, problem=self._why_nothing_fits(id, tools))
        usable, values = chosen
        values, wrong = lookups.ready(values, usable.inputs, self.now().date())
        if wrong:
            return Came(where, private, problem="nothing_fits")
        call = ToolCall(f"look-{number}-{new_id()}", usable.name, json.dumps(values, ensure_ascii=False))
        action = self.replies.actions.add(usable, values, chat, message, call.id, "running")
        try:
            for wait in (*(self.waits if patient else self.waits[:1]), None):
                outcome = await self.connectors.call(usable, values)
                if wait is None or not outcome.problem or outcome.problem.code not in AWAKE:
                    break
                await asyncio.sleep(wait)
        except asyncio.CancelledError:
            self.replies.actions.save(action, "stopped")
            raise
        self.replies.actions.finish(action, outcome)
        done = outcome.state == "done"
        self.replies.turns.keep(message, Turn("assistant", "", calls=(call,)))
        said = wrapped(where, usable.name, outcome.text) if outcome.text else "Nothing came back."
        note = dates.weekdays(outcome.text, self.now().date()) if done else ""
        self.replies.turns.keep(
            message, Turn("tool", f"{said}\n{note}".strip(), answers=call.id, failed=not done),
            connector=id, private=usable.private,
        )  # fmt: skip
        if done:
            return Came(where, private, outcome.text)
        return Came(where, private, problem=outcome.problem.code if outcome.problem else "said_error")

    def _why_nothing_fits(self, id: str, tools: list[Any]) -> str:
        if (why := self.connectors.why_not(id)) == "switched_off":
            return why
        about = self.connectors.get(id)
        if not tools and (not about["confirmed"] or about["unseen"]):
            return "unseen"  # its tools wait for the person. What was wrong with it some time ago says nothing now
        return about["problem"] or "nothing_fits"

    async def end(self) -> None:
        if self._queue:
            self._queue.cancel()


async def _no_step(_: str) -> None:
    return None
