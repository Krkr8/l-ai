"""The three ready scheduled messages, in words that the app writes itself.

They ask for plain facts: what is due, and which day is the fullest. Code can say that without a mistake, at once, and
while no model is there. A model words the messages for which somebody wrote a wish of their own.
"""

import re
from datetime import date, timedelta

from . import dates
from .dates import DAYS_ON, MOST_DAYS, NEXT_DAY, NEXT_MONTH, SPAN, THIS_MONTH
from .facts import Entry
from .wording import DONE, FULLEST, GERMAN, Material, count_days, filled, fullest_days
from .words import HOW_MANY, LATE, plain

# What they ask for, as the page writes it. Whoever changes a word of it gets a model.
WISHES = {
    "A short good morning, then what is on today and what is overdue.": ("en", "morning"),
    "What is still open today, and what comes tomorrow.": ("en", "evening"),
    "What the coming week looks like, and which day is the fullest.": ("en", "weekly"),
    "تحية صباح قصيرة، ثم ما هو مطلوب اليوم وما هو متأخر.": ("ar", "morning"),
    "ما بقي مفتوحًا من اليوم، وما يأتي غدًا.": ("ar", "evening"),
    "كيف يبدو الأسبوع القادم، وأي يوم هو الأكثر ازدحامًا.": ("ar", "weekly"),
    "Eine kurze Begrüßung, dann was heute ansteht und was überfällig ist.": ("de", "morning"),
    "Was heute noch offen ist und was morgen kommt.": ("de", "evening"),
    "Wie die kommende Woche aussieht und welcher Tag am vollsten ist.": ("de", "weekly"),
}
NAMES = {
    "en": {"morning": "Morning", "evening": "Evening", "weekly": "The week ahead"},
    "ar": {"morning": "الصباح", "evening": "المساء", "weekly": "الأسبوع القادم"},
    "de": {"morning": "Am Morgen", "evening": "Am Abend", "weekly": "Die Woche im Blick"},
}
TEXTS = {
    "en": {
        "good_morning": "Good morning.",
        "good_afternoon": "Good afternoon.",
        "good_evening": "Good evening.",
        "today": "Today: {what}.",
        "nothing_today": "Nothing is due today.",
        "open": "Still open today: {what}.",
        "nothing_open": "Nothing is open any more today.",
        "late": "Overdue: {what}.",
        "nothing_late": "Nothing is overdue.",
        "tomorrow": "Tomorrow: {what}.",
        "nothing_tomorrow": "Nothing comes tomorrow.",
        "later": "The rest comes in the days after that.",
        "one_later": "One more comes after that.",
        "nothing_later": "Nothing else comes in the next seven days.",
        "nothing_week": "Nothing is due today or in the next seven days.",
        "nothing_until": "Nothing is due up to {day}.",
        "nothing_later_until": "Nothing else comes up to {day}.",
        "counted": "In all up to {day}: {count}.",
        "counted_late": "In all up to {day}: {count}, {late} of them overdue.",
        "fullest": "The fullest day is {day}: {what}.",
        "fullest_told": "The fullest day is {day}.",
        "no_fullest": "Several days are equally full.",
        "one_each": "No day has more than one thing.",
        "first": "The first thing comes on {day}: {what}.",
        "first_ones": "The first things come on {day}: {what}.",
        "two_fullest": "The fullest days are {day} and {other}.",
        "on_day": "On {day}: {what}.",
        "on_day_counted": "{count} on {day}: {what}.",
        "nothing_on_day": "Nothing is due on {day}.",
        "in_days": "From {day}: {what}.",
        "in_days_counted": "{count} from {day}: {what}.",
        "nothing_in_days": "Nothing is due from {day}.",
        "from_to": "{day} to {last}",
        "day_and_date": "{day}, {date}",
        "undated": "Without a date: {what}.",
        "done": "Done today: {what}.",
        "name_today": "today",
        "name_tomorrow": "tomorrow",
        "name_next": "next {day}",
        "date": "{month} {day}",
        "together": "Together: {count}.",
        "and": " and ",
        "comma": ", ",
        "more": "{what} and {count} more",
    },
    "ar": {
        "good_morning": "صباح الخير.",
        "good_afternoon": "مساء الخير.",
        "good_evening": "مساء الخير.",
        "today": "اليوم: {what}.",
        "nothing_today": "لا شيء مطلوب اليوم.",
        "open": "ما زال مفتوحًا اليوم: {what}.",
        "nothing_open": "لم يبقَ شيء مفتوح اليوم.",
        "late": "متأخر: {what}.",
        "nothing_late": "لا شيء متأخر.",
        "tomorrow": "غدًا: {what}.",
        "nothing_tomorrow": "لا شيء غدًا.",
        "later": "ويأتي الباقي في الأيام التالية.",
        "one_later": "ويأتي أمر آخر بعد ذلك.",
        "nothing_later": "لا يأتي شيء آخر في الأيام السبعة القادمة.",
        "nothing_week": "لا شيء مطلوب اليوم ولا في الأيام السبعة القادمة.",
        "nothing_until": "لا شيء مطلوب حتى {day}.",
        "nothing_later_until": "لا يأتي شيء آخر حتى {day}.",
        "counted": "المجموع حتى {day}: {count}.",
        "counted_late": "المجموع حتى {day}: {count}، منها متأخر: {late}.",
        "fullest": "أكثر الأيام ازدحامًا {day}: {what}.",
        "fullest_told": "أكثر الأيام ازدحامًا {day}.",
        "no_fullest": "عدة أيام مزدحمة بالقدر نفسه.",
        "one_each": "لا يوجد يوم فيه أكثر من أمر واحد.",
        "first": "أول ما يأتي {day}: {what}.",
        "first_ones": "أول ما يأتي {day}: {what}.",
        "two_fullest": "أكثر الأيام ازدحامًا {day} و{other}.",
        "on_day": "يوم {day}: {what}.",
        "on_day_counted": "يوم {day}، العدد {count}: {what}.",
        "nothing_on_day": "لا شيء مطلوب يوم {day}.",
        "in_days": "من {day}: {what}.",
        "in_days_counted": "من {day}، العدد {count}: {what}.",
        "nothing_in_days": "لا شيء مطلوب من {day}.",
        "from_to": "{day} إلى {last}",
        "day_and_date": "{day}، {date}",
        "undated": "بلا تاريخ: {what}.",
        "done": "أُنجز اليوم: {what}.",
        "name_today": "اليوم",
        "name_tomorrow": "غدًا",
        "name_next": "{day} القادم",
        "date": "{day} {month}",
        "together": "المجموع: {count}.",
        "and": " و",
        "comma": "، ",
        "more": "{what} و{count} غيرها",
    },
    "de": {
        "good_morning": "Guten Morgen.",
        "good_afternoon": "Guten Tag.",
        "good_evening": "Guten Abend.",
        "today": "Heute: {what}.",
        "nothing_today": "Heute steht nichts an.",
        "open": "Heute noch offen: {what}.",
        "nothing_open": "Heute ist nichts mehr offen.",
        "late": "Überfällig: {what}.",
        "nothing_late": "Nichts ist überfällig.",
        "tomorrow": "Morgen: {what}.",
        "nothing_tomorrow": "Morgen kommt nichts.",
        "later": "Der Rest kommt in den Tagen danach.",
        "one_later": "Danach kommt noch eine Sache.",
        "nothing_later": "In den nächsten sieben Tagen kommt sonst nichts.",
        "nothing_week": "Heute und in den nächsten sieben Tagen steht nichts an.",
        "nothing_until": "Bis {day} steht nichts an.",
        "nothing_later_until": "Bis {day} kommt sonst nichts.",
        "counted": "Insgesamt bis {day}: {count}.",
        "counted_late": "Insgesamt bis {day}: {count}, davon überfällig: {late}.",
        "fullest": "Am vollsten ist {day}: {what}.",
        "fullest_told": "Am vollsten ist {day}.",
        "no_fullest": "Mehrere Tage sind gleich voll.",
        "one_each": "An keinem Tag steht mehr als eine Sache an.",
        "first": "Am {day} kommt als Erstes: {what}.",
        "first_ones": "Am {day} kommt als Erstes: {what}.",
        "two_fullest": "Am vollsten sind {day} und {other}.",
        "on_day": "Am {day}: {what}.",
        "on_day_counted": "Am {day}, insgesamt {count}: {what}.",
        "nothing_on_day": "Am {day} steht nichts an.",
        "in_days": "Vom {day}: {what}.",
        "in_days_counted": "Vom {day}, insgesamt {count}: {what}.",
        "nothing_in_days": "Vom {day} steht nichts an.",
        "from_to": "{day} bis {last}",
        "day_and_date": "{day}, {date}",
        "undated": "Ohne Datum: {what}.",
        "done": "Heute erledigt: {what}.",
        "name_today": "heute",
        "name_tomorrow": "morgen",
        "name_next": "{day} nächster Woche",
        "date": "{day}. {month}",
        "together": "Zusammen: {count}.",
        "and": " und ",
        "comma": ", ",
        "more": "{what} und {count} weitere",
    },
}
DAYS = {
    "en": dates.DAYS,
    "ar": ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"),
    "de": ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"),
}

