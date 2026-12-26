"""What a model may say in a scheduled message: only what can be known. The rest, the app says itself."""

from collections.abc import Callable
from datetime import date, datetime, timedelta

import pytest

from conftest import Check, World
from l_ai import dates, facts, ready, telling, wording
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
        "What comes this week?": 7, "What did I do last week?": 0,
        "What is on today?": 0, "ماذا لدي غدًا؟": 1, "ماذا ينتظرني هذا الأسبوع؟": 7, "ماذا أنجزت الأسبوع الماضي؟": 0,
        "Was steht morgen an?": 1, "Guten Morgen, was steht heute an?": 0, "Was kommt diese Woche?": 7,
    }.items():  # fmt: skip
        assert ready.days_for(wish, 0, NOW.date()) == days, wish
        assert ready.days_for(wish, 7, NOW.date()) == 7


def test_a_wish_about_a_long_time_is_counted_by_the_app() -> None:
    for wish, days in {
        "How many tasks do I still have to do this month?": 9, "What comes next month?": 40,
        "Is there anything in January?": 40, "How many tasks are open in total?": ready.FAR,
        "Tell me only the tasks with high priority, and how many tasks are open in total.": ready.FAR,
        "How many tasks do I have?": ready.FAR, "What is due in the next two weeks?": ready.FAR,
        "كم مهمة مفتوحة لدي في المجموع؟": ready.FAR, "ماذا لدي هذا الشهر؟": 9,
    }.items():  # fmt: skip
        assert ready.days_for(wish, 0, NOW.date()) == days, wish
        assert ready.is_far(wish, NOW.date()), wish
    for wish in ("How many tasks do I have today?", "How many are overdue?", "How many things come this week?",
                 "Tell me all that is due today.", "What did I do last month?", "كم مهمة لدي اليوم؟"):  # fmt: skip
        assert not ready.is_far(wish, NOW.date()), wish


def test_it_says_how_far_it_counted() -> None:
    assert ready.plainly(mixed("How many tasks do I still have to do this month?", 9)) == (
        "In all up to December 31: 6, 1 of them overdue. Today: **Dentist** and **Water the plants**. "
        "Overdue: **Pay the bill**. Tomorrow: **Pick up 12 chairs** and **Return 3 books**. One more comes after that."
    )
    assert ready.plainly(mixed("كم مهمة لدي هذا الشهر؟", 9)).startswith("المجموع حتى 31 ديسمبر: 6، منها متأخر: 1. ")
    assert ready.plainly(mixed("Wie viele Aufgaben habe ich diesen Monat?", 9)) == (
        "Insgesamt bis 31. Dezember: 6, davon überfällig: 1. Heute: **Dentist** und **Water the plants**. "
        "Überfällig: **Pay the bill**. Morgen: **Pick up 12 chairs** und **Return 3 books**. "
        "Danach kommt noch eine Sache."
    )
    empty = wording.Material("How many tasks are left this month?", NOW, [], [], True, 9)
    assert ready.plainly(empty) == "Nothing is due up to December 31."


@pytest.mark.parametrize(
    "text",
    [
        "You have two tasks this month.",
        "You have one task left for this month.",
        "There are three tasks open in total.",
        "You have two high-priority tasks today.",
        "You have two tasks with high priority today.",
        "In total three tasks are open: [1], [2] and [3].",
        "You have five tasks this week.",
        "You finished nothing today.",
        "You have done no tasks today.",
    ],
)
def test_nobody_counts_what_was_not_looked_at(text: str) -> None:
    assert telling.known(text, mixed("How many tasks do I have?"))[1], text
    empty = wording.Material("What did I finish today?", NOW, mixed("", 0).groups[:1], [], True)
    assert telling.known(text, empty)[1], text


def test_what_an_answer_may_leave_out() -> None:
    for wish, said, missing in (
        ("How many tasks do I have today?", "You have two tasks today.", False),
        ("How many tasks do I have today, and where do I start?", "You have two tasks today.", True),
        ("What is on today and tomorrow?", "Today: **Dentist**.", False),
        ("Which day is free?", "The fullest day is today.", True),
        ("How many tasks do I have today, and when does the library close?", "Start with **Dentist**.", True),
    ):
        assert telling.may_miss(wish, said, NOW.date()) == missing, wish


