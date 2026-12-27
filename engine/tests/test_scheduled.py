"""Scheduled messages: when they come, that they come once, and that nothing in them is made up."""

import asyncio
import json
import re
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

from conftest import Check, Page, World, world
from l_ai import facts, languages, lookups, ready, wording, words
from l_ai.models import ModelProblem
from l_ai.outcomes import LinkProblem, Outcome
from l_ai.scheduled import coming, slots
from l_ai.toolbox import Usable

Live = Callable[[Check], None]
EVERY = [0, 1, 2, 3, 4, 5, 6]


class Clock:
    """A computer whose clock we move. It remembers what it sent, like the database does."""

    def __init__(self, zone: str, start: str, days: list[int], at: str, useful: int = 3) -> None:
        self.zone = ZoneInfo(zone)
        self.now = datetime.fromisoformat(start).replace(tzinfo=self.zone).astimezone(UTC)
        self.days, self.at, self.useful = days, at, useful
        self.since = self.now.timestamp()
        self.known: set[str] = set()
        self.sent: list[str] = []  # the time on the clock when it came

    def look(self) -> None:
        here = self.now.astimezone(self.zone)
        due, missed = slots(self.days, self.at, here, self.since, self.useful)
        fresh = [f"{one:%Y-%m-%d %H:%M}" for one in due if f"{one:%Y-%m-%d %H:%M}" not in self.known]
        self.known |= {*missed, *fresh}
        if fresh:
            self.sent.append(f"{here:%Y-%m-%d %H:%M}")

    def run(self, minutes: int) -> None:
        for _ in range(minutes):
            self.now += timedelta(minutes=1)
            self.look()

    def sleep(self, minutes: int) -> None:
        self.now += timedelta(minutes=minutes)
        self.look()


DAY = 24 * 60


def test_every_day_at_its_time() -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 12:00", EVERY, "07:30")
    clock.run(3 * DAY)
    assert clock.sent == ["2026-03-11 07:30", "2026-03-12 07:30", "2026-03-13 07:30"]


@pytest.mark.parametrize("at", ["00:00", "23:59"])
def test_around_midnight(at: str) -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 12:00", [2, 3], at)  # Wednesday and Thursday
    clock.run(7 * DAY)
    assert clock.sent == [f"2026-03-11 {at}", f"2026-03-12 {at}"]


def test_a_night_asleep_over_midnight() -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 22:00", EVERY, "23:30")
    clock.sleep(3 * 60)  # until 01:00 on the next day
    assert clock.sent == ["2026-03-11 01:00"]
    clock.run(DAY)
    assert clock.sent == ["2026-03-11 01:00", "2026-03-11 23:30"]


def test_too_late_is_not_sent_any_more() -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 06:00", EVERY, "07:30", useful=3)
    clock.sleep(6 * 60)
    assert clock.sent == []
    clock.run(DAY)
    assert clock.sent == ["2026-03-11 07:30"]


def test_after_a_week_away_only_the_newest_comes() -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 12:00", EVERY, "07:30", useful=72)
    clock.sleep(7 * DAY)
    assert clock.sent == ["2026-03-17 12:00"]
    clock.run(60)
    assert len(clock.sent) == 1


@pytest.mark.parametrize("at", ["01:30", "02:30", "03:30"])
def test_clocks_change_in_spring(at: str) -> None:
    """The hour from 2 to 3 doesn't exist on 29 March 2026."""
    clock = Clock("Europe/Vienna", "2026-03-28 12:00", EVERY, at)
    clock.run(2 * DAY)
    assert clock.sent == [f"2026-03-29 {'03:00' if at == '02:30' else at}", f"2026-03-30 {at}"]


@pytest.mark.parametrize("at", ["01:30", "02:30", "03:30"])
def test_clocks_change_in_autumn(at: str) -> None:
    """The hour from 2 to 3 comes twice on 25 October 2026."""
    clock = Clock("Europe/Vienna", "2026-10-24 12:00", EVERY, at)
    clock.run(2 * DAY)
    assert clock.sent == [f"2026-10-25 {at}", f"2026-10-26 {at}"]


@pytest.mark.parametrize("there", ["America/New_York", "Pacific/Honolulu", "Asia/Tokyo", "Pacific/Auckland"])
def test_travelling_never_sends_a_day_twice(there: str) -> None:
    for hour in range(0, 24, 3):
        clock = Clock("Europe/Vienna", "2026-03-10 12:00", EVERY, "07:30")
        clock.run(hour * 60)
        clock.zone = ZoneInfo(there)
        clock.look()
        clock.run(2 * DAY)
        clock.zone = ZoneInfo("Europe/Vienna")
        clock.look()
        clock.run(2 * DAY)
        days = [one[:10] for one in clock.sent]
        assert len(days) == len(set(days)) and 3 <= len(days) <= 5, (there, hour, clock.sent)


def test_a_time_that_has_passed_when_it_is_set_waits_for_the_next_day() -> None:
    clock = Clock("Europe/Vienna", "2026-03-10 12:00", EVERY, "07:30", useful=72)
    clock.run(60)
    assert clock.sent == []


def test_the_next_time() -> None:
    now = datetime(2026, 3, 10, 12, tzinfo=UTC)  # a Tuesday
    assert coming([1], "07:30", now, set()) == datetime(2026, 3, 17, 7, 30)
    assert coming([1], "13:00", now, set()) == datetime(2026, 3, 10, 13)
    assert coming([1], "13:00", now, {"2026-03-10 13:00"}) == datetime(2026, 3, 17, 13)


# --- what lookups say

TODAY = date(2026, 3, 18)  # a Wednesday


def titles(text: str, ahead: int = 0) -> dict[str, list[str]]:
    found = facts.entries(text, "x")
    assert found is not None
    return {group.what: [one.title for one in group.entries] for group in facts.groups(found, TODAY, ahead)}


def test_tasks_are_sorted_by_when_they_matter() -> None:
    tasks = [
        {"id": 1, "title": "Taxes", "due_date": "2026-03-16", "status": "open"},
        {"id": 2, "title": "Roses", "due_date": "2026-03-18", "due_time": "15:00", "status": "open"},
        {"id": 3, "title": "Milk", "due_date": "2026-03-18", "due_time": "09:00", "status": "open"},
        {"id": 4, "title": "Books", "due_date": "2026-03-19", "status": "open"},
        {"id": 5, "title": "Later", "due_date": "2026-05-01", "status": "open"},
        {"id": 6, "title": "Some day", "due_date": None, "status": "open"},
        {"id": 7, "title": "Bread", "due_date": "2026-03-18", "status": "done", "completed_at": "2026-03-18T08:00:00"},
        {"id": 8, "title": "Old", "due_date": "2026-03-01", "status": "done"},
    ]
    text = json.dumps({"tasks": tasks, "categories": [{"id": 5, "name": "Garden"}]})
    today = {"overdue": ["Taxes"], "today": ["Milk", "Roses"], "undated": ["Some day"], "done": ["Bread"]}
    assert titles(text) == today
    assert titles(text, 1) == {**today, "next": ["Books"]}


