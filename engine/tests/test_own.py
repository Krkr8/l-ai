"""The work behind the tools that L-Ai brings along, each by itself."""

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from l_ai.hub import Hub
from l_ai.own import NotThere, agenda, apps, reader, saving, sums
from l_ai.own.reminders import Reminders
from l_ai.store import Store

# --- sums and days


@pytest.mark.parametrize(
    ("asked", "answer"),
    [
        ("1234 * 56.7", "69967.8"), ("15% of 80", "12"), ("80 + 15%", "92"), ("0.1 + 0.2", "0.3"),
        ("sqrt(2)", "1.41421356237"), ("2^10", "1024"), ("(3 + 4) × 5 ÷ 2", "17.5"), ("mean(3, 4, 8)", "5"),
        ("١٢ + ٣", "15"), ("1/3", "0.333333333333"),
    ],
)  # fmt: skip
def test_sums(asked: str, answer: str) -> None:
    assert answer in sums.work_out(asked)


@pytest.mark.parametrize(
    "attack",
    ["9**9**9**9", "__import__('os')", "(1).__class__", "factorial(10**9)", "[1]*10**10", "1/0", "'a'*9", "x", "", "(" * 500],
)  # fmt: skip
def test_only_sums_are_worked_out(attack: str) -> None:
    with pytest.raises(NotThere):
        sums.work_out(attack)


def test_days() -> None:
    said = sums.days("2027-01-10", "2027-03-01")
    assert "50 days" in said and "7 weeks and 1 day" in said
    assert "2028-02-29" in sums.days("2027-11-29", add={"months": 3})
    assert "2027-02-28" in sums.days("2027-01-31", add={"months": 1})
    with pytest.raises(NotThere):
        sums.days("soon")


def test_one_day_alone_is_counted_from_today() -> None:
    """A small model that forgot the other day made up a number, because nobody told it."""
    today = date(2026, 12, 27)
    later = sums.days("2027-03-28", today=today)
    assert "28 March 2027: 91 days" in later and "from today" in later
    assert "5 days, backwards" in sums.days("2026-12-22", today=today)
    with pytest.raises(NotThere, match=r"Nothing was counted.*as the end"):
        sums.days("2026-12-27", today=today)
    assert "from today" not in sums.days("2027-03-28", add={"weeks": 1}, today=today)


# --- a page of the web


@pytest.mark.parametrize(
    "address",
    [
        "http://localhost/", "http://127.0.0.1/x", "http://[::1]/", "10.0.0.4", "http://nas.local/", "http://nas/",
        "https://pc.tail1234.ts.net/", "file:///etc/passwd", "https://a:b@example.org/", "https://example.org:8443/",
        "http://2130706433/", "https://exa mple.org/", "http://example.org:x/",
    ],
)  # fmt: skip
def test_private_places_are_no_pages(address: str) -> None:
    with pytest.raises(NotThere):
        reader.public(address)


def test_public_pages_are() -> None:
    assert reader.public("example.org/a?b=c") == "https://example.org/a?b=c"
    assert reader.public(" http://example.org/ ") == "http://example.org/"


def test_what_a_page_says() -> None:
    page = """<html><head><title>Beans &amp; more</title><style>p{}</style></head><body><nav>Home</nav><script>x()</script>
    <article><h1>Beans</h1><p>Sow them in <b>May</b>.</p><ul><li>water</li><li>sun</li></ul>
    <a href="/more">Read on</a></article><footer>Imprint</footer></body></html>"""
    title, text = reader.as_words(page, "https://example.org/x")
    assert title == "Beans & more" and "Sow them in May." in text.replace("**", "")
    assert "water" in text and "x()" not in text and "Imprint" not in text


# --- saving


@pytest.mark.parametrize(
    ("asked", "name"),
    [
        ("notes.md", "notes.md"), ("Shopping list", "Shopping list.md"), ("../../etc/passwd", "passwd.md"),
        ("run.bat", "run.bat.txt"), ("a.desktop", "a.desktop.txt"), ("C:\\x\\table.csv", "table.csv"),
        ("what?.txt", "what.txt"), ("a.EXE", "a.EXE.txt"), ("photo\u202egnp.exe", "photognp.exe.txt"),
        ("قائمة.txt", "قائمة.txt"), (".bashrc", "bashrc.md"),
    ],
)  # fmt: skip
def test_names_of_files(asked: str, name: str) -> None:
    assert saving.tidy(asked) == name