def test_a_plain_count_is_a_whole_answer() -> None:
    for wish in ("How many tasks do I still have to do this month?", "كم مهمة مفتوحة لدي في المجموع؟"):
        assert telling.is_answered(wish, NOW.date()), wish
    assert telling.is_answered("How many tasks are open in total, and which are for today?", NOW.date())
    for wish in ("Which of my tasks matters most this week?", "What should I begin with today?",
                 "How many important tasks do I have?",
                 "How many tasks did I finish this month?"):  # fmt: skip
        assert not telling.is_answered(wish, NOW.date()), wish


def test_all_that_was_asked_for_needs_no_grey_line() -> None:
    for wish in ("Is tomorrow quiet?", "What must be done by January 5?", "What is on this week, and how many?",
                 "How many tasks are due by Friday?", "What comes this month?",
                 "Is Friday free?", "What is on Friday, and what on Monday?", "ما المهام يوم 25؟"):  # fmt: skip
        assert telling.is_answered(wish, NOW.date()), wish
    for wish in ("When am I free tomorrow?", "Which day is quiet?", "What is done by Friday, and what is important?"):
        assert not telling.is_answered(wish, NOW.date()), wish


def test_how_many_are_done_isnt_answered_with_how_many_are_left() -> None:
    assert "In all" not in ready.plainly(mixed("How many tasks are done today?"))
    assert "In all" in ready.plainly(mixed("How many tasks are due today?"))


def test_an_empty_day_was_not_emptied_by_anybody() -> None:
    empty = wording.Material("What is due tomorrow?", NOW, [], [], True, 1)
    assert ready.plainly(empty) == "Nothing comes tomorrow."


def test_next_month_is_neither_today_nor_tomorrow() -> None:
    assert ready.plainly(mixed("What do I have next month?", 40)) == (
        "Nothing is due from January 1 to January 31. Overdue: **Pay the bill**."
    )
    entries = [facts.Entry(name, "x", date(2027, 1, day)) for name, day in (("A", 4), ("B", 9))]
    about = wording.Material("How many next month?", NOW, facts.groups(entries, NOW.date(), 40), [], True, 40)
    assert ready.plainly(about) == "2 from January 1 to January 31: **A** and **B**."


def test_what_comes_after_a_day_is_looked_for_after_it() -> None:
    for wish in ("Is there anything after New Year?", "ماذا لدي بعد رأس السنة؟", "Was kommt nach Neujahr?"):
        assert ready.asked_days(wish, NOW.date())[0][0] == date(2027, 1, 2), wish
        assert ready.days_for(wish, 7, NOW.date()) >= 60, wish
    entries = [facts.Entry(name, "x", day) for name, day in (("A", date(2026, 12, 30)), ("B", date(2027, 1, 12)))]
    groups = facts.groups(entries, NOW.date(), 72)
    said = ready.plainly(wording.Material("Is there anything after New Year?", NOW, groups, [], True, 72))
    assert "**B**" in said and "**A**" not in said


def test_nothing_is_a_whole_answer() -> None:
    for wish in ("What is on today?", "What is due this week?", "ماذا لدي اليوم؟", "Is anything overdue?",
                 "What is on Friday and how many things this month?"):  # fmt: skip
        assert telling.is_told_by_nothing(wish, NOW.date()), wish
    for wish in (
        "What is on today, and how is the weather?",
        "Which important tasks are due?",
        "What did I finish today?",
    ):
        assert not telling.is_told_by_nothing(wish, NOW.date()), wish


def test_a_day_beside_a_count_is_told_too() -> None:
    said = ready.plainly(mixed("What is on Thursday, and how many tasks do I have this month?", 9))
    assert said.startswith("In all up to December 31: ") and "On Thursday, December 24: **Call the plumber**." in said


def test_what_comes_before_a_day_ends_the_day_before() -> None:
    for wish, days in {
        "How many tasks do I have before Monday?": 5, "How many until Sunday?": 5, "How many by Friday?": 3,
        "How many before the end of the year?": 9, "How many before Christmas?": 2, "How many by the 25th?": 3,
        "What must I do before Friday?": 2, "What should be done before the weekend?": 3, "Due before 12/28?": 5,
        "ماذا يجب أن أفعل قبل يوم الجمعة؟": 2, "كم مهمة لدي حتى يوم الجمعة؟": 3, "Was ist bis Freitag zu tun?": 3,
        "كم مهمة لدي قبل نهاية السنة؟": 9, "How many until the end of next week?": 12,
    }.items():  # fmt: skip
        assert dates.limit(wish, NOW.date()) == days, wish
        assert ready.days_for(wish, 7, NOW.date()) == days, wish
    for wish in ("What is on Friday?", "How many are there before Friday, and what is on this week?", "Before I go?",
                 "What comes between Monday and Friday?", "Is there anything after Friday?", "How many tomorrow?",
                 "What was due before yesterday?"):  # fmt: skip
        assert dates.limit(wish, NOW.date()) is None, wish
    said = ready.plainly(mixed("How many tasks do I have before Christmas?", 2))
    assert said.startswith("In all up to December 24: ") and "The rest" not in said