def test_other_shapes() -> None:
    events = {
        "items": [
            {"summary": "Choir", "start": {"dateTime": "2026-03-18T18:30:00"}, "end": {"dateTime": "2026-03-18T20:00:00"}},
            {"summary": "Holiday", "start": {"date": "2026-03-19"}},
            {"summary": "Past", "start": {"date": "2026-03-17"}},
        ]
    }  # fmt: skip
    assert titles(json.dumps(events), 1) == {"today": ["Choir"], "next": ["Holiday"]}
    grouped = {"today": {"due": [{"name": "A", "dueDate": "2026-03-18"}]}, "overdue": [{"name": "B", "dueDate": "2026-03-10"}]}  # fmt: skip
    assert titles(json.dumps(grouped)) == {"overdue": ["B"], "today": ["A"]}
    assert titles("Here they are:\n- [ ] Roses (2026-03-18 09:00)\n- [x] Milk\n- [ ] Taxes 2026-03-01") == {
        "overdue": ["Taxes 2026-03-01"], "today": ["Roses (2026-03-18 09:00)"],
    }  # fmt: skip
    assert facts.entries('{"tasks": []}', "x") == []
    assert facts.entries("It will rain until noon.", "x") is None
    assert facts.entries('{"weather": "rain", "degrees": 12}', "x") is None
    assert facts.entries("[" * 100_000, "x") is None
    assert facts.entries("[" * 100_000 + "]" * 100_000, "x") is None


def test_hidden_letters_and_endless_titles() -> None:
    (one,) = facts.entries(json.dumps([{"title": "Ro\u202eses\u200b " + "x" * 400, "due": "2026-03-18"}]), "x") or []
    assert one.title.startswith("Roses") and len(one.title) < 170


# --- which lookup


def tool(name: str, changes: bool = False, required: list[str] | None = None, **values: Any) -> Usable:
    inputs = {"type": "object", "properties": values, "required": required or []}
    return Usable("c", "Tasks", name, "", "", inputs, "p", changes, False, False)


def test_the_right_tool_is_chosen() -> None:
    day = {"type": "string", "format": "date"}
    tools = [
        tool("list_categories"),
        tool("get_task", required=["id"], id={"type": "integer"}),
        tool("add_task", changes=True),
        tool("list_tasks", due_from=day, due_to=day, status={"enum": ["all", "open"]}, words={"type": "string"}),
    ]
    chosen = lookups.choose(tools, 0)
    assert chosen and (chosen[0].name, chosen[1]) == ("list_tasks", {"due_to": "tomorrow", "status": "open"})
    assert lookups.choose(tools, 7)[1]["due_to"] == "in 8 days"  # type: ignore[index]
    assert lookups.choose([tool("search_mail", required=["query"], query={"type": "string"})], 0) is None
    assert lookups.choose([tool("delete_all", changes=True)], 0) is None


def test_moments_get_their_zone() -> None:
    moment = {"type": "string", "format": "date-time"}
    events = tool("list_events", required=["timeMin"], timeMin=moment, timeMax=moment)
    values = lookups.fill(events, 0)
    assert values == {"timeMin": "today", "timeMax": "tomorrow"}
    ready, wrong = lookups.ready(values, events.inputs, TODAY)
    assert not wrong and ready["timeMin"].startswith("2026-03-18T00:00:00") and len(ready["timeMin"]) == 25
    assert ready["timeMax"].startswith("2026-03-19T23:59:59")


# --- words


def material(**more: Any) -> wording.Material:
    entries = [
        facts.Entry("Taxes", "x", date(2026, 3, 16), owed=True),
        facts.Entry("Roses", "x", TODAY, "15:00", owed=True),
        facts.Entry("Milk_and *more*", "x", date(2026, 3, 19), owed=True),
    ]
    base: dict[str, Any] = {
        "wish": "Good morning", "now": datetime(2026, 3, 18, 7, 30), "groups": facts.groups(entries, TODAY, 1),
        "texts": [], "asked": True, "ahead": 1,
    }  # fmt: skip
    return wording.Material(**base | more)


@pytest.mark.parametrize(
    "text",
    [
        "Good morning! Start with [1], which should have been done on Monday.",
        "Today there is one thing: [2] at 15:00. Tomorrow comes [3].",
        "Today is Wednesday, and there are three things in all.",
        "Guten Morgen! Heute steht [2] um 15:00 an, morgen [3].",
        "صباح الخير! اليوم عندك [2]، وغدا [3].",
        "A calm day. Nothing else is due tomorrow.",
    ],
)
def test_true_words_stay(text: str) -> None:
    assert wording.check(text, material()) == ""


@pytest.mark.parametrize(
    "text",
    [
        "You have 7 things to do.",
        "You have five things to do.",
        "Your dentist is on March 25th.",
        "[2] is due on Friday.",
        "[2] is at 16:00.",
        "Don't forget **Call the dentist**.",
        'Don\'t forget "Call the dentist".',
        "Start with [9].",
        "- [1]\n- [2]",
        "See https://example.org for more.",
        "Heute hast du acht Dinge vor.",
        "لا تنسى الموعد يوم السبت.",
        "",
    ],
)
def test_made_up_words_go(text: str) -> None:
    assert wording.check(text, material())


def test_the_draft_is_true() -> None:
    assert wording.draft(material()) == "Today: [2] at 15:00. Overdue: [1]. Tomorrow: [3]."
    week = [facts.Entry(str(n), "x", TODAY + timedelta(day)) for n, day in enumerate((1, 3, 3, 5))]
    coming = material(groups=facts.groups(week, TODAY, 7), ahead=7)
    assert wording.draft(coming) == (
        "There is nothing for today. Tomorrow: [1]. Saturday, 21 March: [2] and [3]. Monday, 23 March: [4]. "
        "The fullest day is Saturday, 21 March."
    )
    long = [facts.Entry(str(n), "x", TODAY + timedelta(day)) for n, day in enumerate((1, 2, 3, 3, 4, 5, 6))]
    assert wording.draft(material(groups=facts.groups(long, TODAY, 7), ahead=7)) == (
        "There is nothing for today. Tomorrow: [1]. More comes on the days after that. "
        "The fullest day is Saturday, 21 March, with [3] and [4]."
    )
    many = material(groups=facts.groups([facts.Entry(str(n), "x", TODAY) for n in range(5)], TODAY, 1))
    assert wording.draft(many) == "Today: [1], [2] and more. Nothing comes tomorrow."
    for about in (material(), coming, many):
        assert wording.check(wording.draft(about), about) == ""


def test_nothing_is_only_said_when_everything_was_seen() -> None:
    partly = material(groups=[], whole=False)
    assert wording.draft(partly) == ""
    one = material(groups=facts.groups([facts.Entry("Roses", "x", TODAY)], TODAY, 0), whole=False)
    assert wording.draft(one) == "Today: [1]."
    for text in ("[1] is on today. Nothing is overdue.", "Only [1], the rest of the day is free.", "[1] und sonst nichts.",
                 "[1] and no other tasks.", "[1]. لا يوجد شيء متأخر."):  # fmt: skip
        assert "nobody knows" in wording.check(text, one)
        assert "nobody knows" not in wording.check(text, material(groups=one.groups))
    assert wording.check("Good morning! [1] is on today.", one) == ""


