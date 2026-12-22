"""What a model may say in a scheduled message: only what can be known. The rest, the app says itself."""

from collections.abc import Callable
from datetime import datetime, timedelta

import pytest

from conftest import Check, World
from l_ai import facts, ready, telling, wording
from test_scheduled import add, at, morning, part, today

Live = Callable[[Check], None]
NOW = datetime(2026, 12, 22, 18, 0)
TITLES = ["Pay the bill", "Dentist", "Water the plants", "Pick up 12 chairs", "Return 3 books", "Call the plumber"]
DAYS = (-3, 0, 0, 1, 1, 2)


def mixed(wish: str, ahead: int = 0, main: str = "", texts: list[tuple[str, str]] | None = None) -> wording.Material:
    entries = [
        facts.Entry(title, "Tasks", NOW.date() + timedelta(day), owed=True)
        for title, day in zip(TITLES, DAYS, strict=True)
    ]
    groups = facts.groups(entries, NOW.date(), ahead)
    return wording.Material(wish, NOW, groups, texts or [], True, ahead, main=main)


@pytest.mark.parametrize(
    ("text", "stays"),
    [
        ("Good morning, Alex. The weather is cold and grey today. Start with [2].", "Good morning. Start with [2]."),
        ("Good morning, Robin! Start with [2].", "Good morning, Robin! Start with [2]."),
        ("Good morning, [Name]! Start with [2].", "Good morning! Start with [2]."),
        ("Good morning Alex, you should start with [2].", "Good morning, you should start with [2]."),
        ("Start with [2]. Have a wonderful day! You can do this.", "Start with [2]."),
        ("صباح الخير يا أحمد! ابدأ بـ [2]. الطقس بارد اليوم.", "صباح الخير! ابدأ بـ [2]."),
        # Without these, something that belongs there would be missing.
        ("Two things are due today. Tomorrow is quiet.", None),
        ("You have [2] today. You are free tomorrow.", None),
        ("The only free day is Saturday, when you [1].", None),
        ("It is crisp and clear outside, so begin with [2].", None),
        ("Start by going to the dentist. Then [3] later.", None),
        ("Then [3] later.", None),
        ("Good morning.", None),
        ("[2] is on today. Nothing is overdue.", None),
        ("غدًا يوم هادئ. ابدأ بـ [2].", None),
    ],
)
def test_only_what_can_be_known_stays(text: str, stays: str | None) -> None:
    about = mixed("Greet me by name, say what the weather is like, and what I should do first.", main="I am Robin.")
    said, lost = telling.known(text, about)
    assert lost if stays is None else (said, lost) == (stays, False)


def test_true_words_about_nothing_stay() -> None:
    only = facts.groups([facts.Entry("Dentist", "Tasks", NOW.date())], NOW.date(), 1)
    about = wording.Material("What is late?", NOW, only, [], True, 1)
    said = "Nothing is overdue. Nothing comes tomorrow. [1] is on today."
    assert telling.known(said, about) == (said, False)
    assert telling.known("Nothing is on today.", about)[1]


def test_what_a_connector_says_about_the_weather_stays() -> None:
    about = mixed("What is the weather like?", texts=[("Weather", "Rain until 11:00, 14 degrees")])
    assert telling.known("Rain until 11:00, with 14 degrees.", about)[0]
    assert telling.known("It is sunny.", about) == ("", True)
    assert not telling.cant_know(about) and telling.cant_know(mixed("Is it warm outside? How is the weather?"))


def test_a_wish_covers_the_days_it_speaks_of() -> None:
    for wish, days in {
        "Is tomorrow quiet?": 1, "What is on today? And am I free tomorrow?": 1, "Which day is free?": 7,
        "What comes this week?": 7, "What should be done before the weekend?": 7, "What did I do last week?": 0,
        "What is on today?": 0, "ماذا لدي غدًا؟": 1, "ماذا ينتظرني هذا الأسبوع؟": 7, "ماذا أنجزت الأسبوع الماضي؟": 0,
    }.items():  # fmt: skip
        assert ready.days_for(wish, 0) == days, wish
        assert ready.days_for(wish, 7) == 7