def test_a_day_with_a_slash_is_only_taken_when_it_can_be_only_one() -> None:
    for text, day in {"Is anything due on 12/28?": date(2026, 12, 28), "due by 28/12": date(2026, 12, 28),
                      "on 1/31/2027": date(2027, 1, 31)}.items():  # fmt: skip
        assert [one.first for one in dates.find(text, NOW.date())] == [day], text
    for text in ("on 5/6", "I work 24/7", "1/20 of it", "a ratio of 13/5", "on 14/15"):
        assert dates.find(text, NOW.date()) == [], text


def test_a_weekend_is_two_days_with_names() -> None:
    said = ready.plainly(mixed("What is on at the weekend? And what is overdue?", 7))
    assert "Saturday, December 26" in said and "Sunday, December 27" in said and "equally" not in said
    assert ready.asked_days("What must be done before the weekend?", NOW.date()) == []


def test_a_month_alone_is_all_of_it() -> None:
    january = (date(2027, 1, 1), date(2027, 1, 31))
    for wish in ("How many tasks do I have in January?", "What is due in January 2027?", "كم مهمة لدي في يناير؟",
                 "ماذا لدي في شهر يناير؟", "Was ist im Januar fällig?"):  # fmt: skip
        assert ready.asked_days(wish, NOW.date()) == [january] and ready.days_for(wish, 0, NOW.date()) == 40, wish
        assert telling.is_told(wish, NOW.date()), wish
    for wish, days in {"What must I do before March?": 68, "How many in December?": 9, "كم مهمة قبل يناير؟": 9}.items():
        assert ready.asked_days(wish, NOW.date()) == [] and ready.days_for(wish, 0, NOW.date()) == days, wish
    assert ready.asked_days("What is due on January 5?", NOW.date()) == [(date(2027, 1, 5), date(2027, 1, 5))]
    assert dates.month("I may go out.", NOW.date()) is None


def test_each_question_keeps_its_own_days() -> None:
    def day(month: int, number: int) -> date:
        return date(2026 if month == 12 else 2027, month, number)

    friday, january = (day(12, 25), day(12, 25)), (day(1, 1), day(1, 31))
    for wish, days in {
        "What is on Friday and how many tasks do I have in January?": [friday, january],
        "ماذا لدي يوم الجمعة وكم مهمة لدي في يناير؟": [friday, january],
        "What is due on Friday, and what is due from January 1 to January 10?": [friday, (day(1, 1), day(1, 10))],
        "What is on before Christmas, and what do I have between January 4 and January 20?":
            [(day(12, 22), day(12, 24)), (day(1, 4), day(1, 20))],
        "What do I have this month, and what is on January 5?": [(day(12, 22), day(12, 31)), (day(1, 5), day(1, 5))],
        "What is due January 1 to 10?": [(day(1, 1), day(1, 10))], "ماذا لدي من 1 إلى 10 يناير؟": [(day(1, 1), day(1, 10))],
        "What do I have between 3 and 5 January?": [(day(1, 3), day(1, 5))], "ماذا لدي بين 3 و5 يناير؟": [(day(1, 3), day(1, 5))],
        "What do I have between the 3rd and the 5th of January?": [(day(1, 3), day(1, 5))],
        "Was habe ich zwischen dem 3. und 5. Januar?": [(day(1, 3), day(1, 5))], "What is due on January 5?": [(day(1, 5),) * 2],
    }.items():  # fmt: skip
        assert ready.asked_days(wish, NOW.date()) == days, wish
        assert ready.days_for(wish, 0, NOW.date()) == (days[-1][1] - NOW.date()).days, wish
    said = ready.plainly(mixed("What do I have this month, and how many are there on January 5?", 14))
    assert "December 22 to December 31" in said and "January 5" in said and "Together" not in said