MONTHS = {
    "en": dates.MONTHS,
    "ar": (
        "يناير",
        "فبراير",
        "مارس",
        "أبريل",
        "مايو",
        "يونيو",
        "يوليو",
        "أغسطس",
        "سبتمبر",
        "أكتوبر",
        "نوفمبر",
        "ديسمبر",
    ),
    "de": (
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    ),
}


# A wish is short and may have none of the small words of a whole text: "Was steht an?"
IN_GERMAN = re.compile(
    rf"{GERMAN.pattern}|\b(?:steht|wie|wieviele?|welcher?|ich|habe|meine|woche|tage?n?|uber|fallig|uberfallig|aufgaben?|termine?)\b"
)


def is_ready(material: Material) -> bool:
    """Whether the app can say it all. An answer that is no list needs somebody who reads it."""
    return material.wish.strip() in WISHES and material.asked and not material.texts


def words(material: Material) -> str:
    if not material.groups and not material.whole:
        return ""  # nothing is known, and the message says so by itself
    language, kind = WISHES[material.wish.strip()]
    return filled(_Teller(material, language).tell(kind, greet=kind == "morning"), material.numbered)


def plainly(material: Material) -> str:
    """The same for a wish of somebody's own, when no model has said it right: what there is on the days it covers."""
    if not material.asked or material.texts or (not material.groups and not material.whole):
        return ""
    asks = plain(material.wish)
    language = "ar" if re.search(r"[\u0600-\u06ff]", asks) else "de" if IN_GERMAN.search(asks) else "en"
    if days := asked_days(material.wish, material.now.date()):
        return filled(_Teller(material, language).tell_days(days), material.numbered)
    kind = "weekly" if material.ahead > 1 else "evening" if material.ahead else "morning"
    return filled(_Teller(material, language).tell(kind, greet=False), material.numbered)