@pytest.mark.parametrize("name", ["", "...", "con", "NUL.txt", "/"])
def test_names_that_cant_be(name: str) -> None:
    with pytest.raises(NotThere):
        saving.tidy(name)


def test_nothing_is_written_over(tmp_path: Path) -> None:
    where = tmp_path / "new"
    first, second = saving.save(where, "list.md", "milk"), saving.save(where, "list.md", "bread")
    third = saving.save(where, "run.bat.txt", "x"), saving.save(where, "run.bat.txt", "y")
    assert "list.md" in first and "list (2).md" in second and "run.bat (2).txt" in third[1]
    assert (where / "list.md").read_text() == "milk\n" and (where / "list (2).md").read_text() == "bread\n"


# --- the calendar

BERLIN = ZoneInfo("Europe/Berlin")


def ics(*events: str) -> bytes:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//x//EN"]
    for number, event in enumerate(events):
        uid = [] if "UID:" in event else [f"UID:{number}"]
        lines += ["BEGIN:VEVENT", *uid, *event.split("|"), "END:VEVENT"]
    return "\r\n".join([*lines, "END:VCALENDAR", ""]).encode()


def shown(content: bytes, first: date, last: date) -> list[tuple[str, str, str]]:
    return [
        (one["title"], one["date"], one["time"] + (f" to {one['end']}" if "end" in one else ""))
        for one in agenda.entries(content, first, last, BERLIN)
    ]


def test_series_stay_at_their_hour_when_the_clocks_change() -> None:
    choir = "SUMMARY:Choir|DTSTART;TZID=Europe/Berlin:20270315T190000|DTEND;TZID=Europe/Berlin:20270315T210000|RRULE:FREQ=WEEKLY"
    found = shown(ics(choir), date(2027, 3, 15), date(2027, 4, 5))
    assert found == [
        ("Choir", day, "19:00 to 21:00") for day in ("2027-03-15", "2027-03-22", "2027-03-29", "2027-04-05")
    ]
    assert shown(ics(choir), date(2027, 3, 16), date(2027, 3, 21)) == []


def test_days_that_were_left_out_or_moved() -> None:
    series = (
        "UID:c|SUMMARY:Class|DTSTART:20270301T080000Z|DURATION:PT1H|RRULE:FREQ=DAILY;COUNT=5|EXDATE:20270302T080000Z"
    )
    moved = "UID:c|RECURRENCE-ID:20270303T080000Z|SUMMARY:Class, later|DTSTART:20270303T120000Z|DURATION:PT1H"
    gone = "UID:d|SUMMARY:Off|STATUS:CANCELLED|DTSTART:20270301T080000Z"
    found = shown(ics(series, moved, gone), date(2027, 3, 1), date(2027, 3, 31))
    assert found == [
        ("Class", "2027-03-01", "09:00 to 10:00"), ("Class, later", "2027-03-03", "13:00 to 14:00"),
        ("Class", "2027-03-04", "09:00 to 10:00"), ("Class", "2027-03-05", "09:00 to 10:00"),
    ]  # fmt: skip


def test_whole_days_and_long_ones() -> None:
    trip = "SUMMARY:Trip|DTSTART;VALUE=DATE:20270310|DTEND;VALUE=DATE:20270313"
    birthday = "SUMMARY:Birthday|DTSTART;VALUE=DATE:20200311|RRULE:FREQ=YEARLY;UNTIL=20300101"
    broken = "SUMMARY:Broken|DTSTART:20270311T080000Z|RRULE:FREQ=SOMETIMES"
    found = agenda.entries(ics(trip, birthday, broken), date(2027, 3, 11), date(2027, 3, 11), BERLIN)
    assert [(one["title"], one["time"], one.get("until")) for one in found] == [
        ("Trip", "all day", "2027-03-12"), ("Birthday", "all day", None),
    ]  # fmt: skip
    assert shown(ics(trip), date(2027, 3, 13), date(2027, 3, 13)) == []


def test_links_of_calendars() -> None:
    assert agenda.tidy(" webcal://example.org/a.ics ") == "https://example.org/a.ics"
    for wrong in ("http://example.org/a.ics", "example", "file:///x.ics", "https://exa mple.org"):
        with pytest.raises(agenda.BadLink):
            agenda.tidy(wrong)


# --- reminders


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2027, 3, 5, 9, 0, 0)  # a Friday

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def told() -> list[tuple[str, str]]:
    return []