TWO = datetime(2026, 12, 23, 9, 0)  # a Wednesday: what comes "before Friday" ends tomorrow


def told_about(wish: str, **due: date) -> str:
    """What the app itself says, after it looked as far as the wish goes."""
    ahead = ready.days_for(wish, 0, TWO.date())
    entries = [facts.Entry(title, "Tasks", day, owed=True) for title, day in due.items()]
    groups = facts.groups(entries, TWO.date(), ahead)
    return ready.plainly(wording.Material(wish, TWO, groups, [], True, ahead))


SOME = {"Dentist": date(2026, 12, 23), "Gym": date(2026, 12, 23), "Passport": date(2027, 1, 5),
        "Library": date(2027, 1, 12), "Tax": date(2027, 2, 3)}  # fmt: skip


@pytest.mark.parametrize(
    ("wish", "says"),
    [
        ("What is on before Christmas, and what do I have in January?",
         "From January 1 to January 31: **Passport** and **Library**."),
        ("What is due by Monday, and what do I have in January?",
         "From January 1 to January 31: **Passport** and **Library**."),
        ("What must be done before Friday and how many are due in February?",
         "1 from February 1 to February 28: **Tax**."),
        ("What do I have in January, and what is due before Friday?",
         "From January 1 to January 31: **Passport** and **Library**."),
        ("What is due until Monday, and what do I have in January and in February?",
         "From February 1 to February 28: **Tax**."),
        ("ما المطلوب قبل 25 ديسمبر، وماذا لدي في يناير؟", "من 1 يناير إلى 31 يناير: **Passport** و**Library**."),
        ("ما المطلوب حتى يوم الاثنين، وكم مهمة لدي في فبراير؟", "من 1 فبراير إلى 28 فبراير، العدد 1: **Tax**."),
    ],
)  # fmt: skip
def test_a_month_after_a_question_up_to_a_day_is_looked_at_too(wish: str, says: str) -> None:
    said = told_about(wish, **SOME)
    assert says in said, said
    assert "**Dentist** and **Gym**" in said or "**Dentist** و**Gym**" in said, said
    assert "Nothing is due from" not in said and "لا شيء مطلوب من" not in said, said


@pytest.mark.parametrize(
    ("wish", "today", "tomorrow", "both"),
    [
        ("What is on before Christmas, and what do I have in January?", "Today: **Dentist** and **Gym**.",
         "Nothing comes tomorrow.", "Tomorrow: **Plumber**."),
        ("What is due by tomorrow, and what is due next week?", "Today: **Dentist** and **Gym**.",
         "Nothing comes tomorrow.", "Tomorrow: **Plumber**."),
        ("What must I do before Friday, and is anything due on January 5?", "Today: **Dentist** and **Gym**.",
         "Nothing comes tomorrow.", "Tomorrow: **Plumber**."),
        ("ما المطلوب قبل 25 ديسمبر، وماذا لدي في يناير؟", "اليوم: **Dentist** و**Gym**.", "لا شيء غدًا.",
         "غدًا: **Plumber**."),
        ("ما المطلوب قبل يوم الجمعة، وماذا لدي في فبراير؟", "اليوم: **Dentist** و**Gym**.", "لا شيء غدًا.",
         "غدًا: **Plumber**."),
    ],
)  # fmt: skip
def test_what_is_due_today_is_never_called_tomorrow(wish: str, today: str, tomorrow: str, both: str) -> None:
    said = told_about(wish, **SOME)
    assert said.startswith(f"{today} {tomorrow} "), said
    said = told_about(wish, **SOME, Plumber=date(2026, 12, 24))
    assert said.startswith(f"{today} {both} "), said


