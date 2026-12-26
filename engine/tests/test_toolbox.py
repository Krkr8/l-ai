"""Sorting, describing and checking tools, working out dates, and knowing where words come from."""

from datetime import date, datetime
from typing import Any

import pytest

from connector_server import MANY, TASKS
from l_ai import dates, toolbox
from l_ai.claims import claims_a_change, claims_it_saved, claims_it_wrote, is_raw, promises_more
from l_ai.models.base import strict_json
from l_ai.origins import asks_for_search, forbids_search
from l_ai.questions import only_asks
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


def test_which_tools_remove_something() -> None:
    gone = ["delete_task", "deleteTask", "remove-member", "bulk_delete", "clearList", "purge"]
    stays = ["create_task", "restore_deleted_task", "update_task", "list_removed", "complete_task", "tidy"]
    assert [toolbox.removes(one) for one in gone] == [True] * len(gone)
    assert [toolbox.removes(one) for one in stays] == [False] * len(stays)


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
        ("نهاية الأسبوع", "2026-03-20", "2026-03-21"),
        ("نهاية الأسبوع القادم", "2026-03-27", "2026-03-28"),
        ("from the 28th to the 3rd", "2026-03-28", "2026-04-03"),
        ("between the 20th and the 22nd", "2026-03-20", "2026-03-22"),
        ("بعد ثلاثة أيام", "2026-03-21", ""),
    ],
)
def test_words_for_days(text: str, first: str, last: str) -> None:
    (found,) = dates.find(text, WEDNESDAY)
    assert (str(found.first), str(found.last)) == (first, last or first)


@pytest.mark.parametrize(
    "text",
    ["I may go", "the second one", "version 3.4", "march along", "a sunny day", "read the 2nd and the 3rd chapter"],
)
def test_words_that_are_no_days(text: str) -> None:
    assert dates.find(text, WEDNESDAY) == []


def test_a_number_of_a_day_in_arabic() -> None:
    for text in ("ما المهام يوم 25؟", "ما المهام يوم ٢٥؟"):
        assert [one.first for one in dates.find(text, WEDNESDAY)] == [date(2026, 3, 25)], text
    assert [one.first for one in dates.find("يوم 25 ابريل", WEDNESDAY)] == [date(2026, 4, 25)]
    assert dates.find("يوم 40", WEDNESDAY) == []


def test_the_model_reads_the_day_with_its_name() -> None:
    note = dates.note("Move it to next Thursday", datetime(2026, 3, 18, 9))
    assert note == '[Worked out by the app: "next Thursday" is 2026-03-19 (Thursday)]'
    assert dates.note("Move it", datetime(2026, 3, 18, 9)) == ""


def test_from_one_day_to_another() -> None:
    now = datetime(2026, 12, 23, 9)  # a Wednesday: the Friday after next Monday isn't the one in two days
    for text in ("What is due from Monday to Friday?", "What is due Monday until Friday?", "Monday - Friday?",
                 "Was ist von Montag bis Freitag?", "ماذا لدي من الاثنين إلى الجمعة؟"):  # fmt: skip
        assert [one.first for one in dates.find(text, now.date())] == [date(2026, 12, 28), date(2027, 1, 1)], text
    both = dates.find("Is it Monday or Friday?", now.date())
    assert [one.first for one in both] == [date(2026, 12, 28), date(2026, 12, 25)]
    # In a plan that goes on for weeks it means no dates at all, or a small model writes wrong ones beside every day.
    for text in ("Write a plan for four weeks, Monday to Sunday.", "Every day from Monday to Friday I run.",
                 "Schreib einen Trainingsplan von Montag bis Sonntag", "اكتب لي خطة تمارين من الاثنين إلى الأحد"):  # fmt: skip
        assert dates.note(text, now) == "", text
    assert "2026-12-25" in dates.note("Add to my weekly plan: Mia comes on Friday", now)


def test_results_come_with_their_weekdays() -> None:
    text = '[{"due": "2026-03-19"}, {"due": "2026-03-20T10:00"}, {"due": "2026-02-31"}, {"due": "2026-03-19"}]'
    assert dates.weekdays(text, date(2026, 3, 19)) == (
        "[Worked out by the app: 2026-03-19 is today, Thursday; 2026-03-20 is tomorrow, Friday]"
    )
    assert dates.weekdays("nothing here", date(2026, 3, 19)) == ""


@pytest.mark.parametrize(
    "text",
    [
        "Search for roses",
        "look that up",
        "Google it",
        "Such mal nach Rosen",
        "ابحث عن ورد",
        "Find the current price",
        "Look again: what is it now?",
        "Thanks. Now please find a better one",
        "Can you search the web for roses?",
        "What are they? Please look it up online.",
        "Do a quick search for roses",
        "Use the web: what do roses cost?",
        "Tell me what roses cost, look on the internet",
        "OK, search",
        "Kannst du im Netz nach Rosen suchen?",
        "Schau bitte nach, was Rosen kosten",
        "هل يمكنك أن تبحث عن الورد؟",
        "من فضلك ابحث في الإنترنت عن الورد",
        "Can you look that up for me?",
        "Could you search the web for the price now?",
    ],
)
def test_asking_for_a_search(text: str) -> None:
    assert asks_for_search(text)