def test_nobody_knows_the_day_when_nothing_was_looked_up() -> None:
    alone = material(groups=[], asked=False)
    for text in ("There is nothing overdue on your calendar right now.", "There are no overdue items to worry about.",
                 "Good morning! You have no tasks today.", "Your day is free, with nothing planned.",
                 "Heute stehen keine Aufgaben an, nichts ist überfällig.", "لا توجد مهام متأخرة اليوم."):  # fmt: skip
        assert "nobody knows" in wording.check(text, alone), text
    for text in ("Good morning! Have a calm start.", "Nothing beats a cup of tea.", "صباح الخير!"):
        assert wording.check(text, alone) == ""
    assert "nobody knows" not in wording.check("There is nothing overdue.", material(groups=[]))


def test_how_a_day_is_isnt_guessed() -> None:
    alone = material(groups=[], asked=False)
    for text in ("You have time to tend to your greenhouse and spend a quiet moment with Biscuit.",
                 "You have a quiet moment today.", "The coming week looks like a gentle rhythm.",
                 "The fullest day will be the one where you feel most settled.", "Today is quiet.",
                 "Du hast heute etwas Zeit.", "لديك بعض الوقت اليوم."):  # fmt: skip
        assert "nobody knows" in wording.check(text, alone), text
    assert wording.check("Good morning. Today is Wednesday, March 18.", alone) == ""


def test_who_wants_to_hear_about_their_day() -> None:
    folder = Path(__file__).parents[2] / "web/src/words"
    wishes = [wish for name in languages.LANGUAGES
              for wish in re.findall(r'"schedule.(?:morning|evening|weekly)_wish":\s+"(.+)"', (folder / f"{name}.ts").read_text("utf-8"))]  # fmt: skip
    assert len(wishes) == 3 * len(languages.LANGUAGES)
    for wish in (*wishes, "What is on today, and what is overdue", "Was steht heute an?", "How is my week?"):
        assert words.is_about_their_day(wish), wish
    for wish in (
        "A short poem",
        "Tell me a joke",
        "A word of Spanish with an example",
        "What happened today in history?",
    ):
        assert not words.is_about_their_day(wish), wish


def things_on(*days: int) -> wording.Material:
    """One entry for each of these days from now on, for someone who wants to know the fullest day."""
    entries = [facts.Entry(f"Thing {n}", "x", TODAY + timedelta(day)) for n, day in enumerate(days)]
    wish = "What the coming week looks like, and which day is the fullest."
    return material(groups=facts.groups(entries, TODAY, 7), ahead=7, wish=wish)


def test_the_fullest_day() -> None:
    flat = things_on(0, 1, 2, 4, 6)  # Wednesday, Thursday, Friday, Sunday, Tuesday: one thing each
    assert wording.draft(flat).endswith("No day stands out as the fullest.")
    for text in ("The day with the most tasks is the one with four items coming up.",
                 "The day with the most tasks is tomorrow.", "The day with the most items is the one after that.",
                 "The coming week is fullest on Friday.", "Am vollsten ist der Freitag.",
                 "The week is lightest today with one task, then grows heavier tomorrow with two.",
                 "اليوم الأكثر ازدحامًا هو الجمعة.", "ثم تزداد المهام في الأيام التالية."):  # fmt: skip
        assert wording.check(text, flat), text
    for text in ("No day stands out as the fullest.", "Kein Tag ist der vollste.", "لا يوجد يوم هو الأكثر ازدحامًا.",
                 "Neither tomorrow nor Friday is the fullest.", "Tomorrow brings one thing, and three more come later.",
                 "Today there is [1], and four things come after that."):  # fmt: skip
        assert wording.check(text, flat) == "", text
    one = things_on(0, 1, 4, 4, 4)
    assert "Sunday, 22 March: [3], [4] and [5]. The fullest day is Sunday, 22 March." in wording.draft(one)
    for text in ("The fullest day is Sunday, with [3], [4] and [5].", "Sunday has three things. That is the fullest day.",
                 "Sunday, with three things, is the busiest day."):  # fmt: skip
        assert wording.check(text, one) == "", text
    for text in (
        "The fullest day is tomorrow.",
        "No day is the fullest.",
        "Tomorrow is the busiest day, Sunday has three.",
    ):
        assert "the fullest day is Sunday" in wording.check(text, one), text
    two = things_on(1, 1, 3, 3, 5)
    assert "equally full." in wording.draft(two)
    assert "no day has more" in wording.check("The fullest day is tomorrow.", two)
    assert wording.check("Tomorrow and Saturday are equally full, no day has the most.", two) == ""
    now = things_on(0, 0, 0, 1)
    assert wording.draft(now).endswith("The fullest day is today.")
    assert wording.check("The week is busiest on Wednesday, with three things.", now) == ""  # that is today
    for about in (flat, one, two):
        assert wording.check(wording.draft(about), about) == "", wording.draft(about)


def test_names_are_never_translated() -> None:
    """The model made "call the designer" of the plumber, in Arabic, where nobody else could notice."""
    names = [facts.Entry(name, "Tasks", TODAY) for name in ("Return the library books", "Call the plumber")]
    here = material(groups=facts.groups(names, TODAY, 0), wish="بماذا أبدأ اليوم؟")
    assert "own words" in wording.check("ابدأ اليوم بوضع الكتب في المكتبة ثم اتصل بالمصمم.", here)
    assert wording.check("ابدأ اليوم بـ [1] ثم [2].", here) == ""
    arabic = material(groups=facts.groups([facts.Entry("الاتصال بالسباك", "Tasks", TODAY)], TODAY, 0))
    assert "own words" in wording.check("Start by calling the designer.", arabic)
    assert "own words" not in wording.check("ابدأ اليوم بالاتصال.", arabic)


def test_the_other_days_are_only_empty_when_they_are() -> None:
    week = things_on(0, 1, 3, 3, 3, 5)
    for text in ("The fullest day is Saturday. Today has one task, and Monday has one. The other days are empty.",
                 "[1] is on today. The rest of the week is free.", "Heute steht [1] an. Die restlichen Tage sind frei."):  # fmt: skip
        assert "other days" in wording.check(text, week), text
    two = things_on(0, 1)
    assert "other days" not in wording.check("Today there is [1], tomorrow [2]. The other days are empty.", two)