@pytest.fixture
def book(tmp_path: Path, clock: Clock, told: list[tuple[str, str]]) -> Any:
    store = Store(tmp_path)
    yield Reminders(
        store,
        Hub(),
        lambda name, **values: " ".join([name, *values.values()]),
        lambda *said: told.append(said[:2]),
        clock,
    )
    store.close()


def test_a_reminder_comes_once(book: Reminders, clock: Clock, told: list[tuple[str, str]]) -> None:
    said = book.add("Call Kim", "", "", 20, "", None)
    assert "09:20" in said and "2027" not in json.dumps(told)
    clock.now += timedelta(minutes=19)
    book.look()
    assert not told
    clock.now += timedelta(minutes=1)
    book.look()
    book.look()
    assert told == [("reminder.now", "Call Kim")]
    (one,) = book.all()
    assert one["told"] and "Call Kim" not in book.listed()
    book.seen(one["id"], later=True)
    clock.now += timedelta(minutes=10)
    book.look()
    assert len(told) == 2
    book.seen(book.all()[0]["id"], later=False)
    assert book.all() == []


def test_later_is_only_about_this_once(book: Reminders, clock: Clock, told: list[tuple[str, str]]) -> None:
    book.add("Take the vitamins", "", "18:00", None, "day", None)
    for day in range(3):
        clock.now = datetime(2027, 3, 5 + day, 18, 0)
        book.look()
        (now,) = [one for one in book.all() if one["told"]]
        book.seen(now["id"], later=True)
        assert [one["again"] for one in book.all()] == ["", "day"], "in ten minutes once, and tomorrow as always"
        clock.now += timedelta(minutes=10)
        book.look()
        (now,) = [one for one in book.all() if one["told"]]
        book.seen(now["id"], later=False)
        (left,) = book.all()
        assert left["at"] == f"2027-03-{6 + day:02}T18:00"
    assert len(told) == 6


def test_what_was_missed_is_said_afterwards(book: Reminders, clock: Clock, told: list[tuple[str, str]]) -> None:
    book.add("Water the plants", "", "18:00", None, "day", None)
    clock.now += timedelta(days=3)
    book.look()
    assert told == [("reminder.late 18:00", "Water the plants")], "three evenings, but one word about them"
    seen, ahead = book.all()
    assert seen["told"] and ahead["at"] == "2027-03-08T18:00"


@pytest.mark.parametrize(
    ("day", "at", "again", "then"),
    [
        ("", "18:00", "", "2027-03-05T18:00"), ("", "08:00", "", "2027-03-06T08:00"),
        ("2027-03-09", "08:00", "", "2027-03-09T08:00"), ("", "08:00", "weekday", "2027-03-08T08:00"),
        ("2027-03-05", "08:00", "day", "2027-03-06T08:00"),
    ],
)  # fmt: skip
def test_when_it_comes(book: Reminders, day: str, at: str, again: str, then: str) -> None:
    book.add("x", day, at, None, again, None)
    assert book.all()[0]["at"] == then


@pytest.mark.parametrize(
    ("day", "at"), [("2027-03-04", "08:00"), ("2027-03-05", "08:00"), ("", ""), ("", "25:00"), ("x", "08:00")]
)
def test_times_that_make_no_sense(book: Reminders, day: str, at: str) -> None:
    with pytest.raises(NotThere):
        book.add("x", day, at, None, "", None)


# --- programs of the person


@pytest.mark.skipif(sys.platform == "win32", reason="Windows lists them itself")
def test_the_program_that_is_meant(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    where = tmp_path / "applications"
    where.mkdir()
    for file, name, more in (
        ("web.desktop", "Fire Browser", "GenericName=Web Browser\nExec=/usr/bin/fire --new %u"),
        ("calc.desktop", "Calculator", "Name[ar]=الآلة الحاسبة\nExec=calc"),
        ("hidden.desktop", "Secret helper", "NoDisplay=true\nExec=x"),
        ("broken.desktop", "", "Exec"),
    ):
        (where / file).write_text(f"[Desktop Entry]\nType=Application\nName={name}\n{more}\n", "utf-8")
    monkeypatch.setattr(apps, "_folders", lambda: [where])
    monkeypatch.setattr(apps, "_known", (0.0, ()))
    assert apps.find("fire").name == "Fire Browser" and apps.find("calculater").name == "Calculator"
    assert apps.find("الالة الحاسبة").name == "Calculator"
    assert apps._command(where / "web.desktop") == ["/usr/bin/fire", "--new"]
    for nobody in ("Secret helper", "zzz", ""):
        with pytest.raises(NotThere):
            apps.find(nobody)