@pytest.mark.parametrize(
    "text",
    [
        "I like roses",
        "What is a rose?",
        "Was ist eine Rose?",
        "ما هي الوردة؟",
        "I find that hard",
        "It looks good",
        "Did you search the web for that?",
        "Have you looked that up?",
        "Why did you search for it?",
        "Please don't search the web. Who won the race?",
        "Never look anything up without asking me.",
        "Who won the race? Do not use the internet.",
        "Answer without searching the web: who won?",
        "Search nothing, just tell me.",
        "What does the web say about roses?",
        "Is my web page online?",
        "Search engines are useful. Why?",
        "I read on the internet that roses are red",
        "Translate “Search the web for roses” into French.",
        'What does "look it up" mean?',
        "Look at this text. It came up yesterday, not online.",
        "Hast du im Netz danach gesucht?",
        "Bitte nicht im Internet suchen. Wer hat gewonnen?",
        "لا تبحث في الإنترنت. من فاز؟",
        "هل بحثت في الإنترنت؟",
        "And can you search the web now?",
        "Can you search the web for me?",
        "Can you still search?",
        "OK, can you look things up online now?",
        "Kannst du jetzt im Internet suchen?",
        "هل يمكنك أن تبحث في الإنترنت الآن؟",
        "أجب دون بحث في الإنترنت",
    ],
)
def test_not_asking_for_a_search(text: str) -> None:
    assert not asks_for_search(text)


@pytest.mark.parametrize(
    ("text", "forbids"),
    [
        ("Please don't search the web. Who won the race?", True),
        ("Who won? Do not look it up.", True),
        ("No internet, please. Who won?", True),
        ("Tell me without searching: who won?", True),
        ("Bitte nicht im Internet suchen. Wer hat gewonnen?", True),
        ("لا تبحث في الإنترنت. من فاز؟", True),
        ("Never look anything up without asking me.", False),
        ("I couldn't look it up. Who won?", False),
        ("Don't forget the milk.", False),
        ("Search for the race.", False),
        ("I like the web.", False),
        ("Why does nobody search for this?", False),
    ],
)
def test_wanting_no_search(text: str, forbids: bool) -> None:
    assert bool(forbids_search(text)) is forbids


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


@pytest.mark.parametrize(
    ("text", "claims"),
    [
        ("I've noted your peanut allergy in your main file. You can add it with the button.", True),
        ("Got it, I'll remember that.", True),
        ("Noted! That's saved now.", True),
        ("Ich habe das notiert.", True),
        ("لقد حفظت ذلك.", True),
        ("You can add this to your main file with the button.", False),
        ("I haven't saved it yet, the button adds it.", False),
        ("If you press the button, it is added.", False),
        ("Das kannst du mit dem Knopf hinzufügen.", False),
    ],
)
def test_who_says_that_something_was_saved(text: str, claims: bool) -> None:
    assert claims_it_saved(text) == claims


@pytest.mark.parametrize(
    ("text", "promises"),
    [
        ("Your list can't be reached right now. I'll try again later.", True),
        ("I will let you know when it works.", True),
        ("Ich versuche es später noch einmal.", True),
        ("سأحاول مرة أخرى لاحقا.", True),
        ("Try again later.", False),
        ("I won't try again by myself.", False),
        ("Let me know when it works, and I'll look again.", False),
    ],
)
def test_who_promises_to_do_something_later(text: str, promises: bool) -> None:
    assert promises_more(text) == promises


def test_an_empty_result() -> None:
    for text in ("", "[]", '{"tasks": []}', '{"tasks": [], "more": false}'):
        assert toolbox.found_nothing(text), text
    for text in ("Nothing", "{}", '{"tasks": [{"id": 1}]}', "0"):
        assert not toolbox.found_nothing(text), text


def test_an_endless_answer_is_not_empty() -> None:
    endless = "[" * 100_000 + "]" * 100_000
    assert not toolbox.found_nothing(endless)
    with pytest.raises(ValueError):
        strict_json(endless)


@pytest.mark.parametrize(
    ("text", "only"),
    [
        ("What do I still have to do today?", True),
        ("Thanks. What is next?", False),
        ("Do I have anything tomorrow, or am I free?", True),
        ("I'm vegetarian, what can I cook tonight?", False),
        ("Can you remember that I live in Basel?", False),
        ("I grow roses", False),
        ("ماذا لدي اليوم؟", True),
        ("أنا نباتي، ماذا أطبخ اليوم؟", False),
        ("Ich bin Vegetarier, was kann ich kochen?", False),
    ],
)
def test_who_only_asks(text: str, only: bool) -> None:
    assert only_asks(text) is only


@pytest.mark.parametrize(
    ("text", "raw"),
    [
        ('{"tasks": []}', True),
        ('[{"id": 1}] is what I found', True),
        ("[1] is the first one.", False),
        ("{name} is a placeholder.", False),
        ('```json\n{"a": 1}\n```', False),
    ],
)
def test_what_is_raw(text: str, raw: bool) -> None:
    assert is_raw(text) is raw


@pytest.mark.parametrize(
    ("text", "wrote"),
    [
        ("No, I did not move it. I have added this note to the main file to remember it.", True),
        ("I will add a note to the main file for our future chats.", True),
        ("I've just noted it in your main file.", True),
        ("Ich habe es in deiner Hauptdatei notiert.", True),
        ("لقد أضفت ذلك إلى الملف الرئيسي.", True),
        ("Your main file says that you live in Basel.", False),
        ("I can add it to your main file if you want.", False),
        ("I haven't added anything to the main file.", False),
        ("It is in your main file already.", False),
        ("I added two examples to the list.", False),
    ],
)
def test_who_says_it_wrote_into_the_main_file(text: str, wrote: bool) -> None:
    assert claims_it_wrote(text) is wrote