def here(name: str, wish: str, language: str) -> tuple[str, str]:
    """A ready message in the language of the app, also when it was switched on in another one."""
    about = WISHES.get(wish.strip())
    if about is None or about[0] == language:
        return name, wish
    wish = next(other for other, one in WISHES.items() if one == (language, about[1]))
    return NAMES[language][about[1]] if name == NAMES[about[0]][about[1]] else name, wish


AFTER = re.compile(r"\b(?:after|nach)(?: (?:the|dem|den))?\s*$|(?:^|\s)بعد(?: يوم)?\s*$")  # in front of a day
FAR = 62  # days, for somebody who asks about all there is
SEVERAL_DAYS = re.compile(  # in front of a day: it is where several of them begin or end
    r"\b(?:by|until|till|before|up to|to|through|within|from|since|after|between|starting|bis|vor|binnen|von|ab|"
    r"seit|nach|zwischen)(?: (?:the|dem|den|zum))?\s*$|(?:^|\s)(?:حتي|الي|قبل|خلال|من|منذ|بعد|بين)(?: يوم)?\s*$|"
    r"[-–]\s*$"
)
LONG = re.compile(
    r"^(?:by|until|till|before|within|bis|خلال)\b|^(?:in|بعد)\b.*(?:week|month|woche|monat|اسبوع|اسابيع|شهر)"
)
ALL_OF_IT = re.compile(
    r"\b(?:in total|total|altogether|overall|in all|(?:this|next|the whole) year|insgesamt|(?:next|coming) months|"
    r"(?:in|next) (?:the )?(?:next )?(?:\d+|two|three|four|five|six|a few|several|couple of) "
    r"(?:weeks|months)|fortnight)\b|المجموع|اجمالي|بالكامل|هذا العام|هذه السنه|الاشهر القادمه|الاسابيع القادمه"
)  # fmt: skip