def test_one_question_up_to_a_day_or_about_a_month_is_told_as_before() -> None:
    for wish, says in {
        "What is due before Christmas?": "Still open today: **Dentist** and **Gym**. Nothing comes tomorrow.",
        "ما المطلوب قبل 25 ديسمبر؟": "ما زال مفتوحًا اليوم: **Dentist** و**Gym**. لا شيء غدًا.",
        "What is due tomorrow?": "Nothing comes tomorrow.", "ماذا لدي غدًا؟": "لا شيء غدًا.",
        "What do I have in January?": "From January 1 to January 31: **Passport** and **Library**.",
        "ماذا لدي في يناير؟": "من 1 يناير إلى 31 يناير: **Passport** و**Library**.",
        "What is due in March?": "Nothing is due from March 1 to March 31.",
        "ماذا لدي في مارس؟": "لا شيء مطلوب من 1 مارس إلى 31 مارس.",
    }.items():  # fmt: skip
        assert told_about(wish, **SOME) == says, wish
    # Days that nobody looked at are never called empty.
    beyond = wording.Material("What is due in March?", TWO, [], [], True, 7)
    assert ready.plainly(beyond) == ""
    # The month only says where the day is, so nobody has to look further than that day.
    for wish, days in {"What is due in December before Christmas?": 1, "What must be done before Friday?": 1,
                       "ما المطلوب قبل يوم الجمعة؟": 1, "What is due by Monday?": 5}.items():  # fmt: skip
        assert ready.days_for(wish, 7, TWO.date()) == days, wish


def test_a_count_keeps_its_own_days_beside_another_question() -> None:
    assert ready.days_for("How many tasks before New Year, and is Saturday free?", 0, NOW.date()) == 9
    assert ready.days_for("Is Saturday free, and how many tasks before New Year?", 0, NOW.date()) == 9
    said = ready.plainly(mixed("ماذا لدي يوم الجمعة، وكم مهمة هذا الشهر؟", 9))
    assert said.startswith("المجموع حتى 31 ديسمبر: ")


def test_two_dates_are_two_days_and_can_be_counted() -> None:
    entries = [
        facts.Entry(name, "x", date(2026, 12, day)) for name, day in (("A", 28), ("B", 28), ("C", 29), ("D", 31))
    ]
    wish = "Tell me what is due on the 28th and the 31st, and how many tasks that makes"
    about = wording.Material(wish, NOW, facts.groups(entries, NOW.date(), 10), [], True, 10)
    said = ready.plainly(about)
    assert "2 on Monday, December 28: **A** and **B**." in said and "1 on Thursday, December 31: **D**." in said
    assert "Together: 3." in said and "**C**" not in said


def test_what_is_long_over_is_not_told_as_an_answer() -> None:
    for wish in ("What was due last week?", "ماذا كان علي الأسبوع الماضي؟", "What was due yesterday?"):
        assert telling.may_miss(wish, "**", NOW.date()) and not telling.is_told(wish, NOW.date()), wish


def test_a_count_of_one_day_stays() -> None:
    for text in ("You have two tasks today.", "Two more things are due today: [2] and [3].", "One thing is overdue."):
        assert telling.known(text, mixed("How many tasks do I have today?")) == (text, False)


def test_the_app_says_it_plainly() -> None:
    assert (
        ready.plainly(mixed("Is tomorrow quiet?", 1))
        == "Tomorrow: **Pick up 12 chairs** and **Return 3 books**. Overdue: **Pay the bill**."
    )
    assert ready.plainly(mixed("What is on today and tomorrow?", 1)).startswith("Today: **Dentist** and ")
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
        "One more comes after that. No day has more than one thing."
    )