def test_the_app_says_it_plainly() -> None:
    assert (
        ready.plainly(mixed("Is tomorrow quiet?", 1))
        == (
            "Still open today: **Dentist** and **Water the plants**. Overdue: **Pay the bill**. "
            "Tomorrow: **Pick up 12 chairs** and **Return 3 books**. "
        ).strip()
    )
    assert ready.plainly(mixed("بماذا أبدأ؟")).startswith("اليوم: **Dentist**")


def test_titles_with_brackets_are_no_formula() -> None:
    said = wording.filled("Today: [1], [2].", ["[Work] Send the report", "[a](b) costs $5"])
    assert said == "Today: **[Work] Send the report**, **[a\\](b) costs \\$5**."


def test_a_title_is_bold_right_after_a_letter() -> None:
    # Bold can't begin between a letter and a bracket. In Arabic "and" is a letter that touches the next word.
    said = wording.filled("متأخر: [1] و[2] و[3].", ["[Work] Send the report", "[Urgent] Call Ann", "Dentist"])
    assert said == "متأخر: **[Work] Send the report** و**\u2060[Urgent] Call Ann** و**Dentist**."


def test_the_first_thing_after_empty_days() -> None:
    entries = [facts.Entry(name, "x", NOW.date() + timedelta(day)) for name, day in (("A", 2), ("B", 4))]
    wish = next(wish for wish, about in ready.WISHES.items() if about == ("en", "weekly"))
    about = wording.Material(wish, NOW, facts.groups(entries, NOW.date(), 7), [], True, 7)
    assert ready.words(about) == (
        "Nothing is due today. Nothing comes tomorrow. The first thing comes on Thursday: **A**. "
        "The rest comes in the days after that. No day has more than one thing."
    )


def test_an_own_wish_is_answered_with_what_is_known(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Good morning, Alex. The weather is cold and grey. Tomorrow is quiet."
        await add(here, morning(found, wish="Greet me, say what the weather is like. Is tomorrow quiet?"))
        page = await today(here)
        assert part(page, "text")["text"] == (
            "Still open today: **Water the tomatoes**. Tomorrow: **Return the library books**."
        )
        assert part(page, "facts")["data"]["why"] == "live" and part(page, "facts")["data"]["ahead"] == 1

    live(check)


def test_a_joke_comes_beside_the_facts(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Why did the tomato blush? It saw the salad dressing."
        await add(here, morning(found, wish="A joke, and what is on today."))
        page = await today(here)
        assert part(page, "text")["text"] == (
            f"{here.models.orders}\n\nToday: **Water the tomatoes**. Nothing is overdue."
        )
        assert "Water the tomatoes" not in str(here.models.log[-1]["body"])  # it can't say anything wrong about it

    live(check)


def test_ready_messages_follow_the_language(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        wish = next(wish for wish, about in ready.WISHES.items() if about == ("en", "morning"))
        (await here.http.patch("/api/settings", json={"language": "ar"})).raise_for_status()
        await add(here, morning(found, wish=wish))
        await add(here, morning(found, name="Garden", time="07:40"))
        rows = (await here.http.get("/api/state")).json()["scheduled"]
        assert [row["name"] for row in rows] == ["الصباح", "Garden"]
        assert rows[1]["wish"] == morning()["wish"]
        page = await today(here)
        assert part(page, "text", 0)["text"].startswith("صباح الخير. اليوم: **Water the tomatoes**.")
        assert part(page, "scheduled", 0)["data"]["name"] == "الصباح"

    live(check)


def test_tools_that_nobody_has_looked_at(live: Live) -> None:
    async def check(here: World) -> None:
        wanted = {"address": f"{here.connector_home}/tasks/mcp", "name": "Tasks"}
        found = (await here.http.post("/api/connectors", json=wanted)).raise_for_status().json()["connector"]
        # What was wrong with it once is no reason any more.
        here.engine.store.run("UPDATE connectors SET problem = 'unreachable' WHERE id = ?", found["id"])
        at(here, "08:00")
        await add(here, morning(found))
        page = await today(here)
        assert part(page, "facts")["data"]["trouble"] == [
            {"from": "Tasks", "problem": "unseen", "connector": found["id"]}
        ]

    live(check)