def days_for(wish: str, ahead: int, today: date) -> int:
    """At least the days that the wish itself speaks of. "Is tomorrow quiet?" can't be told from today alone."""
    if (only := dates.limit(wish, today)) is not None and not _goes_beyond(wish, today, only):
        return only
    if span := dates.month(wish, today) or dates.span(wish, today):
        return min((span[1] - today).days, MOST_DAYS)
    asks = plain(wish)
    days = 7 if DAYS_ON.search(asks) else 1 if NEXT_DAY.search(asks) else 0
    if THIS_MONTH.search(asks):
        days = max(days, (_end_of_month(today) - today).days)
    if NEXT_MONTH.search(asks):
        days = max(days, (_end_of_month(_end_of_month(today) + timedelta(1)) - today).days)
    named, begins = [(one.last - today).days for one in dates.months(wish, today)], 0
    for one in dates.find(wish, today):
        until = dates.limit(wish[begins : one.at[1]], today)  # "before New Year, and is Saturday free?"
        after = FAR if AFTER.search(plain(wish[: one.at[0]])) else 0
        named.append(until if until is not None else (one.last - today).days + after)
        begins = one.at[1]
    return max(ahead, FAR if _is_about_all(wish, today) else days, *(min(one, MOST_DAYS) for one in named))


def _goes_beyond(wish: str, today: date, days: int) -> bool:
    """Whether a wish also names a month that comes later: "before Christmas, and what do I have in January?"

    "In December before Christmas" is no such one: there the month only says where the day is."""
    end = today + timedelta(days)
    return any(one.first > end or (one.last > end and dates.UNTIL.match(plain(one.words).strip()))
               for one in dates.months(wish, today))  # fmt: skip


def asked_days(wish: str, today: date) -> list[tuple[date, date]]:
    """The days that a wish names, when it isn't only about today: "tomorrow", "on Friday", "the 25th".

    As first and last day, which are the same except for "next month" or "from Monday to Friday". None of them when all
    of it lies before a day ("until Friday"), or when nobody can say which days are meant ("in two weeks"). A weekend is
    two days."""
    if span := dates.month(wish, today) or dates.span(wish, today):
        return [span] if span[0] > today else []
    found = dates.find(wish, today)
    single: set[tuple[date, date]] = set()
    spans = {(one.first, one.last) for one in dates.months(wish, today)}
    at = begins = 0
    while at < len(found):
        one, other = found[at], found[at + 1] if at + 1 < len(found) else None
        at += 1
        if other and one.exact and other.exact and one.first <= other.first and dates.joined(wish, one, other):
            spans.add((one.first, other.first))
            at, begins = at + 1, other.at[1]
            continue
        front, until = plain(wish[begins : one.at[0]]), dates.limit(wish[begins : one.at[1]], today)
        begins = one.at[1]
        if until is not None:
            spans.add((today, today + timedelta(until)))
        elif one.last < today:
            continue
        elif AFTER.search(front):  # "is there anything after New Year?"
            spans.add((one.last + timedelta(1), one.last + timedelta(FAR)))
        elif SEVERAL_DAYS.search(front) or LONG.search(plain(one.words).strip()):
            return []
        elif (one.last - one.first).days > 1:
            spans.add((one.first, one.last))
        else:
            single |= {(day, day) for day in (one.first, one.last) if day >= today}
    spans = {(max(first, today), last) for first, last in spans if last >= today}
    from_now = max((last for first, last in spans if first == today), default=None)
    if from_now and all(last <= from_now for _, last in spans | single):
        return []  # one list from today on tells all of it
    days = sorted(spans | single)
    return days if days and max(last for _, last in days) > today else []