def test_an_own_wish_is_answered_with_what_is_known(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        here.models.orders = "Good morning, Alex. The weather is cold and grey. Tomorrow is quiet."
        await add(here, morning(found, wish="Greet me, say what the weather is like. Is tomorrow quiet?"))
        page = await today(here)
        assert part(page, "text")["text"] == "Tomorrow: **Return the library books**."
        assert part(page, "facts")["data"]["why"] == "live" and part(page, "facts")["data"]["ahead"] == 1

    live(check)


def test_a_wish_that_reaches_further(live: Live) -> None:
    """The person hears how far it looked, and that this may not be all they asked for."""

    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        asked = len(here.models.log)
        await add(here, morning(found, wish="How many tasks are open in total, and which are important?"))
        rows = (await here.http.get("/api/state")).json()["scheduled"]
        assert rows[0]["ahead"] == 0  # what the person chose stays what the form shows
        page = await today(here)
        said, data = part(page, "text")["text"], part(page, "facts")["data"]
        assert said.startswith("In all up to ") and data["why"] == "partly" and data["ahead"] == ready.FAR
        assert len(here.models.log) == asked  # no model counts

    live(check)


def test_a_lookup_of_ones_own_sees_no_further(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        own = [{"connector": found["id"], "tool": "list_tasks", "values": {"status": "open", "due_to": "in 3 days"}}]
        await add(here, morning(found, wish="How many tasks are open in total?", lookups=own))
        assert part(await today(here), "facts")["data"]["ahead"] == 3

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


@pytest.mark.parametrize(
    ("wish", "text", "stays"),
    [
        ("How many today, and when does the library close?", "The library closes tomorrow with [5].", False),
        ("How many today, and when does the library close?", "[2] and [3] are on today.", True),
        ("When do I go to the dentist?", "The dentist is today: [2].", True),
        ("When should I call the plumber?", "Call the plumber the day after tomorrow: [6].", True),
        ("Where do I start?", "Start with [2].", True),
        ("Who comes with me to the dentist?", "Nobody comes with you to [2].", False),
        ("كم مهمة عندي اليوم، ومتى تغلق المكتبة؟", "غلق المكتبة غداً في [5].", False),
        ("كم مهمة عندي اليوم، ومتى تغلق المكتبة؟", "لديك اليوم [2] و[3].", True),
        ("متى أبدأ؟", "ابدأ بـ [2].", True),
    ],
)
def test_what_no_list_tells_is_not_made_up(wish: str, text: str, stays: bool) -> None:
    assert telling.known(text, mixed(wish, 3)) == ((text, False) if stays else ("", True))


def test_days_that_a_wish_names() -> None:
    christmas, saturday, twelfth = date(2026, 12, 25), date(2026, 12, 26), date(2027, 1, 12)
    for wish, days in {
        "Is anything on for the 25th?": [christmas], "What is due on Friday?": [christmas],
        "Tell me what is due on January 12.": [twelfth], "Was ist am Freitag fällig?": [christmas],
        "ماذا لدي يوم الجمعة؟": [christmas], "What is due today and on Saturday?": [NOW.date(), saturday],
        "And the day after tomorrow?": [NOW.date() + timedelta(2)],
        "What is on at Christmas?": [christmas], "What is due before New Year?": [],
        # Where several days begin or end, and what the app tells anyway.
        "What is due until Friday?": [], "What is due by the 30th?": [], "What comes in two weeks?": [], "What is due today?": [],
        "What is on tomorrow?": [NOW.date() + timedelta(1)], "What comes this week?": [], "ماذا لدي حتى يوم الجمعة؟": [],
    }.items():  # fmt: skip
        assert ready.asked_days(wish, NOW.date()) == [(day, day) for day in days], wish
    for wish in ("How many tasks are due from Monday to Friday next week?", "From Monday to Friday?",
                 "What is due between Monday and Friday?", "كم مهمة من الاثنين إلى الجمعة؟", "Was ist von Montag bis Freitag?",
                 "Next week, Monday to Friday?", "And between December 28 and January 1?"):  # fmt: skip
        assert ready.asked_days(wish, NOW.date()) == [(date(2026, 12, 28), date(2027, 1, 1))], wish
        assert ready.days_for(wish, 0, NOW.date()) == 10, wish
    assert ready.asked_days("Is it Monday or Friday?", NOW.date()) == [
        (christmas, christmas),
        (date(2026, 12, 28),) * 2,
    ]
    january = (date(2027, 1, 1), date(2027, 1, 31))
    assert ready.asked_days("Write a poem about winter and list January", NOW.date()) == [january]
    assert ready.asked_days("What do I have next month?", NOW.date()) == [january]
    assert ready.days_for("Tell me what is due on January 12.", 0, NOW.date()) == 21
    assert ready.days_for("What is due on 1 December 2030?", 0, NOW.date()) == dates.MOST_DAYS
    for wish, ahead in {"How many are due by January 12?": 21, "What is left before New Year's Eve?": 8,
                       "How many tasks are due by January?": 9}.items():  # fmt: skip
        assert ready.days_for(wish, 0, NOW.date()) == ahead and ready.is_far(wish, NOW.date()), wish


def test_what_a_model_makes_up_isnt_asked_about_the_list() -> None:
    for wish, alone in {
        "A short joke, and what is on for Saturday.": "A short joke", "A poem about cats, dogs and birds": "",
        "Tell me what is due today and cheer me up.": "cheer me up.", "نكتة قصيرة، وماذا لدي يوم السبت؟": "نكتة قصيرة",
        "احك لي نكتة وما الذي تأخر؟": "احك لي نكتة",
        "Say hello. Tell me a joke. What is overdue?": "Say hello. Tell me a joke",
        "Tell me what is on today and wish me luck": "wish me luck",
    }.items():  # fmt: skip
        assert telling.alone(mixed(wish)).wish == (alone or wish), wish


def test_beside_a_joke_nothing_is_said_about_the_day() -> None:
    about = telling.alone(mixed("A short joke, and what is on for Saturday."))
    asked = wording.ask(about, "L-Ai", 4000).turns[0].text
    assert "A short joke" in asked and "Saturday" not in asked and "December" not in asked
    assert wording.check("It's Wednesday, and the calendar is almost full. You're doing great.", about)
    assert not wording.check("Why was the calendar so popular? It had a lot of dates.", about)


def test_the_day_of_something_overdue_is_over() -> None:
    about = mixed("What should I finish?")
    assert "is over" in wording.check("Finish [2] today, and [1] on Saturday.", about)
    for fine in ("[1] was due on Saturday.", "[1] is overdue since Saturday.", "[1] is overdue."):
        assert not wording.check(fine, about), fine


def test_a_named_day_comes_first() -> None:
    def said(wish: str, ahead: int = 7) -> str:
        return ready.plainly(mixed(wish, ahead))

    late = " Overdue: **Pay the bill**."
    assert said("What is due on Thursday?") == f"On Thursday, December 24: **Call the plumber**.{late}"
    assert said("Is anything on for the 25th?") == f"Nothing is due on Friday, December 25.{late}"
    assert said("How many are due on Thursday?") == f"1 on Thursday, December 24: **Call the plumber**.{late}"
    assert said("What is on today and on Friday?") == (
        f"Today: **Dentist** and **Water the plants**. Nothing is due on Friday, December 25.{late}"
    )
    assert said("ماذا لدي يوم الجمعة؟").startswith("لا شيء مطلوب يوم الجمعة، 25 ديسمبر.")
    partly = wording.Material("What is due on Friday?", NOW, [], [], False, 7)
    assert ready.plainly(partly) == ""  # nobody knows that when a part couldn't be looked up


def test_whether_the_named_days_are_all_that_was_asked_for() -> None:
    for wish in (
        "What is due on Friday?",
        "What is due on Friday, and what is overdue?",
        "What is due today and on Saturday?",
        "What is on at Christmas or New Year's Eve?",
        "ماذا لدي يوم الجمعة؟",
    ):
        assert telling.is_told(wish, NOW.date()), wish
    for wish in ("What is due on Friday, and which is important?", "When am I free on Friday?",
                 "Is anything due on Friday or at Easter?"):  # fmt: skip
        assert not telling.is_told(wish, NOW.date()), wish
    assert telling.may_miss("What is left before Easter?", "**Dentist**", NOW.date())
    assert telling.may_miss("ماذا لدي قبل العيد؟", "**Dentist**", NOW.date())


def test_the_app_answers_for_a_named_day(live: Live) -> None:
    async def check(here: World) -> None:
        found = await here.connect("tasks")
        at(here, "08:00")
        asked, day = len(here.models.log), date.today() + timedelta(20)
        here.connectors.tasks[0]["due_date"] = day.isoformat()
        await add(here, morning(found, wish=f"What is due on {day.day} {dates.MONTHS[day.month - 1]}?"))
        page = await today(here)
        data = part(page, "facts")["data"]
        assert here.connectors.tasks[0]["title"] in part(page, "text")["text"].split(". ")[0]
        assert data["why"] == "" and data["ahead"] == 20 and len(here.models.log) == asked

    live(check)


def test_the_days_that_were_asked_about_stand_in_the_list() -> None:
    today = NOW.date()
    many = [facts.Entry(f"No. {n}", "Tasks", today + timedelta(1 + n // 5), owed=True) for n in range(100)]
    groups = facts.groups(many, today, 30)

    def shown(*days: tuple[date, date]) -> list[str]:
        (only,) = facts.as_data(groups, days)
        assert only["count"] == 100
        return [one["title"] for one in only["entries"]]

    assert shown() == [f"No. {n}" for n in range(12)]
    week = (today + timedelta(4), today + timedelta(6))
    assert shown(week) == [f"No. {n}" for n in range(15, 30)]
    late = (today + timedelta(20), today + timedelta(20))
    assert shown(late) == [f"No. {n}" for n in (*range(7), *range(95, 100))]
    assert len(shown((today, today + timedelta(30)))) == 40