def test_what_is_left_after_what_was_told() -> None:
    busy = things_on(0, 0, 1, 2, 4, 6)
    assert "Tomorrow: [3]. Friday, 20 March: [4]. Sunday, 22 March: [5]." in wording.draft(busy)
    asked = replace(busy, wish="How many things are there this week?")
    assert "Today: [1] and [2], 2 in all. Tomorrow: [3]. 3 more things come on the days after that." in (
        wording.draft(asked)
    )
    for text in ("Today has two things. Tomorrow brings a single task, followed by four more spread across the week.",
                 "You have two things today, one tomorrow, and four more coming up.",
                 "The week ahead holds four distinct tasks. Today there are two.",
                 "Today brings two things. After tomorrow, four more things come.",
                 "In all, four things are on your list.",
                 "Heute sind es zwei Dinge, morgen eins, und danach folgen vier weitere.",
                 "اليوم لديك أمران، وغدا مهمة واحدة، ثم أربع مهام أخرى."):  # fmt: skip
        assert wording.check(text, busy), text
    for text in ("Today has two things. Tomorrow brings a single task, followed by three more spread across the week.",
                 "You have two things today, one tomorrow, and three more coming up.",
                 "You have two things today, and four more by Tuesday.", "Today there are two things, then four more.",
                 "The week ahead holds six things. Today there are two.", "In all, six things are on your list.",
                 "Heute sind es zwei Dinge, morgen eins, und danach folgen drei weitere.",
                 "اليوم لديك أمران، وغدا مهمة واحدة، ثم ثلاث مهام أخرى."):  # fmt: skip
        assert wording.check(text, busy) == "", text


def test_one_day_for_several_things() -> None:
    days = [-3, -1, -1, 0]
    entries = [facts.Entry(f"Thing {n}", "x", TODAY + timedelta(day), owed=True) for n, day in enumerate(days)]
    late = material(groups=facts.groups(entries, TODAY, 0), ahead=0)
    numbers = {title: number for number, title in enumerate(late.numbered, 1)}
    a, b, c = (f"[{numbers[f'Thing {n}']}]" for n in range(3))
    for text in (f"You also have three things that were due yesterday: {a}, {b} and {c}.",
                 "You also have three things that were due yesterday."):  # fmt: skip
        assert wording.check(text, late), text
    for text in (f"Three things are overdue: {a}, {b} and {c}.", f"{b} and {c} were due yesterday.",
                 "Two things were due yesterday.", f"{a} was due on Sunday, {b} and {c} yesterday."):  # fmt: skip
        assert wording.check(text, late) == "", text


def test_the_ready_messages_are_those_of_the_page() -> None:
    words = Path(__file__).parents[2] / "web" / "src" / "words"
    for language in languages.LANGUAGES:
        page = (words / f"{language}.ts").read_text("utf-8")
        for kind in ("morning", "evening", "weekly"):
            found = re.search(rf'"schedule\.{kind}_wish":\s+"([^"]+)"', page)
            assert found and ready.WISHES[found[1]] == (language, kind)
            named = re.search(rf'"schedule\.{kind}": "([^"]+)"', page)
            assert named and ready.NAMES[language][kind] == named[1]


def test_every_language_has_all_the_words_of_the_ready_messages() -> None:
    for language in languages.LANGUAGES:
        assert ready.TEXTS[language].keys() == ready.TEXTS["en"].keys()
        for name, text in ready.TEXTS[language].items():
            assert sorted(re.findall(r"\{\w+\}", text)) == sorted(re.findall(r"\{\w+\}", ready.TEXTS["en"][name])), name
        assert (len(ready.DAYS[language]), len(ready.MONTHS[language])) == (7, 12)


@pytest.mark.parametrize(
    ("language", "kind", "days", "said"),
    [
        ("en", "morning", (-2, 0, 0), "Good morning. Today: **B** and **C**. Overdue: **A**."),
        ("en", "morning", (), "Good morning. Nothing is due today. Nothing is overdue."),
        ("en", "morning", (0, 0, 0, 0, 0), "Good morning. Today: **A**, **B** and 3 more. Nothing is overdue."),
        ("en", "evening", (0, 1), "Still open today: **A**. Tomorrow: **B**."),
        ("en", "evening", (), "Nothing is open any more today. Nothing comes tomorrow."),
        ("en", "weekly", (-2, 0, 0, 1, 2, 4, 6),
         "Today: **B** and **C**. Overdue: **A**. Tomorrow: **D**. The rest comes in the days after that. "
         "The fullest day is today."),
        ("en", "weekly", (0, 1, 2, 2, 2),
         "Today: **A**. Tomorrow: **B**. The rest comes in the days after that. "
         "The fullest day is Friday: **C**, **D** and **E**."),
        ("en", "weekly", (0, 1, 2), "Today: **A**. Tomorrow: **B**. One more comes after that. "
         "No day has more than one thing."),
        ("en", "weekly", (1, 1, 7, 7), "Nothing is due today. Tomorrow: **A** and **B**. The rest comes in the days after that. "
         "The fullest days are tomorrow and next Wednesday."),
        ("en", "weekly", (), "Nothing is due today or in the next seven days."),
        ("en", "weekly", (0, 0), "Today: **A** and **B**. Nothing else comes in the next seven days."),
        ("ar", "morning", (-2, 0, 0), "صباح الخير. اليوم: **B** و**C**. متأخر: **A**."),
        ("ar", "evening", (0,), "ما زال مفتوحًا اليوم: **A**. لا شيء غدًا."),
        ("ar", "weekly", (1, 2, 2), "لا شيء مطلوب اليوم. غدًا: **A**. ويأتي الباقي في الأيام التالية. "
         "أكثر الأيام ازدحامًا الجمعة: **B** و**C**."),
        ("de", "morning", (-2, 0, 0), "Guten Morgen. Heute: **B** und **C**. Überfällig: **A**."),
        ("de", "evening", (0,), "Heute noch offen: **A**. Morgen kommt nichts."),
        ("de", "weekly", (1, 2, 2), "Heute steht nichts an. Morgen: **A**. Der Rest kommt in den Tagen danach. "
         "Am vollsten ist Freitag: **B** und **C**."),
        ("de", "weekly", (1, 1, 7, 7), "Heute steht nichts an. Morgen: **A** und **B**. Der Rest kommt in den Tagen danach. "
         "Am vollsten sind morgen und Mittwoch nächster Woche."),
        ("de", "weekly", (), "Heute und in den nächsten sieben Tagen steht nichts an."),
    ],
)  # fmt: skip
def test_the_ready_messages(language: str, kind: str, days: tuple[int, ...], said: str) -> None:
    ahead = {"morning": 0, "evening": 1, "weekly": 7}[kind]
    entries = [facts.Entry("ABCDEFG"[n], "x", TODAY + timedelta(day), owed=True) for n, day in enumerate(days)]
    wish = next(wish for wish, about in ready.WISHES.items() if about == (language, kind))
    about = material(groups=facts.groups(entries, TODAY, ahead), ahead=ahead, wish=wish)
    assert ready.is_ready(about) and ready.words(about) == said


def test_the_ready_messages_dont_say_more_than_is_known() -> None:
    for wish in ready.WISHES:
        assert ready.words(material(groups=[], wish=wish, whole=False)) == ""
        one = facts.groups([facts.Entry("A", "x", TODAY)], TODAY, 7)
        said = ready.words(material(groups=one, wish=wish, whole=False, ahead=7))
        assert "**A**" in said and "othing" not in said and "لا" not in said and "nichts" not in said
        assert not ready.is_ready(material(wish=wish, texts=[("mail", "Hello")]))
        assert not ready.is_ready(material(wish=wish + " And a joke.", asked=True))


