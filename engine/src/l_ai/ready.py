"""The three ready scheduled messages, in words that the app writes itself.

They ask for plain facts: what is due, and which day is the fullest. Code can say that without a mistake, at once, and
while no model is there. A model words the messages for which somebody wrote a wish of their own.
"""

from datetime import date, timedelta

from . import dates
from .facts import Entry
from .wording import Material, count_days, filled, fullest_days

# What they ask for, as the page writes it. Whoever changes a word of it gets a model.
WISHES = {
    "A short good morning, then what is on today and what is overdue.": ("en", "morning"),
    "What is still open today, and what comes tomorrow.": ("en", "evening"),
    "What the coming week looks like, and which day is the fullest.": ("en", "weekly"),
    "تحية صباح قصيرة، ثم ما هو مطلوب اليوم وما هو متأخر.": ("ar", "morning"),
    "ما بقي مفتوحًا من اليوم، وما يأتي غدًا.": ("ar", "evening"),
    "كيف يبدو الأسبوع القادم، وأي يوم هو الأكثر ازدحامًا.": ("ar", "weekly"),
}
TEXTS = {
    "en": {
        "good_morning": "Good morning.",
        "today": "Today: {what}.",
        "nothing_today": "Nothing is due today.",
        "open": "Still open today: {what}.",
        "nothing_open": "Nothing is open any more today.",
        "late": "Overdue: {what}.",
        "nothing_late": "Nothing is overdue.",
        "tomorrow": "Tomorrow: {what}.",
        "nothing_tomorrow": "Nothing comes tomorrow.",
        "later": "The rest comes in the days after that.",
        "nothing_later": "Nothing else comes in the next seven days.",
        "nothing_week": "Nothing is due today or in the next seven days.",
        "fullest": "The fullest day is {day}: {what}.",
        "fullest_told": "The fullest day is {day}.",
        "no_fullest": "No day is fuller than the others.",
        "two_fullest": "The fullest days are {day} and {other}.",
        "undated": "Without a date: {what}.",
        "done": "Done today: {what}.",
        "name_today": "today",
        "name_tomorrow": "tomorrow",
        "name_next": "next {day}",
        "and": " and ",
        "comma": ", ",
        "more": "{what} and {count} more",
    },
    "ar": {
        "good_morning": "صباح الخير.",
        "today": "اليوم: {what}.",
        "nothing_today": "لا شيء مطلوب اليوم.",
        "open": "ما زال مفتوحًا اليوم: {what}.",
        "nothing_open": "لم يبقَ شيء مفتوح اليوم.",
        "late": "متأخر: {what}.",
        "nothing_late": "لا شيء متأخر.",
        "tomorrow": "غدًا: {what}.",
        "nothing_tomorrow": "لا شيء غدًا.",
        "later": "ويأتي الباقي في الأيام التالية.",
        "nothing_later": "لا يأتي شيء آخر في الأيام السبعة القادمة.",
        "nothing_week": "لا شيء مطلوب اليوم ولا في الأيام السبعة القادمة.",
        "fullest": "أكثر الأيام ازدحامًا {day}: {what}.",
        "fullest_told": "أكثر الأيام ازدحامًا {day}.",
        "no_fullest": "لا يوم أكثر ازدحامًا من غيره.",
        "two_fullest": "أكثر الأيام ازدحامًا {day} و{other}.",
        "undated": "بلا تاريخ: {what}.",
        "done": "أُنجز اليوم: {what}.",
        "name_today": "اليوم",
        "name_tomorrow": "غدًا",
        "name_next": "{day} القادم",
        "and": " و",
        "comma": "، ",
        "more": "{what} و{count} غيرها",
    },
}
DAYS = {
    "en": dates.DAYS,
    "ar": ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"),
}


def is_ready(material: Material) -> bool:
    """Whether the app can say it all. An answer that is no list needs somebody who reads it."""
    return material.wish.strip() in WISHES and material.asked and not material.texts


def words(material: Material) -> str:
    if not material.groups and not material.whole:
        return ""  # nothing is known, and the message says so by itself
    language, kind = WISHES[material.wish.strip()]
    return filled(_Teller(material, language).tell(kind), material.numbered)


class _Teller:
    def __init__(self, material: Material, language: str) -> None:
        self.material, self.language, self.say = material, language, TEXTS[language]
        self.today = material.now.date()
        self.found: dict[str, list[tuple[int, Entry]]] = {}
        number = 0
        for group in material.groups:
            self.found[group.what] = list(enumerate(group.entries, number + 1))
            number += len(group.entries)

    def tell(self, kind: str) -> str:
        now, late, coming = (self.found.get(what, []) for what in ("today", "overdue", "next"))
        tomorrow = [one for one in coming if one[1].day == self.today + timedelta(1)]
        said = []
        if kind == "morning" and self.material.now.hour < 12:
            said.append(self.say["good_morning"])
        if kind == "weekly" and not now and not coming:
            said.append(self._line("nothing_week", [], whole="nothing_week"))
        elif kind == "evening":
            said.append(self._line("open", now, whole="nothing_open"))
        else:
            said.append(self._line("today", now, whole="nothing_today"))
        said.append(self._line("late", late, whole="nothing_late" if kind == "morning" else ""))
        if kind != "weekly" or now or coming:
            ahead = self.material.ahead > 0
            nothing = "nothing_tomorrow" if ahead and (kind != "weekly" or coming) else "nothing_later" if ahead else ""
            said.append(self._line("tomorrow", tomorrow, whole=nothing))
            if len(coming) > len(tomorrow):
                said.append(self.say["later"])
        if kind == "weekly" and (now or coming):
            said.append(self._fullest({one[0] for one in (*now, *tomorrow)}))
        said.append(self._line("undated", self.found.get("undated", [])))
        said.append(self._line("done", self.found.get("done", [])))
        return " ".join(one for one in said if one)

    def _line(self, name: str, entries: list[tuple[int, Entry]], whole: str = "") -> str:
        """What there is, or that there is nothing. Nobody knows that when a part couldn't be looked up."""
        if entries:
            return self.say[name].format(what=self._some(entries))
        return self.say[whole] if whole and self.material.whole else ""

    def _some(self, entries: list[tuple[int, Entry]]) -> str:
        """Three at most: all of them stand in the list below."""
        if len(entries) > 3:
            two = self.say["comma"].join(f"[{number}]" for number, _ in entries[:2])
            return self.say["more"].format(what=two, count=len(entries) - 2)
        named = [f"[{number}]" for number, _ in entries]
        first = self.say["comma"].join(named[:-1])
        return f"{first}{self.say['and']}{named[-1]}" if first else named[-1]

    def _fullest(self, told: set[int]) -> str:
        days, count = fullest_days(self.material), count_days(self.material)
        if not self.material.whole or not days or len(count) < 2:
            return ""
        if len(days) == 1:
            entries = [one for what in ("today", "next") for one in self.found.get(what, []) if one[1].day == days[0]]
            name = "fullest_told" if {number for number, _ in entries} <= told else "fullest"
            return self.say[name].format(day=self._named(days[0]), what=self._some(entries))
        if len(days) == 2 and count[days[0]] > 1:
            return self.say["two_fullest"].format(day=self._named(days[0]), other=self._named(days[1]))
        return self.say["no_fullest"]

    def _named(self, day: date) -> str:
        ahead = (day - self.today).days
        if ahead < 2:
            return self.say["name_tomorrow" if ahead else "name_today"]
        name = DAYS[self.language][day.weekday()]
        return self.say["name_next"].format(day=name) if ahead == 7 else name
