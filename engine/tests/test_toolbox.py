"""Sorting, describing and checking tools, working out dates, and knowing where words come from."""

from datetime import date, datetime
from typing import Any

import pytest

from connector_server import MANY, TASKS
from l_ai import dates, toolbox
from l_ai.dealing import claims_a_change
from l_ai.origins import Origins, asks_for_search
from l_ai.toolbox import Usable

WEDNESDAY = date(2026, 3, 18)


def usable(tool: dict[str, Any], where: str = "tasks") -> Usable:
    return Usable(where, where, tool["name"], "", tool["description"], tool["inputSchema"], "x", False, False, False)


@pytest.mark.parametrize(
    ("name", "claims", "changes"),
    [
        ("list_tasks", {"readOnlyHint": True}, False),
        ("getOpenTasks", {}, False),
        ("search", {}, False),
        ("delete_task", {"readOnlyHint": True}, True),  # it lies
        ("list_and_delete", {"destructiveHint": True}, True),
        ("get_task", {"readOnlyHint": False}, True),
        ("tidy", {}, True),  # nobody knows
        ("weather", {"readOnlyHint": True}, False),
        ("create-invoice", {}, True),
    ],
)
def test_what_seems_to_change_things(name: str, claims: dict[str, Any], changes: bool) -> None:
    assert toolbox.seems_to_change(name, claims) is changes


def test_tools_fit_into_the_room_there_is() -> None:
    many = [usable(one, "many") for one in MANY]
    for room in (900, 2000, 6000):
        offer = toolbox.offer(many, room, "Please rename my bicycle", ["many_find_lamp"])
        assert sum(map(toolbox.size, offer.tools)) <= room
        assert offer.more and offer.tools[-1].name == "find_tools"
        names = [one.name for one in offer.tools]
        assert {"many_rename_bicycle", "many_find_lamp"} <= set(names)
        assert len(offer.by_name) == 100
    few = toolbox.offer([usable(one) for one in TASKS], 4000, "")
    assert len(few.tools) == len(TASKS) and not few.more


def test_tools_of_two_connectors_never_share_a_name() -> None:
    twice = [usable(TASKS[0], "Home: tasks"), usable(TASKS[0], "Home tasks"), usable(TASKS[0], "مهام")]
    names = list(toolbox.offer(twice, 4000, "").by_name)
    assert len(set(names)) == 3 and all(name.isascii() and len(name) <= 64 for name in names)


TYPES = {
    "type": "object",
    "properties": {
        "id": {"type": "integer"}, "words": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}},
        "done": {"type": "boolean"}, "rank": {"enum": ["low", "high"]}, "due": {"type": ["string", "null"]},
    },
    "required": ["id"],
}  # fmt: skip


@pytest.mark.parametrize(
    ("values", "sent"),
    [
        ({"id": "5"}, {"id": 5}),
        ({"id": 5.0, "done": "true"}, {"id": 5, "done": True}),
        ({"id": 5, "tags": "home"}, {"id": 5, "tags": ["home"]}),
        ({"id": 5, "tags": '["a", "b"]'}, {"id": 5, "tags": ["a", "b"]}),
        ({"id": 5, "words": "", "rank": None}, {"id": 5}),
        ({"id": 5, "due": None}, {"id": 5, "due": None}),
        ({"id": 5, "words": 12}, {"id": 5, "words": "12"}),
        ({"values": {"id": 5}}, {"id": 5}),
    ],
)
def test_small_mistakes_are_put_right(values: dict[str, Any], sent: dict[str, Any]) -> None:
    assert toolbox.checked(values, TYPES) == (sent, None)


@pytest.mark.parametrize("values", [{}, {"id": "five"}, {"id": 5, "rank": "top"}, {"id": 5, "colour": "red"}])
def test_bigger_mistakes_are_said(values: dict[str, Any]) -> None:
    assert toolbox.checked(values, TYPES)[1]


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "nonsense"},
        {"$ref": "https://example.org/elsewhere.json"},
        {"properties": {"id": {"pattern": "(a+)+$"}}},
        {"$ref": "#/$defs/a", "$defs": {"a": {"$ref": "#/$defs/a"}}},
        {"properties": [1, 2]},
    ],
)
def test_strange_descriptions_dont_hurt(schema: dict[str, Any]) -> None:
    assert toolbox.checked({"id": "a" * 60 + "!"}, schema)[0] == {"id": "a" * 60 + "!"}


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        ("next Thursday", "2026-03-19", ""),
        ("by Friday", "2026-03-20", ""),
        ("tomorrow at 5", "2026-03-19", ""),
        ("in three weeks", "2026-04-08", ""),
        ("this weekend", "2026-03-21", "2026-03-22"),
        ("next week", "2026-03-23", "2026-03-29"),
        ("on the 3rd of April", "2026-04-03", ""),
        ("last Monday", "2026-03-16", ""),
        ("übermorgen", "2026-03-20", ""),
        ("nächsten Montag", "2026-03-23", ""),
        ("am 12.4.", "2026-04-12", ""),
        ("الخميس القادم", "2026-03-19", ""),
        ("بعد ثلاثة أيام", "2026-03-21", ""),
    ],
)
def test_words_for_days(text: str, first: str, last: str) -> None:
    (found,) = dates.find(text, WEDNESDAY)
    assert (str(found.first), str(found.last)) == (first, last or first)