def test_the_list_is_not_said_twice() -> None:
    assert wording.tidy("One thing tomorrow. [1], [2], and [3]", ["A", "B", "C"]) == "One thing tomorrow."
    assert wording.tidy("First comes [1], then [2].", ["A", "B"]) == "First comes [1], then [2]."


def test_how_many_things_a_day_has() -> None:
    about = things_on(0, 1, 4, 4, 4)
    for text in ("Tomorrow has two things.", "You have three things today.", "Am Sonntag sind es zwei Dinge.",
                 "Friday has one task.", "Sunday has a single task.", "Am Samstag steht eine Aufgabe an.",
                 "Some tasks are waiting on Saturday.", "يوم السبت لديك مهمة واحدة."):  # fmt: skip
        assert "on the list" in wording.check(text, about), text
    for text in (
        "Sunday has three things.",
        "Three things come on Sunday.",
        "Four things come after today.",
        "Tomorrow brings one small thing.",
        "There are no tasks on Friday.",
        "One of the things on Sunday is [3].",
    ):
        assert wording.check(text, about) == "", text


def test_what_is_due_today_is_not_overdue() -> None:
    assert "isn't overdue" in wording.check("Good morning. [2] is still open from before.", material())
    assert wording.check("[2] is today. [1] is still open from before.", material()) == ""
    assert "something today" in wording.check("Good morning. There is nothing on the list for today.", material())
    assert wording.check("Nothing else comes today.", material()) == ""
    assert "more than once" in wording.check("First [2]. Then [1] and [2].", material())


def test_what_is_overdue_is_called_so() -> None:
    for text, better in (
        ("You also have [1].", "You also have [1] (overdue)."),
        ("[1] is waiting from Sunday, then [2].", "[1] (overdue) is waiting from Sunday, then [2]."),
        ("لديك أيضًا [1] و[2].", "لديك أيضًا [1] (متأخر) و[2]."),
        ("Du hast heute [2] und noch [1].", "Du hast heute [2] und noch [1] (überfällig)."),
        ("[1] is overdue. Then [2].", "[1] is overdue. Then [2]."),
        ("Begin with [2].", "Begin with [2]."),
    ):
        assert wording.called_late(text, material()) == better
    assert wording.check("You have [2] today, and [1] overdue.", material()) == ""
    assert "just say overdue" in wording.check("You have [2] and the overdue [1] today.", material())


def test_how_many_are_overdue() -> None:
    entries = [facts.Entry(name, "x", date(2026, 3, day), owed=True) for name, day in
               (("Apples", 4), ("Roses", 13), ("Hedge", 16), ("Milk", 18), ("Soil", 18))]  # fmt: skip
    many = material(groups=facts.groups(entries, TODAY, 0), ahead=0)
    for wrong in (
        "You have five things. The first two are overdue: [1] and [2].",
        "There are three tasks waiting from last week.",
        "Zwei davon sind überfällig: [1] und [2].",
        "Aus der letzten Woche ist [1] da.",
    ):
        assert wording.check(wrong, many), wrong
    for right in (
        "Two things are for today and three are overdue.",
        "Three of five are overdue, first [1] and [2].",
        "Overdue since 4 March is [1].",
        "Heute sind es zwei Dinge, und drei sind überfällig.",
        "Some are overdue, like [1], and two are for today.",
    ):
        assert wording.check(right, many) == "", right


def test_what_a_small_model_gets_wrong_is_put_right() -> None:
    titles = ["Clean the oven", "Call Sam"]
    assert (
        wording.tidy("Two things. First [1].\n\n[1] Clean the oven\n[2] Call Sam", titles) == "Two things. First [1]."
    )
    assert wording.tidy("Today you clean the oven, and then “Call Sam”.", titles) == "Today you [1], and then [2]."
    assert wording.tidy("First **Clean the oven** [1], then [2].", titles) == "First [1], then [2]."
    assert wording.tidy("[2]", titles) == "[2]"
    assert wording.tidy("Today: [1] [2].", titles) == "Today: [1], [2]."
    assert wording.tidy("Tomorrow, you will call [2].", titles) == "Tomorrow, you will [2]."
    assert wording.tidy("Two things today. Here is the full list:", titles) == "Two things today."
    assert wording.tidy('Two things.\n\n<result from="x">\n[1], Friday\n</result>', titles) == "Two things."
    assert wording.tidy("Tomorrow there is ([1]) and [[2]].", titles) == "Tomorrow there is [1] and [2]."
    for text in ("[1] ist bereits erledigt.", "[1] is already done.", "All of it is finished."):
        assert wording.check(text, material()) == "nothing on the list is done yet"
    for text in ("[1] is waiting to be done.", "[1] ist noch nicht erledigt.", "[1] muss erledigt werden."):
        assert wording.check(text, material()) == ""
    free = material(groups=facts.groups([facts.Entry("Roses", "x", TODAY)], TODAY, 0))
    assert wording.check("Remember the overdue things too.", free) == "nothing is overdue"
    assert wording.check("Nothing is overdue.", free) == ""


def test_a_title_is_not_told_in_other_words() -> None:
    one = facts.groups([facts.Entry("Repair the garden fence", "x", TODAY), facts.Entry("Choir", "x", TODAY)], TODAY, 0)
    about = material(groups=one)
    for text in ("The fence repair comes first, [1].", "Today is choir.", "A day for repairing the garden."):
        assert "own words" in wording.check(text, about)
    for text in ("[1] comes first, then [2].", "Two things, and the first is [1]."):
        assert wording.check(text, about) == ""


def test_what_all_titles_share_may_be_said() -> None:
    lessons = facts.groups([facts.Entry(f"Lesson {number}", "x", TODAY) for number in range(1, 4)], TODAY, 0)
    assert wording.check("Three lessons today, first [1].", material(groups=lessons)) == ""


def test_titles_are_put_in_exactly() -> None:
    assert wording.filled("First [3].", material().numbered) == "First **Milk\\_and \\*more\\***."


def test_words_about_a_text() -> None:
    weather = material(groups=[], texts=[("Weather", "Rain until 11:00, then 14 degrees. Storm on 2026-03-20.")])
    assert (
        wording.check("It rains until 11:00. Later it gets 14 degrees, and on Friday there is a storm.", weather) == ""
    )
    assert wording.check("It gets 25 degrees.", weather)


# --- in the app


def morning(found: dict[str, Any] | None = None, **more: Any) -> dict[str, Any]:
    return {
        "name": "Morning", "days": EVERY, "time": "07:30", "wish": "Say good morning and what is on today.",
        "lookups": [{"connector": found["id"]}] if found else [], "model": "fake-openai/speaks", **more,
    }  # fmt: skip


def at(here: World, time: str) -> None:
    then = datetime.combine(date.today(), datetime.strptime(time, "%H:%M").time())
    here.engine.scheduled.now = then.astimezone