def is_far(wish: str, today: date) -> bool:
    """About more than a week. Then the app counts and tells by itself: a model takes what it sees for all there is."""
    asks = plain(wish)
    if any((one.last - today).days > 7 for one in (*dates.find(wish, today), *dates.months(wish, today))):
        return True
    return any(one.search(asks) for one in (THIS_MONTH, NEXT_MONTH)) or _is_about_all(wish, today)


def _is_about_all(wish: str, today: date) -> bool:
    asks = plain(dates.without(wish, today))  # "by January 5" is about that day, and "in January" about a long time
    if ALL_OF_IT.search(asks):
        return True
    spans = (SPAN, LATE, NEXT_DAY, DAYS_ON, THIS_MONTH, NEXT_MONTH)
    named = dates.find(wish, today) or dates.months(wish, today) or any(one.search(asks) for one in spans)
    return HOW_MANY.search(asks) is not None and not named


def _end_of_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(4)).replace(day=1) - timedelta(1)


class _Teller:
    def __init__(self, material: Material, language: str) -> None:
        self.material, self.language, self.say = material, language, TEXTS[language]
        self.today = material.now.date()
        self.found: dict[str, list[tuple[int, Entry]]] = {}
        number = 0
        for group in material.groups:
            self.found[group.what] = list(enumerate(group.entries, number + 1))
            number += len(group.entries)

    def tell(self, kind: str, greet: bool) -> str:
        now, late, coming = (self.found.get(what, []) for what in ("today", "overdue", "next"))
        tomorrow = [one for one in coming if one[1].day == self.today + timedelta(1)]
        said, told = [], {number for number, _ in (*now, *tomorrow)}
        if greet:
            hour = self.material.now.hour
            said.append(self.say[f"good_{'morning' if hour < 12 else 'afternoon' if hour < 18 else 'evening'}"])
        week = self.material.ahead == 7
        asks = plain(self.material.wish)
        own = self.material.wish.strip() not in WISHES
        # "How many are done?" isn't answered by how many are left.
        counts = HOW_MANY.search(asks) and not DONE.search(asks) and not greet
        if counts and self.material.whole and (now or late or coming):
            said.append(
                self.say["counted_late" if late else "counted"].format(
                    day=self._last_day(), count=len(now) + len(late) + len(coming), late=len(late)
                )
            )
        for day in self._named_days() if own else ():  # "on Friday, and how many this month?"
            there = [one for one in coming if one[1].day == day]
            said.append(self._on(day, day, there, count=False))
            told |= {number for number, _ in there}
        if kind == "weekly" and not now and not coming:
            said.append(self._line("", [], whole="nothing_week" if week else "nothing_until"))
        elif kind == "evening":
            said.append(self._line("open", now, whole="nothing_today" if own else "nothing_open"))
        else:
            said.append(self._line("today", now, whole="nothing_today"))
        said.append(self._line("late", late, whole="nothing_late" if kind == "morning" else ""))
        if kind != "weekly" or now or coming:
            ahead = self.material.ahead > 0
            nothing = "nothing_later" if week else "nothing_later_until"
            nothing = "" if not ahead else "nothing_tomorrow" if kind != "weekly" or coming else nothing
            said.append(self._line("tomorrow", tomorrow, whole=nothing))
            later = [one for one in coming[len(tomorrow) :] if one[0] not in told]
            if later and not now and not tomorrow:  # "the rest" of nothing would make no sense
                first = [one for one in later if one[1].day == later[0][1].day]
                name = "first" if len(first) == 1 else "first_ones"
                said.append(self.say[name].format(day=self._named(first[0][1].day), what=self._some(first)))
                told |= {number for number, _ in first}
                later = later[len(first) :]
            if later:
                said.append(self.say["later" if len(later) > 1 else "one_later"])
        if kind == "weekly" and (now or coming) and (not own or FULLEST.search(asks)):
            said.append(self._fullest(told))
        said.append(self._line("undated", self.found.get("undated", [])))
        said.append(self._line("done", self.found.get("done", [])))
        return " ".join(one for one in said if one)

    def _named_days(self) -> list[date]:
        """The single days after tomorrow that a wish names besides something longer."""
        wish = self.material.wish
        return sorted({
            one.first for one in dates.find(wish, self.today)
            if one.exact and (one.first - self.today).days > 1
            and not SEVERAL_DAYS.search(plain(wish[: one.at[0]])) and not LONG.search(plain(one.words).strip())
        })  # fmt: skip

    def tell_days(self, days: list[tuple[date, date]]) -> str:
        """Only what was asked for, and what is overdue: everything else stands in the list."""
        asks = plain(self.material.wish)
        now, late, coming = (self.found.get(what, []) for what in ("today", "overdue", "next"))
        said, count = [], 0
        for day, last in days:
            within = coming if day > self.today or last == self.today else [*now, *coming]
            there = [one for one in within if one[1].day and day <= one[1].day <= last]
            count += len(now if last == self.today else there)
            if last == self.today:
                said.append(self._line("today", now, whole="nothing_today"))
            elif last == self.today + timedelta(1):
                if day == self.today:  # "before Friday", on a Wednesday
                    said.append(self._line("today", now, whole="nothing_today"))
                    there = [one for one in there if one[1].day == last]
                line = self._line("tomorrow", there, whole="nothing_tomorrow")
                said += [line] if line not in said else []
            else:
                said.append(self._on(day, last, there, HOW_MANY.search(asks) is not None))
        alike = all(day == last for day, last in days)  # "on Friday, and how many in January" are two questions
        if len(days) > 1 and alike and HOW_MANY.search(asks) and self.material.whole:
            said.append(self.say["together"].format(count=count))
        said.append(self._line("late", late, whole="nothing_late" if LATE.search(asks) else ""))
        return " ".join(one for one in said if one)

    def _on(self, day: date, last: date, there: list[tuple[int, Entry]], count: bool) -> str:
        """What there is on a day, or from one day to another."""
        if day == last:
            name = self.say["day_and_date"].format(day=DAYS[self.language][day.weekday()], date=self._date(day))
            how = "on_day"
        else:
            name, how = self.say["from_to"].format(day=self._date(day), last=self._date(last)), "in_days"
        if there:
            how += "_counted" if count else ""
            return self.say[how].format(day=name, count=len(there), what=self._some(there))
        looked = (last - self.today).days <= self.material.ahead  # nobody knows about the days after that
        return self.say[f"nothing_{how}"].format(day=name) if self.material.whole and looked else ""

    def _line(self, name: str, entries: list[tuple[int, Entry]], whole: str = "") -> str:
        """What there is, or that there is nothing. Nobody knows that when a part couldn't be looked up."""
        if entries:
            return self.say[name].format(what=self._some(entries))
        return self.say[whole].format(day=self._last_day()) if whole and self.material.whole else ""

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
        return self.say["one_each" if count[days[0]] == 1 else "no_fullest"]

    def _last_day(self) -> str:
        """The day up to which all of this is true."""
        day = self.today + timedelta(self.material.ahead)
        return self._named(day) if self.material.ahead < 2 else self._date(day)

    def _date(self, day: date) -> str:
        return self.say["date"].format(day=day.day, month=MONTHS[self.language][day.month - 1])

    def _named(self, day: date | None) -> str:
        if day is None:
            return ""
        ahead = (day - self.today).days
        if ahead < 2:
            return self.say["name_tomorrow" if ahead else "name_today"]
        if ahead > 7:
            return self._date(day)
        name = DAYS[self.language][day.weekday()]
        return self.say["name_next"].format(day=name) if ahead == 7 else name