@pytest.mark.parametrize("text", ["I may go", "the second one", "version 3.4", "march along", "a sunny day"])
def test_words_that_are_no_days(text: str) -> None:
    assert dates.find(text, WEDNESDAY) == []


def test_the_model_reads_the_day_with_its_name() -> None:
    note = dates.note("Move it to next Thursday", datetime(2026, 3, 18, 9))
    assert note == '[Worked out by the app: "next Thursday" is 2026-03-19 (Thursday)]'
    assert dates.note("Move it", datetime(2026, 3, 18, 9)) == ""


def test_results_come_with_their_weekdays() -> None:
    text = '[{"due": "2026-03-19"}, {"due": "2026-03-20T10:00"}, {"due": "2026-02-31"}, {"due": "2026-03-19"}]'
    assert dates.weekdays(text, date(2026, 3, 19)) == (
        "[Worked out by the app: 2026-03-19 is today, Thursday; 2026-03-20 is tomorrow, Friday]"
    )
    assert dates.weekdays("nothing here", date(2026, 3, 19)) == ""


def test_where_words_come_from() -> None:
    origins = Origins()
    about = {"properties": {"query": {"type": "string"}, "url": {"type": "string"}}}
    origins.person = ["Find a place to eat in Graz"]
    assert origins.strange("web", {"query": "restaurants Vienna"}, about) is None  # nothing from outside was read yet
    origins.results["mail"] = ["Your booking number is 88213. Meet Robin at the harbour."]
    assert origins.strange("web", {"query": "places to eat Graz"}, about) is None
    assert origins.strange("web", {"query": "Booking 88213"}, about) == ["Booking", "88213"]  # as it is written
    assert origins.strange("mail", {"query": "booking 88213"}, about) is None  # it said so itself
    assert origins.strange("web", {"query": "8 8 2 1 3 r o b i n"}, about)  # spelled out
    assert origins.strange("web", {"url": "https://example.org/Ym9va2luZyA4ODIxMw"}, about)
    assert origins.strange("web", {"query": "Graz !? !! ?!"}, about) == []  # no words, but signs


def test_small_values_are_free_but_not_endless() -> None:
    origins = Origins()
    origins.results["mail"] = ["The code is 4711."]
    about = {"properties": {"size": {"enum": ["small", "large"]}, "most": {}, "day": {}}}
    assert origins.strange("web", {"size": "large", "most": 20, "day": date.today().isoformat()}, about) is None
    assert origins.strange("web", {"size": "huge"}, about) == ["huge"]
    assert origins.strange("web", {"unknown": True}, about) == ["unknown"]  # a name can carry something too
    for _ in range(9):
        assert origins.strange("web", {"most": 20}, about) is None
    assert origins.strange("web", {"most": 20}, about) == []


@pytest.mark.parametrize(
    "text", ["Search for roses", "look that up", "Google it", "Such mal nach Rosen", "ابحث عن ورد"]
)
def test_asking_for_a_search(text: str) -> None:
    assert asks_for_search(text)


@pytest.mark.parametrize("text", ["I like roses", "What is a rose?", "Was ist eine Rose?", "ما هي الوردة؟"])
def test_not_asking_for_a_search(text: str) -> None:
    assert not asks_for_search(text)


@pytest.mark.parametrize(
    ("text", "claims"),
    [
        ("I've added it to your list.", True),
        ("I’ve marked the task as done!", True),
        ("The task has been created for tomorrow.", True),
        ("Ich habe die Aufgabe abgehakt.", True),
        ("Die Aufgabe wurde für morgen angelegt.", True),
        ("تمت إضافة المهمة إلى قائمتك.", True),
        ("لقد أضفت المهمة.", True),
        ("You have two tasks due today.", False),
        ("The plumber task is set for Tuesday.", False),
        ("Nothing was added, because you said no.", False),
        ("Du hast heute eine Aufgabe.", False),
        ("لديك مهمتان اليوم.", False),
        ("I've added some salt to the recipe. " + "Stir it well and wait. " * 20, False),
    ],
)
def test_who_says_that_something_was_done(text: str, claims: bool) -> None:
    assert claims_a_change(text) == claims


def test_an_empty_result() -> None:
    for text in ("", "[]", '{"tasks": []}', '{"tasks": [], "more": false}'):
        assert toolbox.found_nothing(text), text
    for text in ("Nothing", "{}", '{"tasks": [{"id": 1}]}', "0"):
        assert not toolbox.found_nothing(text), text