async def add(here: World, values: dict[str, Any], waits: tuple[float, ...] = (0.01, 0.01)) -> str:
    here.engine.scheduled.waits = waits  # type: ignore[assignment]
    id = str((await here.http.post("/api/scheduled", json=values)).raise_for_status().json()["id"])
    here.engine.store.run("UPDATE scheduled SET since = 1")  # as if it had been there for long
    return id


async def today(here: World) -> Page:
    scheduled = here.engine.scheduled
    scheduled.look()
    while scheduled._queue and not scheduled._queue.done():
        await asyncio.sleep(0.01)
    chat = scheduled.today(make=False)
    assert chat
    return await here.follow(chat)


def part(page: Page, kind: str, index: int = -1) -> Any:
    return next((one for one in page.messages[index]["parts"] if one["kind"] == kind), None)


def test_a_message_comes_once_with_exact_facts(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        here.models.orders = "Good morning! Start with [1]."
        at(here, "07:29")
        await add(here, morning(found))
        here.engine.scheduled.look()
        assert here.engine.scheduled.today(make=False) is None
        at(here, "07:30")
        page = await today(here)
        here.engine.scheduled.look()
        await asyncio.sleep(0.05)
        assert len((await today(here)).messages) == 1
        (message,) = page.messages
        assert message["state"] == "done" and message["parent"] is None
        assert part(page, "text")["text"] == "Good morning! Start with **Water the tomatoes**."
        groups = {
            one["what"]: [each["title"] for each in one["entries"]] for one in part(page, "facts")["data"]["groups"]
        }
        assert groups["today"] == ["Water the tomatoes"]
        assert [one["tool"] for one in here.connectors.calls] == ["list_tasks"]
        assert here.noticed == [("Morning", "Good morning! Start with Water the tomatoes.", page.chat)]
        state = (await here.http.get("/api/state")).json()
        assert [one["today"] for one in state["chats"]] == [True]
        assert state["scheduled"][0]["next"] == f"{date.today() + timedelta(1)}T07:30"

    live(check)


def test_the_calendar_of_the_person_is_looked_into(live: Live) -> None:
    async def check(here: World) -> None:
        here.engine.store.set("keys_in_file", True)  # tests never touch the keyring
        link = f"{here.connector_home}/calendar/home.ics"
        await here.http.patch("/api/connectors/l-ai-calendar", json={"link": link, "local_only": False})
        at(here, "07:30")
        here.models.orders = "Tomorrow at 9:30: [1]."
        await add(here, morning({"id": "l-ai-calendar"}, ahead=1))
        groups = part(await today(here), "facts")["data"]["groups"]
        found = [(one["title"], one["time"]) for group in groups for one in group["entries"]]
        assert ("Dentist", "09:30") in found

    live(check)


def test_made_up_words_never_arrive(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Your dentist is at 10:00.\n---\nStart with [1]."
        await add(here, morning(found))
        assert part(await today(here), "text")["text"] == "Start with **Water the tomatoes**."
        here.models.orders = "Start with [1]. Your dentist is at 10:00. And then rest."
        await add(here, morning(found, time="07:50"))
        assert part(await today(here), "text")["text"] == "Start with **Water the tomatoes**."
        here.models.orders = "Your dentist is at 10:00. Good morning."
        await add(here, morning(found, time="07:45"))
        page = await today(here)
        assert len(page.messages) == 3
        # Nothing of that can stay, so the app says it itself.
        assert part(page, "text")["text"] == "Today: **Water the tomatoes**. Nothing is overdue."
        assert part(page, "facts")["data"]["why"] == "" and part(page, "facts")["data"]["groups"]

    live(check)


@pytest.mark.parametrize("wish", ["كم مهمة لدي هذا الأسبوع؟", "How many tasks do I have this week?"])
def test_the_app_counts_in_every_language(live: Live, wish: str) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "لديك ثلاث مهام: واحدة متأخرة، اثنتان اليوم واثنتان غدًا."
        await add(here, morning(found, wish=wish, ahead=7))
        page = await today(here)
        assert here.models.log == [], "a model counts wrong"
        assert re.search(r"\b5\b", part(page, "text")["text"]) and part(page, "facts")["data"]["why"] == ""

    live(check)


def test_choosing_some_of_them_gets_the_line(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Of high priority: [1]."
        await add(here, morning(found, wish="Which of my tasks are high priority?"))
        page = await today(here)
        assert part(page, "facts")["data"]["why"] == "partly"

    live(check)


def test_nobody_waits_for_words_without_an_end(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]. " + "And then have a wonderful time with everything you do. " * 60
        await add(here, morning(found, wish="What should I begin with, and why?"))
        page = await today(here)
        assert part(page, "text")["text"] == "Today: **Water the tomatoes**. Nothing is overdue."
        assert len(here.models.log) == 1, "it would do that again"

    live(check)


@pytest.mark.parametrize("how", ["paused", "model", "none"])
def test_the_plain_facts_come_without_a_model(live: Live, how: str) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        if how == "none":
            here.engine.store.set("model", None)
        if how == "paused":

            class Paused:
                limit = 4000

                async def prepare(self, _: Any) -> None:
                    raise ModelProblem("paused")

            here.engine.replies.models.find = lambda _: Paused()  # type: ignore[method-assign,assignment,return-value]
        await add(here, morning(found, model={"model": "fake-openai/overloaded"}.get(how)))
        page = await today(here)
        data = part(page, "facts")["data"]
        assert data["why"] == {"paused": "paused", "model": "overloaded", "none": "no_model"}[how]
        assert page.messages[-1]["state"] == "done" and part(page, "step") is None
        assert "Water the tomatoes" in json.dumps(data["groups"]) and "Water the tomatoes" in here.noticed[0][1]

    live(check)


def test_after_a_crash_it_is_written_once(tmp_path: Path) -> None:
    async def check() -> None:
        async with world(tmp_path) as here:
            here.connectors.wait = 5.0
            here.connectors.tools["slow"] = here.connectors.tools["tasks"]
            found = await here.connect("slow")
            at(here, "08:00")
            await add(here, morning(found))
            here.engine.scheduled.look()
            async with asyncio.timeout(5):
                while not here.engine.store.one("SELECT 1 FROM actions"):
                    await asyncio.sleep(0.01)
        here.connectors.wait = 0.0
        async with world(tmp_path, here) as after:
            at(after, "08:05")
            after.models.orders = "Start with [1]."
            async with asyncio.timeout(5):
                while not after.engine.store.one("SELECT 1 FROM sent WHERE state = 'done'"):
                    await asyncio.sleep(0.01)
            page = await today(after)
            assert len(page.messages) == 1
            assert [one["kind"] for one in page.messages[0]["parts"]] == ["scheduled", "action", "text", "facts"]

    asyncio.run(check())


def test_a_connector_that_is_away_for_a_moment(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]."
        usual, tries = here.engine.connectors.call, []

        async def call(usable: Any, values: Any, *_: Any) -> Any:
            tries.append(1)
            return await usual(usable, values) if len(tries) > 2 else Outcome("not_sent", "", LinkProblem("unreachable"))  # fmt: skip

        here.engine.connectors.call = call  # type: ignore[method-assign,assignment]
        await add(here, morning(found))
        page = await today(here)
        assert len(tries) == 3 and part(page, "text") and part(page, "facts")["data"]["trouble"] == []
        tries.clear()
        await add(here, morning(found, time="07:50"), ())
        page = await today(here)
        assert part(page, "facts")["data"]["trouble"] == [
            {"from": "tasks", "problem": "unreachable", "connector": found["id"]}
        ]
        assert part(page, "text") is None or "[" not in part(page, "text")["text"]

    live(check)


@pytest.mark.parametrize("how", ["removed", "switched_off", "unreachable"])
def test_no_model_calls_a_day_free_when_nothing_was_looked_up(live: Live, how: str) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Good morning! Nothing is overdue."
        await add(here, morning(found))
        if how == "removed":
            (await here.http.delete(f"/api/connectors/{found['id']}")).raise_for_status()
        elif how == "switched_off":
            (await here.http.patch(f"/api/connectors/{found['id']}", json={"on": False})).raise_for_status()
        else:
            answer = Outcome("not_sent", "", LinkProblem("unreachable"))
            here.engine.connectors.call = AsyncMock(return_value=answer)  # type: ignore[method-assign]
        asked = len(here.models.log)
        page = await today(here)
        assert part(page, "text") is None and len(here.models.log) == asked
        data = part(page, "facts")["data"]
        assert data["trouble"] == [{"from": "tasks", "problem": how, "connector": found["id"]}] and data["why"] == ""
        assert "couldn't be looked up" in part(page, "facts")["text"]
        assert here.noticed == [("Morning", "tasks couldn't be looked up.", page.chat)]
        found = (await here.http.get("/api/search", params={"q": "tasks looked"})).raise_for_status().json()
        assert "couldn't be looked up" in "".join(text for text, _ in found["messages"][0]["pieces"])

    live(check)


def test_two_sent_by_hand_both_come(live: Live) -> None:
    async def check(here: World) -> None:
        at(here, "06:00")
        found = await here.connect("tasks")
        ids = [await add(here, morning(found, name=name)) for name in ("First", "Second", "Third")]
        for id in (*ids, ids[1]):  # nobody waits for the first one to be there, and one is asked for twice
            await here.engine.scheduled.send_now(id)
        page = await today(here)
        names = [part(page, "scheduled", index)["data"]["name"] for index in range(len(page.messages))]
        assert names == ["First", "Second", "Third"]
        assert {one["state"] for one in page.messages} == {"done"}

    live(check)


def test_a_message_that_looks_nowhere_says_so(live: Live) -> None:
    async def check(here: World) -> None:
        at(here, "08:00")
        here.models.orders = "There is nothing overdue on your calendar right now."
        await add(here, morning(example="morning"))
        page = await today(here)
        assert part(page, "text") is None
        data = part(page, "facts")["data"]
        assert data["why"] == "nowhere" and data["looked"] is False
        assert not here.models.log  # what a model would say about the day is a guess
        here.models.orders = "Good morning! Nothing is overdue today."
        await add(here, morning(time="07:50", wish="Something kind to begin with."))
        page = await today(here)
        assert part(page, "text")["text"] == "Good morning!" and part(page, "facts")["data"]["why"] == ""

    live(check)


def test_words_about_a_part_dont_pass_for_the_whole(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        gone = await here.connect("notes")
        at(here, "08:00")
        here.models.orders = "Start with [1]. Nothing is overdue."
        await add(here, morning(found, lookups=[{"connector": found["id"]}, {"connector": gone["id"]}]))
        (await here.http.delete(f"/api/connectors/{gone['id']}")).raise_for_status()
        page = await today(here)
        assert part(page, "text")["text"] == "Today: **Water the tomatoes**."  # nothing about what is overdue
        assert "Not everything could be looked up" in json.dumps(here.models.log[-1]["body"])

    live(check)


def test_private_lookups_stay_with_models_here(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks", local_only=True)
        at(here, "08:00")
        here.models.orders = "A calm day."
        await add(here, morning(found))
        page = await today(here)
        assert "Water the tomatoes" in json.dumps(part(page, "facts")["data"])  # the person sees it
        assert "tomatoes" not in json.dumps([one["body"] for one in here.models.log])
        await here.send(page, "What is on today?")
        await page.finished()
        assert "tomatoes" not in json.dumps([one["body"] for one in here.models.log])

    live(check)


def test_a_schedule_never_changes_anything(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        chosen = {"connector": found["id"], "tool": "delete_task", "values": {"id": 11}}
        await add(here, morning(lookups=[chosen]))
        page = await today(here)
        assert here.connectors.calls == []
        assert part(page, "facts")["data"]["trouble"] == [
            {"from": "tasks", "problem": "nothing_fits", "connector": found["id"]}
        ]

    live(check)


def test_questions_about_today(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]."
        await add(here, morning(found))
        page = await today(here)
        await here.http.patch(f"/api/chats/{page.chat}", json={"model": "fake-address/doer"})
        here.models.orders = ""
        await here.send(page, 'The first one is done.\ncall tasks_complete_task {"id": 11}')
        assert (await page.finished())["state"] == "waiting"
        card = part(page, "action")["data"]
        assert (card["tool"], card["meant"]) == ("complete_task", {"id": "Water the tomatoes"})
        roles = [one["role"] for one in here.models.log[-1]["body"]["messages"]]
        assert all(one != other or one == "tool" for one, other in pairwise(roles)), roles
        assert "Water the tomatoes" in json.dumps(here.models.log[-1]["body"])

    live(check)


def test_old_lists_dont_pass_for_new_ones(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]."
        id = await add(here, morning(found))
        page = await today(here)

        async def again() -> None:
            before = len(page.messages)
            (await here.http.post(f"/api/scheduled/{id}/send", json={})).raise_for_status()
            await page.until(lambda: len(page.messages) > before)
            await page.finished()

        await again()
        await again()
        (await here.http.patch(f"/api/connectors/{found['id']}", json={"on": False})).raise_for_status()
        await again()
        await here.send(page, "What do I still have to do today?")
        await page.finished()
        body = json.dumps(here.models.log[-1]["body"])
        assert body.count("the scheduled message") == 1  # only the newest, which says what isn't known
        assert "Water the tomatoes" not in body and "An older list may be wrong" in body
        assert "In the settings of the app" in body and "off for now, so you can't look there" in body

    live(check)


def test_a_list_from_before_the_switch_is_called_old(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]."
        await add(here, morning(found))
        page = await today(here)
        old = "which is switched off now, so it may have changed since"
        await here.send(page, "What do I still have to do today?")
        await page.finished()
        assert old not in json.dumps(here.models.log[-1]["body"])
        (await here.http.patch(f"/api/connectors/{found['id']}", json={"on": False})).raise_for_status()
        await here.send(page, "And what do I still have to do today?")
        await page.finished()
        body = json.dumps(here.models.log[-1]["body"])
        assert old in body and "Water the tomatoes" in body
        note = part(page, "note")["data"]  # the app says it itself: a model may forget it
        assert (note["what"], note["name"], note["since"]) == ("switched_off", "tasks", page.messages[0]["created"])
        await here.send(page, "And tomorrow?")
        await page.finished()
        assert part(page, "note") is None  # once is enough
        speaks = {"model": "fake-openai/speaks"}
        (await here.http.patch(f"/api/chats/{page.chat}", json=speaks)).raise_for_status()
        honest = "Tasks is off, so this is the list from this morning."
        here.models.orders = f"It was off before, but I was able to retrieve the list for you.\n---\n{honest}"
        await here.send(page, "What is due today?")
        await page.finished()
        assert page.text() == honest

    live(check)


def test_of_an_older_list_only_the_later_days_are_left(live: Live) -> None:
    """The week from this morning still says what comes on Friday, but no more what is overdue or due today."""

    async def check(here: World) -> None:
        def task(id: int, title: str, day: int) -> dict[str, Any]:
            due = (date.today() + timedelta(day)).isoformat()
            return {"id": id, "title": title, "due_date": due, "category": "", "priority": "", "notes": "", "status": "open"}  # fmt: skip

        found = await here.connect("tasks")
        at(here, "08:00")
        here.connectors.tasks = [task(1, "Call the baker", -1), task(2, "Sweep", 0), task(3, "Repot the fern", 4)]
        here.models.orders = "Good morning. [2] is on today."
        await add(here, morning(found, ahead=7))
        await today(here)
        here.connectors.tasks = [task(2, "Sweep", 0), task(4, "Oil the gate", 1)]
        await add(here, morning(found, name="Evening", time="07:45", ahead=1))
        page = await today(here)
        await here.send(page, "What is overdue?")
        await page.finished()
        body = json.dumps(here.models.log[-1]["body"])
        assert "Oil the gate" in body and "Repot the fern" in body
        assert "Call the baker" not in body and body.count("Sweep") == body.split("Evening")[1].count("Sweep")

    live(check)


def test_changing_and_removing(live: Live) -> None:
    async def check(here: World) -> None:
        id = await add(here, morning(example="morning"))
        odd: list[dict[str, Any]] = [{"time": "25:00"}, {"days": []}, {"days": [7]}, {"useful": 2}, {"name": " "}]
        for wrong in (*odd, {"x": 1}, {}):
            assert (await here.http.patch(f"/api/scheduled/{id}", json=wrong)).status_code == 400, wrong
        (await here.http.patch(f"/api/scheduled/{id}", json={"on": False})).raise_for_status()
        (one,) = (await here.http.get("/api/state")).json()["scheduled"]
        assert (one["on"], one["next"], one["example"]) == (False, None, "morning")
        at(here, "08:00")
        here.engine.scheduled.look()
        assert here.engine.scheduled.today(make=False) is None
        here.models.orders = "Good morning."
        chat = (await here.http.post(f"/api/scheduled/{id}/send")).json()["chat"]
        page = await here.follow(chat)
        await page.until(lambda: page.messages and page.messages[-1]["state"] == "done")
        assert here.noticed == []  # it was asked for, so nobody needs to be told
        (await here.http.delete(f"/api/scheduled/{id}")).raise_for_status()
        assert (await here.http.get("/api/state")).json()["scheduled"] == []
        assert (await here.http.post(f"/api/messages/{page.messages[-1]['id']}/retry", json={})).status_code == 404

    live(check)


def test_trying_again_never_loses_a_good_message(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Start with [1]."
        await add(here, morning(found))
        page = await today(here)
        good, message = page.messages[-1]["parts"], page.messages[-1]["id"]
        kept = [tuple(one)[1:] for one in here.engine.store.all("SELECT * FROM turns WHERE message = ?", message)]
        usual = here.engine.connectors.call

        async def again() -> list[dict[str, Any]]:
            (await here.http.post(f"/api/messages/{message}/retry", json={})).raise_for_status()
            assert (await page.finished())["state"] == "done"
            return list(page.messages[-1]["parts"])

        def same(parts: list[dict[str, Any]]) -> bool:
            return [(one["kind"], one["text"], one["data"]) for one in parts] == [
                (one["kind"], one["text"], one["data"]) for one in good
            ]

        here.engine.scheduled.waits = (0.01, 60)  # type: ignore[assignment]  # who sits there waits only once
        answer = Outcome("not_sent", "", LinkProblem("unreachable"))
        away = here.engine.connectors.call = AsyncMock(return_value=answer)  # type: ignore[method-assign]
        parts = await again()
        assert away.await_count == 2
        assert same(parts[:-1])
        note = parts[-1]["data"]
        assert (note["what"], note["name"]) == ("from_before", "tasks") and note["since"] < time.time()
        assert (note["problem"], note["connector"]) == (
            "unreachable",
            found["id"],
        )  # the page says why, and leads there
        parts = await again()  # and once more: it is still from the first time
        assert same(parts[:-1]) and parts[-1]["data"] == note
        turns = here.engine.store.all("SELECT * FROM turns WHERE message = ?", message)
        assert [tuple(one)[1:] for one in turns] == kept

        rows = here.engine.actions.of(message)
        assert [bool(here.engine.actions.result(row)) for row in rows] == [True, False, False]
        assert len(here.engine.actions.said_by(found["id"])) == 1

        begun = asyncio.Event()

        async def slow(*_: Any) -> Outcome:
            begun.set()
            await asyncio.sleep(60)
            raise AssertionError

        here.engine.connectors.call = slow  # type: ignore[method-assign,assignment]
        (await here.http.post(f"/api/messages/{message}/retry", json={})).raise_for_status()
        await begun.wait()
        (await here.http.post(f"/api/chats/{page.chat}/stop", json={})).raise_for_status()
        assert (await page.finished())["state"] == "done"
        parts = page.messages[-1]["parts"]
        assert same(parts[:-1]) and parts[-1]["data"] == note  # that one was tried in vain is still true

        here.engine.connectors.call = usual  # type: ignore[method-assign]
        here.connectors.tasks[0]["title"] = "Water the lemon tree"
        parts = await again()
        assert not same(parts) and parts[-1]["kind"] != "note" and "lemon tree" in json.dumps(parts)

    live(check)


def test_a_try_that_found_something_replaces_one_that_did_not(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        usual, answer = here.engine.connectors.call, Outcome("not_sent", "", LinkProblem("unreachable"))
        here.engine.connectors.call = AsyncMock(return_value=answer)  # type: ignore[method-assign]
        await add(here, morning(found), ())
        page = await today(here)
        for call, trouble in ((AsyncMock(return_value=answer), 1), (usual, 0)):
            here.engine.connectors.call = call  # type: ignore[method-assign]
            (await here.http.post(f"/api/messages/{page.messages[-1]['id']}/retry", json={})).raise_for_status()
            await page.finished()
            assert len(part(page, "facts")["data"]["trouble"]) == trouble and part(page, "note") is None

    live(check)
