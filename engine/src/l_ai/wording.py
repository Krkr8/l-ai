"""Puts a scheduled message into words.

The list of entries is written by code and stands below, so the model only says a few sentences about it. It names
entries by their number, and code puts in the exact title. What it writes is checked: every day, time and number has to
come from the lookups. After two bad tries there are no words, only the list.
"""

import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import dates
from .context import shorten
from .dealing import RESULTS, wrapped
from .facts import Entry, Group
from .models import Request, Turn
from .words import LATE, NONE, plain

SYSTEM = (
    "You are {name}. You write one short message that the person gets at a time they set. Write in the language of "
    "what they want to hear. Be warm, calm and plain."
)
LISTED = (
    "This is what the list says: {draft}\n"
    "Say that in one to four short sentences of your own, the way the person wants to hear it, and in their language. "
    "The app puts the whole list with all dates right below your words, so don't write a list.\n"
    "- A number in brackets stands for an entry. The app puts its title in that place. Write only the brackets, each "
    "one once, and never say in your own words what an entry is about.\n"
    "- Name every entry that answers the person, with its day. {count}\n"
    "- Never mention a task, a date, a time or a number that doesn't stand here. Don't give advice about how to do "
    "something, don't guess why it matters, and don't say what kind of day or week it is or how it feels.\n"
    "- You don't know the weather, the news or the name of the person, unless it stands here."
)
DONT_COUNT = "Don't count: never say how many things there are. The list below your words shows it."
COUNT = "Say how many there are only with the numbers that stand here."
HOW_MANY = re.compile(r"\b(?:how many|how much|number of|count|wie viele?|anzahl)\b|\bكم\b|عدد")
NOTHING = (
    "The list is empty: {draft}\nSay just that in one or two short, plain and friendly sentences, in the language of "
    "what the person wants to hear. Don't invent anything to do, don't say what kind of day it is, and don't name any "
    "date, time or number."
)
PARTLY = (
    "Not everything could be looked up, so there may be more. Never say or hint that there is nothing else, that "
    "nothing is overdue, or that a day is free. The app tells the person what is missing."
)
READ = (
    "Sum up what matters for the person in at most five short sentences. Say only what stands in the results. Copy "
    "names, dates, times and numbers exactly. Leave out links."
)
FREE = (
    "Write one to four short sentences. Nothing was looked up, so you know nothing about the person's tasks, "
    "appointments or day. Don't invent any, and never say that there are none or that nothing is overdue. When that is "
    "what the person wants to hear, only greet them: the app tells them the rest. You don't know the weather, the news "
    "or the name of the person either, unless it stands here."
)
MADE_UP = (
    "Write that yourself, short and good. Write nothing else: no greeting, no explanation, and nothing about the "
    "person's day, tasks or calendar, which you don't know. The app adds what is due below your words."
)
AGAIN = "That can't be sent: {why}. Write the whole message again."
GROUPS = {
    "overdue": "Should have been done before today",
    "today": "Today",
    "next": "Coming up",
    "undated": "Without a date",
    "done": "Done today",
}
LIST_LINE = re.compile(r"^\s*(?:[-*•–]|\d{1,3}[.)]|#+)\s+", re.M)
MARK = re.compile(r"\*{0,2}\[(\d{1,3})\]\*{0,2}")
CLOCK = re.compile(r"(?<![\d:])(\d{1,2}):(\d{2})(?![\d:])")
COUNTS = {
    **{word: number for number, words in enumerate((
        "two zwei اثنان اثنين", "three drei ثلاث ثلاثه", "four vier اربع اربعه", "five funf خمس خمسه",
        "six sechs ست سته", "seven sieben سبع سبعه", "eight acht ثمان ثمانيه", "nine neun تسع تسعه",
        "ten zehn عشر عشره", "eleven elf", "twelve zwolf",
    ), 2) for word in words.split()},
}  # fmt: skip
MOST = 900  # letters
FEW_DAYS, FEW = 5, 7  # that many days with that many entries are told one by one


@dataclass(frozen=True)
class Material:
    """What a message is about."""

    wish: str  # what the person wants to hear, in their words
    now: datetime
    groups: list[Group]
    texts: list[tuple[str, str]]  # connector and what it said, when that was no list
    asked: bool  # whether anything was looked up at all
    ahead: int = 0
    main: str = ""  # what the person wrote for all chats
    whole: bool = True  # whether everything could be looked up, and may be told
    made_up: bool = False  # only a joke or the like, which stands above what the app says

    @property
    def numbered(self) -> list[str]:
        return [one.title for group in self.groups for one in group.entries]


def ask(material: Material, name: str, limit: int) -> Request:
    today = material.now.date()
    parts = [] if material.made_up else [f"It is {dates.named(today)}, {material.now:%H:%M}."]
    if material.main:
        parts.append(f"What the person wrote about themselves:\n{shorten(material.main, limit // 5)}")
    number, lines = 0, []
    for group in material.groups:
        lines.append(f"{GROUPS[group.what]}:")
        for one in group.entries:
            number += 1
            if number <= 40:
                facts = [_when(one.day, today) if group.what in ("overdue", "next") else "", one.time, one.details]
                lines.append(f"[{number}] {one.title}" + "".join(f", {fact}" for fact in facts if fact))
    if lines:
        parts.append(wrapped("the lookups", "list", "\n".join(lines)))
    for where, text in material.texts:
        parts.append(wrapped(where, "lookup", shorten(text, limit * 4 // 10 // len(material.texts))))
    parts.append(f"What the person wants in this message: {material.wish}")
    told = (
        LISTED
        if lines
        else READ
        if material.texts
        else NOTHING
        if material.asked
        else MADE_UP
        if material.made_up
        else FREE
    )
    asks = HOW_MANY.search(plain(material.wish)) is not None
    parts.append(told.replace("{draft}", draft(material)).replace("{count}", COUNT if asks else DONT_COUNT))
    if not material.whole:
        parts.append(PARTLY)
    if lines and material.texts:
        parts.append("Say first, from the other results, what answers the person, and then what is on the list.")
    system = SYSTEM.format(name=name)
    if lines or material.texts:
        system += f"\n\n{RESULTS}"
    return Request(system, (Turn("person", "\n\n".join(parts)),), (), min(600, limit // 4), False, careful=True)


def draft(material: Material) -> str:
    """What code can say about the list, in plain words. Small models get the facts right when they only retell them.

    It says how many there are only to somebody who asks. The list shows it anyway, and small models count wrong."""
    today, said, number = material.now.date(), [], 0
    per_day, told, short = count_days(material), False, True
    counted = HOW_MANY.search(plain(material.wish)) is not None
    fullest = fullest_days(material)
    found = {}
    for group in material.groups:
        found[group.what] = list(enumerate(group.entries, number + 1))
        number += len(group.entries)
    if entries := found.get("today"):
        said.append(f"Today: {_some(entries, counted)}.")
    elif material.whole:
        said.append("There is nothing for today.")
    if entries := found.get("overdue"):
        said.append(f"Overdue: {_some(entries, counted)}.")
    elif not material.ahead and material.whole:
        said.append("Nothing is overdue.")
    if entries := found.get("next"):
        days: dict[date, list[tuple[int, Entry]]] = {}
        for numbered in entries:
            if day := numbered[1].day:
                days.setdefault(day, []).append(numbered)
        # Somebody may ask about any of them ("before the weekend"), so all are named as long as that stays short.
        short = len(days) < 3 or (not counted and len(days) <= FEW_DAYS and len(entries) <= FEW)
        for day, those in days.items() if short else ():
            said.append(f"{_at_front(day, today)}: {_some(those, counted)}.")
        if not short:
            first, those = next(iter(days.items()))
            said.append(f"{_at_front(first, today)}: {_some(those, counted)}.")
            if fullest == [first] and per_day[first] > per_day[today]:
                said.append("That is the fullest day.")
                told = True
            # Counted from there on: small models don't take the first day away themselves.
            rest = len(entries) - len(those)
            more = "More comes" if not counted else "One more thing comes" if rest == 1 else f"{rest} more things come"
            said.append(f"{more} on the days after that.")
    elif material.ahead and material.whole:
        said.append("Nothing comes tomorrow." if material.ahead == 1 else "Nothing comes in the next seven days.")
    wanted = FULLEST.search(plain(material.wish)) is not None
    coming = sorted({one.day for _, one in found.get("next", []) if one.day})
    if not told and (wanted or (len(fullest) == 1 and len(coming) > 2)):
        # Those of the first days were named already.
        fresh = [one for one in found.get("next", []) if not short and one[1].day in fullest and fullest != coming[:1]]
        said.append(_about_fullest(material, fresh, counted))
    if entries := found.get("undated"):
        said.append(f"Without a date: {_some(entries, counted)}.")
    if entries := found.get("done"):
        said.append(f"Done: {_some(entries, counted)}.")
    return " ".join(one for one in said if one)


def count_days(material: Material) -> Counter[date]:
    """How many entries each day has, from today on."""
    return Counter(one.day for group in material.groups if group.what in ("today", "next")
                   for one in group.entries if one.day)  # fmt: skip


def fullest_days(material: Material) -> list[date]:
    """The day with the most entries, or all of them when several have as many."""
    per_day = count_days(material)
    return sorted(day for day, count in per_day.items() if count == max(per_day.values()))


def _about_fullest(material: Material, fresh: list[tuple[int, Entry]], counted: bool) -> str:
    fullest, per_day, today = fullest_days(material), count_days(material), material.now.date()
    if not fullest or not material.whole:
        return ""
    names = ["today" if day == today else _when(day, today) for day in fullest]
    if len(fullest) == 1:
        with_what = f", with {_some(fresh, counted)}" if fresh else ""
        return f"The fullest day is {names[0]}{with_what}."
    if len(fullest) == 2 and per_day[fullest[0]] > 1:
        return f"No day stands out: {names[0]} and {names[1]} are equally full."
    return "No day stands out as the fullest."


def _some(entries: list[tuple[int, Entry]], counted: bool = False) -> str:
    """Three at most, the rest stands in the list."""
    named = [f"[{number}]" + (f" at {one.time}" if one.time else "") for number, one in entries[:3]]
    if len(entries) > 3:
        return f"{named[0]}, {named[1]} and {f'{len(entries) - 2} more' if counted else 'more'}"
    words = " and ".join([", ".join(named[:-1]), named[-1]] if len(named) > 1 else named)
    return f"{words}, {len(entries)} in all" if counted and len(entries) > 1 else words


def _when(day: date | None, today: date) -> str:
    if day is None:
        return ""
    return "tomorrow" if day == today + timedelta(1) else f"{dates.DAYS[day.weekday()]}, {day.day} {dates.MONTHS[day.month - 1]}"  # fmt: skip  # noqa: E501


def _at_front(day: date, today: date) -> str:
    return "Tomorrow" if day == today + timedelta(1) else _when(day, today)


def tidy(text: str, titles: list[str]) -> str:
    """Numbers in the place of titles that were written out, and no list at the end, which the app has anyway."""
    lines = text.split("<result")[0].strip().split("\n")
    while len(lines) > 1 and (not lines[-1].strip() or re.match(r"\s*(?:[-*•]\s*)?(?:\*\*)?\[\d+\]", lines[-1])):
        lines.pop()
    text = "\n".join(lines)
    for number, title in enumerate(titles, 1):
        if len(title) > 5 and titles.count(title) == 1:
            text = re.sub(rf"(?<!\w)[\"“„«*]*{re.escape(title)}[\"”“»*]*(?!\w)", f"[{number}]", text, flags=re.I)
    for number, title in enumerate(titles, 1):  # "you call Call the plumber"
        text = re.sub(rf"\b{re.escape((title.split() or [title])[0])}\s+\[{number}\]", f"[{number}]", text, flags=re.I)
    text = re.sub(r"\b(Today|Tomorrow) is (?=\[\d)", r"\1: ", text)  # "Tomorrow is Return the books"
    text = re.sub(r"[(\[]\s*(\[\d+\])\s*[)\]]", r"\1", text)
    text = re.sub(r"\[(\d+)\](?:[\s:,–-]*\[\1\])+", r"[\1]", text)
    text = re.sub(r"(?<=\d\])[ \t]+(?=\[\d)", ", ", text).strip()
    text = re.sub(r"(?<=[.!?؟])\s+\[\d+\](?:[\s,،]*(?:and |und |و)?\[\d+\])*[.\s]*$", "", text)  # the list once more
    return re.sub(r"(?<=[.!?؟])\s+[^.!?؟]*:$", "", text)  # "Here is the list:"


JOINER = "\u2060"


def filled(text: str, titles: list[str]) -> str:
    """Puts the exact titles in the place of their numbers."""

    def title(match: re.Match[str]) -> str:
        # Never a backslash before an opening bracket: that begins a formula. Only what could be a link needs one.
        exact = re.sub(r"([\\`*_<>#|~!$]|\](?=[(\[:]))", r"\\\1", titles[int(match[1]) - 1])
        # Bold can't begin between a letter and a sign, as in "و[2]". Something that isn't seen has to come first.
        touches = text[: match.start()][-1:].isalnum() and not exact[:1].isalnum()
        return f"**{JOINER if touches else ''}{exact}**"

    return MARK.sub(title, text)


def called_late(text: str, material: Material) -> str:
    """ "You also have [3] (overdue)": the app adds that itself where a model forgets it."""
    if LATE.search(plain(text)):
        return text
    late = [group.what == "overdue" for group in material.groups for _ in group.entries]
    word = "متأخر" if _is_arabic(text) else "überfällig" if GERMAN.search(plain(text)) else "overdue"
    return MARK.sub(lambda match: f"{match[0]} ({word})" if late[int(match[1]) - 1] else match[0], text)


GERMAN = re.compile(r"\b(?:und|der|die|das|heute|morgen|ist|du|dein|deine|guten|noch|zuerst|dann)\b")


def check(text: str, material: Material) -> str:
    """What can't stay in this text, in words for the model. Nothing when everything in it is known."""
    today = material.now.date()
    if not text:
        return "it was too long"
    titles = material.numbered
    used = [int(match[1]) for match in MARK.finditer(text)]
    if any(not 1 <= number <= len(titles) for number in used):
        return "it uses a number in brackets that isn't on the list"
    if twice := next((one for one in used if used.count(one) > 1), 0):
        return f"it names [{twice}] more than once"
    if len(text) > MOST * (1 if material.groups or not material.texts else 2):
        return "it is too long"
    if re.search(r"https?:|www\.|\]\(", text):
        return "it has a link"
    if material.groups and LIST_LINE.search(text):
        return "it has a list, but the app adds the list itself"
    bare = MARK.sub(" ◆ ", text)
    source = "\n".join([material.wish, material.main, *titles, *(said for _, said in material.texts)])
    source += "\n" + "\n".join(f"{one.time} {one.details}" for group in material.groups for one in group.entries)
    return (
        _wrong_days(text, bare, source, material, today)
        or _wrong_numbers(bare, source, material)
        or _wrong_names(bare, source)
        or told_again(bare, material)
        or _translated(text, material)
        or _wrongly_knowing(bare, material)
        or _wrongly_late(text, material)
        or _wrongly_many(bare, source, material)
        or _wrongly_free(bare, material)
        or _others_wrongly_free(text, material)
        or _wrongly_sure(bare, material)
        or _wrongly_compared(text, material)
        or _wrongly_shared_out(bare, material)
        or _wrongly_counted(text, material)
        or _wrongly_done(text, material)
    )


def _wrong_days(text: str, bare: str, source: str, material: Material, today: date) -> str:
    ordered = [one for group in material.groups for one in group.entries]
    known = {one.day for one in ordered if one.day} | {today}
    for found in dates.find(source, today):
        known |= {found.first, found.last}
    for match in dates.ISO.finditer(source):
        try:
            known.add(date(int(match[1]), int(match[2]), int(match[3])))
        except ValueError:
            continue
    nearby = {today + timedelta(days) for days in range(material.ahead + 1)}
    for found in dates.find(bare, today):
        if not found.exact or found.first in known or found.first in nearby:
            continue
        # "since Friday" means the last one, not the next.
        if any(day.weekday() == found.first.weekday() and abs((day - today).days) <= 7 for day in known) and (
            plain(found.words).split()[-1] in dates.WEEKDAYS
        ):
            continue
        return f'"{found.words}" stands nowhere in the results'
    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", text):
        days = {ordered[int(match[1]) - 1].day for match in MARK.finditer(sentence)}
        if not days:
            continue
        for found in dates.find(MARK.sub(" ◆ ", sentence), today):
            fits = any(day and (day == found.first or day.weekday() == found.first.weekday()) for day in days)
            if found.exact and found.first != today and not fits:
                return f'"{found.words}" is the wrong day for what that sentence names'
            if found.exact and found.first > today and found.first not in days and not PASSED.search(plain(sentence)):
                return f'"{found.words}" is over for what that sentence names, say that it is overdue'
    if material.groups and not material.texts:
        listed = {one.weekday() for one in known if one != today}
        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", bare):
            if NONE.search(plain(sentence)) or UNTIL.search(plain(sentence)):
                continue
            for found in dates.find(sentence, today):
                if found.exact and found.first > today and found.first.weekday() not in listed | {today.weekday()}:
                    return f'"{found.words}" has nothing on the list'
    return _wrongly_shared_day(text, material, today)


def _wrongly_shared_day(text: str, material: Material, today: date) -> str:
    """Says one day for several things, and it isn't the day of all of them."""
    ordered = [one for group in material.groups for one in group.entries]
    late = Counter(one.day for group in material.groups if group.what == "overdue" for one in group.entries)
    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", text):
        found = [one for one in dates.find(MARK.sub(" ◆ ", sentence), today) if one.exact]
        # "Friday" may be the last one or the next one, so only the day of the week counts.
        said = {one.first.weekday() for one in found}
        named = [ordered[int(match[1]) - 1] for match in MARK.finditer(sentence)]
        past = found and LATE.search(plain(sentence))
        apart = [  # "[2] today, and [1] overdue": the day isn't said of that one
            ordered[int(match[1]) - 1]
            for part in re.split(r"[,،;]|\b(?:and|und)\b|\sو(?=\[)", sentence)
            if LATE.search(plain(part)) and not dates.find(MARK.sub(" ◆ ", part), today)
            for match in MARK.finditer(part)
        ]
        if len(said) == 1 and (past or found[0].first < today):
            (weekday,) = said
            if wrong := next(
                (
                    one
                    for one in named
                    if one.day and one.day < today and one.day.weekday() != weekday and one not in apart
                ),
                None,
            ):
                return f'"{found[0].words}" isn\'t the day of [{ordered.index(wrong) + 1}], just say overdue'
            words = re.findall(r"\w+", plain(_without_times(MARK.sub(" ", sentence), material)))
            counted = {COUNTS.get(word) or int(word) for word in words if word in COUNTS or word.isdecimal()}
            right = {count for day, count in late.items() if day and day.weekday() == weekday}
            if late and counted and not named and not counted & right and not CLAUSES.search(sentence):
                return f'"{found[0].words}" isn\'t the day of all of them, just say overdue'
    return ""


def _wrong_numbers(bare: str, source: str, material: Material) -> str:
    sizes = [len(group.entries) for group in material.groups]
    days_ahead = [one.day for group in material.groups if group.what == "next" for one in group.entries if one.day]
    days = [one.day for group in material.groups for one in group.entries]
    counts = {
        *sizes,
        *(days.count(day) for day in days),
        sum(sizes),
        sum(len(group.entries) for group in material.groups if group.what in ("overdue", "today")),
        *(
            sum(group.what == "next" and one.day != min(days_ahead) for one in group.entries)
            for group in material.groups
        ),
    }
    numbers = {int(one) for one in re.findall(r"\d+", source)} | counts | {material.now.day, material.now.year}
    clocks = {(int(match[1]), match[2]) for match in CLOCK.finditer(source)}
    for match in CLOCK.finditer(bare):
        if (int(match[1]), match[2]) not in clocks and match[0] != f"{material.now:%H:%M}":
            return f"the time {match[0]} stands nowhere in the results"
    rest = _without_times(bare, material)
    for one in re.findall(r"\d+", rest):
        if int(one) not in numbers:
            return f"the number {one} stands nowhere in the results"
    said = {word for word in plain(source).split() if word in COUNTS}
    for word in plain(rest).split():
        if word in COUNTS and COUNTS[word] not in numbers and word not in said:
            return f'"{word}" is a wrong count'
    return ""


def _without_times(bare: str, material: Material) -> str:
    rest = CLOCK.sub(" ", bare)
    for found in reversed(dates.find(rest, material.now.date())):
        rest = rest[: found.at[0]] + " " + rest[found.at[1] :]
    return rest


def _wrong_names(bare: str, source: str) -> str:
    """Something in quotes or in bold is a title, and titles are never the model's own."""
    known = plain(source)
    for match in re.finditer(r"\*\*([^*\n]{3,80})\*\*|[\"“„«]([^\"”“»\n]{3,80})[\"”“»]", bare):
        name = match[1] or match[2]
        if "◆" not in name and plain(name).strip(" .,:;!?") not in known:
            return f'"{name}" stands nowhere in the results'
    return ""


PASSED = re.compile(  # "it was due on Sunday" speaks of the last one, "pay it on Sunday" of the next one
    rf"{LATE.pattern}|\b(?:since|from|last|was|were|been|missed|already|still|seit|vom|letzten?|war|waren|noch)\b|"
    r"منذ|كان|الماضي|ما زال|لا يزال|من يوم"
)
NOTHING_AT_ALL = re.compile(
    r"\b(?:nothing|no (?:other |more |further )?(?:tasks?|entries|things)|none|nichts|keine (?:weiteren )?aufgaben?)\b|"
    r"لا شيء|لا يوجد|لا توجد|ليس لديك|ليس عندك"
)
FREE_DAY = re.compile(r"\b(?:free|frei|all clear|that is all|that's all)\b|(?:يوم|وقت) حر|فارغ")
NOTHING_TODAY = re.compile(
    r"\b(?:nothing|no tasks?|no entries|nichts|keine aufgaben?)\b(?! (?:else|more|weiter))|"
    r"لا شيء|لا يوجد|لا توجد|ليس لديك|ليس عندك"
)


def _wrongly_free(bare: str, material: Material) -> str:
    """Says that there is nothing today when there is."""
    if not any(group.what == "today" for group in material.groups):
        return ""
    for part in re.split(r"[.!?؟;,،:\n]+", plain(bare)):
        if NOTHING_TODAY.search(part) and re.search(r"today|heute|اليوم", part):
            return "there is something today"
    return ""


THE_OTHERS = re.compile(r"\b(?:others?|remaining|rest|andere\w*|ubrige\w*|restliche\w*)\b|بقيه|باقي|الاخري|المتبقيه")
EMPTY = re.compile(r"\b(?:empty|free|clear|open|nothing|no tasks?|leer|frei|nichts)\b|فارغ|خالي|حره|لا شيء|لا مهام")


def _others_wrongly_free(text: str, material: Material) -> str:
    """ "The other days are empty", while one of them has something that wasn't named."""
    entries = [one for group in material.groups for one in group.entries]
    named = {entries[int(match[1]) - 1].day for match in MARK.finditer(text)} | _days_said(text, material)
    if set(count_days(material)) <= named:
        return ""
    for part in re.split(r"[.!?؟](?:\s|$)|\n", text):
        words = plain(part)
        if (
            THE_OTHERS.search(words)
            and EMPTY.search(words)
            and not re.search(r"\btoday\b|\bof the day\b|\bheute\b|اليوم", words)
        ):
            return "other days have something too"
    return ""


THEIR_DAY = re.compile(
    r"\b(?:today|tomorrow|tasks?|to do|to-do|calendar|schedule|scheduled|appointments?|plans?|planned|due|agenda|list|"
    r"heute|morgen|aufgaben?|kalender|termine?|geplant|fallig|liste)\b|اليوم|غدا|مهام|مهمه|موعد|مواعيد|تقويم|جدول|قائمه"
)


ASKS_FOR_THEIR_DAY = re.compile(
    r"\b(?:overdue|due|my tasks?|to do list|to-do list|appointments?|my calendar|agenda|deadlines?|still open|busiest|"
    r"fullest|what (?:is|s|i have|do i have|have i)(?: got)?(?: still| left)?(?: on| open| planned| up| coming| there|"
    r" to do)? (?:today|tomorrow|this week|next week)|what comes|(?:coming|next|my) (?:week|day) looks|"
    r"how (?:is|does|will) my|(?:uber)?fallig|meine aufgaben|termine?|"
    r"was (?:steht|liegt|kommt|habe ich)\b.{0,30}\b(?:heute|morgen|woche)|wie (?:sieht|wird) (?:mein|meine|die))\b|"
    r"مهامي|مهام اليوم|موعد|مواعيد|تقويم|متاخر|مطلوب|مستحق|ازدحام|كيف يبدو|ما بقي|ماذا (?:لدي|عندي)"
)
HOW_IT_IS = re.compile(
    r"\byou(?: ve| have| ll have| will have| ve got| have got)\b(?: \w+){0,3} (?:time|moments?|day|evening|week|"
    r"morning|afternoon|weekend|hours?)\b|"
    r"\b(?:(?:your|the|this|a)(?: coming| next| whole)? (?:day|evening|week|morning|afternoon|weekend|calendar|"
    r"schedule|agenda|(?:to do |task )?list)(?: ahead)?|"
    r"today|tomorrow) (?:is|looks|will be|seems|feels|has|holds|brings)\b(?! (?:"
    + "|".join(day for day in dates.WEEKDAYS if day.isascii())
    + r"|the|\d))|"
    r"\bdu hast\b(?: \w+){0,3} zeit\b|\b(?:dein|deine|der|die) (?:tag|abend|woche|morgen) (?:ist|wird|sieht)\b|"
    r"(?:لديك|عندك)(?: \S+){0,2} (?:ال)?وقت|(?:يومك|مساوك|اسبوعك)"
)


def is_about_their_day(wish: str) -> bool:
    """Whether the person wants to hear what is due. Only a lookup can answer that."""
    return ASKS_FOR_THEIR_DAY.search(plain(wish)) is not None


def _wrongly_knowing(bare: str, material: Material) -> str:
    """Says how the person's day looks although nobody looked."""
    if material.asked:
        return ""
    for part in re.split(r"[.!?؟;,،:\n]+", plain(bare)):
        if (
            HOW_IT_IS.search(part)
            or FULLEST.search(part)
            or LATE.search(part)
            or (THEIR_DAY.search(part) and (NOTHING_AT_ALL.search(part) or FREE_DAY.search(part)))
        ):
            return "nothing was looked up, so nobody knows what there is or whether anything is overdue"
    return ""


FULLEST = re.compile(
    r"\b(?:fullest|busiest|heaviest|(?:the )?most (?:tasks?|items?|things?|entries|appointments?|to do|full|packed|"
    r"busy)|the most(?! of\b)|vollste\w*|vollsten|meisten|geschaftigste\w*)\b|الاكثر|اكثر يوم|اكثر الايام|"
    r"الاكثف|ازدحاما"
)
COMPARED = re.compile(
    r"\b(?:light(?:er|est)|quiet(?:er|est)|calm(?:er|est)|heavier|busier|fuller|empt(?:ier|iest)|fewest|"
    r"grows?|gets? (?:busy|full|heavy)|picks up|slows down|winds down|"
    r"increases?|ruhiger|ruhigste\w*|voller|leerer|leichter|"
    r"wenigsten)\b|\b(?:اخف|اهدا|اقل|تزداد|يزداد|تزيد|تقل|يخف)\b"
)
EQUAL = re.compile(r"\b(?:equal|equally|same|each|even|evenly|alike|gleich\w*|jeweils)\b|متساو|بالتساوي|نفس")
CLAUSES = re.compile(r"[,;،؛:]\s(?:و(?=\w))?|\b(?:and|but|while|und|aber|wahrend)\b|\sو(?=\w)")


def _days_in(part: str, material: Material) -> set[date]:
    """The days that a part of a sentence is about, by name or by what is named."""
    entries = [one for group in material.groups for one in group.entries]
    named = {entries[int(match[1]) - 1].day for match in MARK.finditer(part)}
    return {day for day in named if day} | _days_said(MARK.sub(" ◆ ", part), material)


def _days_said(text: str, material: Material) -> set[date]:
    """On a Tuesday, "Tuesday" is today, unless the list has something for the next one."""
    today, listed = material.now.date(), count_days(material)
    said = {one.first for one in dates.find(text, today) if one.exact}
    return {today if day == today + timedelta(7) and day not in listed else day for day in said}


def _wrongly_compared(text: str, material: Material) -> str:
    """Says which day is the fullest, or fuller than another, and it isn't so."""
    if not material.groups:
        return ""
    fullest, today, before = fullest_days(material), material.now.date(), ""
    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", text):
        if not material.texts and COMPARED.search(plain(sentence)):
            return "it compares days with each other, and only which one is the fullest is known"
        for clause in CLAUSES.split(sentence):
            if not FULLEST.search(plain(clause)):
                continue
            if len(fullest) != 1:
                named = _days_in(sentence, material)
                if not (NONE.search(plain(sentence)) or (EQUAL.search(plain(sentence)) and named <= set(fullest))):
                    return "no day has more than all others"
                continue
            days = _days_in(clause, material) or _days_in(sentence, material) or _days_in(before, material)
            if days != set(fullest) or NONE.search(plain(clause)):
                return f"the fullest day is {'today' if fullest[0] == today else _when(fullest[0], today)}"
        before = sentence
    return ""


ELSEWHERE = re.compile(
    r"\b(?:after|since|until|before|by|from|in all|altogether|nach|seit|bis|vor|ab|insgesamt)\b|بعد|منذ|حتي|حتى|قبل"
)


THINGS = r"(?:tasks?|things?|items?|entry|entries|appointments?|aufgaben?|termine?|dinge?|sachen?|auftrage?)"
SOME = re.compile(rf"\b{THINGS}\b|مهام|مهمه|امور|مواعيد|موعد")
JUST_ONE = re.compile(
    rf"\b(?:one|single|just a|only a|ein|eine|einen)(?: (?!or\b)\w+)? {THINGS}\b|(?:مهمه|امر|شيء|موعد) واحد"
)


def _wrongly_shared_out(bare: str, material: Material) -> str:
    """Says how many things a day has, and it has another number."""
    if not material.groups or material.texts:
        return ""
    per_day, today = count_days(material), material.now.date()
    late = sum(len(group.entries) for group in material.groups if group.what == "overdue")
    known = {
        int(one) for group in material.groups for one in re.findall(r"\d+", " ".join(x.details for x in group.entries))
    }
    for clause in re.split(rf"[.!?؟]\s|\n|{CLAUSES.pattern}", bare):
        words = plain(clause)
        days = _days_said(clause, material)
        if len(days) != 1 or LATE.search(words) or DONE.search(words) or ELSEWHERE.search(words):
            continue
        (day,) = days
        rest = plain(_without_times(clause, material))
        said = {
            COUNTS.get(word) or int(word) for word in re.findall(r"\w+", rest) if word in COUNTS or word.isdecimal()
        }
        right = {per_day[day], per_day[day] + late} if day == today else {per_day[day]}
        said -= known
        if JUST_ONE.search(words):
            said.add(1)
        none = not per_day[day] and SOME.search(words) and not NONE.search(words)
        if none or (said and not said & right):
            return f"{'today' if day == today else _when(day, today)} has {per_day[day] or 'nothing'} on the list"
    return ""


NO_DATE = re.compile(r"\b(?:no date|without a date|undated|ohne datum|kein datum)\b|(?:دون|بلا|بدون) تاريخ")
MORE = re.compile(
    r"\b(?:more|further|others?|another|additional|rest|remaining|after|afterwards|later|then|followed|weitere\w*|"
    r"andere\w*|ubrige\w*|restliche\w*|danach|spater|dann|folgen|gefolgt)\b|اخري|اضافيه|المتبقيه|الباقيه|بعد|ثم|لاحقا|يليها"
)
IN_ALL = re.compile(
    r"\b(?:in all|altogether|in total|total|overall|insgesamt|zusammen)\b|المجموع|اجمالي|مجموعه|مجموعها"
)
UNTIL = re.compile(r"\b(?:until|till|by|through|to|up to|before|bis|vor)\b|حتي|قبل|الي")


def _wrongly_counted(text: str, material: Material) -> str:
    """Says how many things there are in all, or how many are left after what was told, and it is another number.

    It reads like a person does: whoever hears "one tomorrow, and four more" takes the four as coming after that."""
    if not material.groups or material.texts:
        return ""
    sizes = {group.what: len(group.entries) for group in material.groups}
    late, undated, now = sizes.get("overdue", 0), sizes.get("undated", 0), sizes.get("today", 0)
    coming, today = sizes.get("next", 0), material.now.date()
    per_day, told, last = count_days(material), set[date](), set[date]()
    known = {
        int(one) for group in material.groups for one in re.findall(r"\d+", " ".join(x.details for x in group.entries))
    }
    for clause in re.split(rf"[.!?؟]\s|\n|{CLAUSES.pattern}", text):
        words, bare = plain(clause), MARK.sub(" ◆ ", clause)
        days = {day for day in _days_in(clause, material) if day >= today}
        rest = plain(_without_times(bare, material))
        said = {
            COUNTS.get(word) or int(word) for word in re.findall(r"\w+", rest) if word in COUNTS or word.isdecimal()
        } - known
        if JUST_ONE.search(words) or re.search(r"\b(?:one more|another)\b", words):
            said.add(1)
        before, told = told, told | days
        if not said or LATE.search(words) or DONE.search(words) or NO_DATE.search(words):
            last = days or last
            continue
        if len(days) == 1 and not ELSEWHERE.search(words):
            last = days
            continue  # what one day has is looked at elsewhere

        def left(seen: set[date]) -> set[int]:
            after = sum(count for day, count in per_day.items() if day > today and day not in seen)
            return {after} if today in seen or not now else {after, after + now}

        everything = {now + coming, now + coming + late, now + coming + late + undated}
        if IN_ALL.search(words):
            right = everything
        elif MORE.search(words):
            right = left(told) | (left(before) if UNTIL.search(words) else set())
        else:  # "Friday, with three things, is the fullest"
            right = everything | {now + late} | {per_day[day] for day in last if len(last) == 1}
            right |= left(told) if before or not now else set()
            if len(days) > 1:
                right |= {sum(per_day[day] for day in days)}
        last = days or last
        if not said & right:
            if MORE.search(words) or before - {today}:
                return (
                    f"after what you told before, {max(left(told)) if today not in told else min(left(told))} are left"
                )
            return f"there are {now + coming} on the list from today on, {now} of them today and {coming} after that"
    return ""


def _wrongly_sure(bare: str, material: Material) -> str:
    """Says that there is nothing, or nothing more, when some of it couldn't be looked up."""
    if material.whole:
        return ""
    for part in re.split(r"[.!?؟;,،:\n]+", plain(bare)):
        if NOTHING_AT_ALL.search(part) or FREE_DAY.search(part):
            return "not everything could be looked up, so nobody knows whether there is nothing"
    return ""


def _wrongly_late(text: str, material: Material) -> str:
    """Says that something is overdue that isn't."""
    late = [group.what == "overdue" for group in material.groups for _ in group.entries]
    for sentence in re.split(r"(?<=[.!?؟;])\s+|\n+", text):
        named = [int(match[1]) for match in MARK.finditer(sentence)]
        if not LATE.search(plain(sentence)) or any(late[number - 1] for number in named):
            continue
        if named:
            return f"[{named[0]}] isn't overdue"
        if not any(late) and not NONE.search(plain(sentence)):
            return "nothing is overdue"
    return ""


DONE = re.compile(
    r"(?<!\bbe )(?<!\bbeen )(?<!\bget )(?<!\bgetting )"
    r"\b(?:done|finished|completed?|taken care of|erledigt|abgeschlossen|geschafft)\b"
    r"(?! werden)|انجز|اكتمل|منجز|انتهيت|تم "
)


LAST_WEEK = re.compile(r"\b(?:last week|letzten? woche|vorige woche)\b|الاسبوع الماضي")


def _wrongly_many(bare: str, source: str, material: Material) -> str:
    """Says how many are overdue, or since when, and it isn't so."""
    late = sum(len(group.entries) for group in material.groups if group.what == "overdue")
    if (week := LAST_WEEK.search(plain(bare))) and not LAST_WEEK.search(plain(source)):
        return f'"{week[0]}" stands nowhere in the results'
    right, today = {late}, material.now.date()
    if any(one.exact and one.first != today for one in dates.find(bare, today)):  # "two of them since yesterday"
        right |= set(Counter(one.day for group in material.groups if group.what == "overdue" for one in group.entries).values())  # fmt: skip  # noqa: E501
    for part in re.split(r"[.!?؟;,،:\n]+|\b(?:and|but|und|aber)\b| و", plain(_without_times(bare, material))):
        said = {COUNTS.get(word) or int(word) for word in part.split() if word in COUNTS or word.isdecimal()}
        if late and said and not said & right and LATE.search(part):
            return f"{late} on the list {'is' if late == 1 else 'are'} overdue"
    return ""


def _wrongly_done(text: str, material: Material) -> str:
    """Says that something is done that isn't."""
    done = [group.what == "done" for group in material.groups for _ in group.entries]
    for sentence in re.split(r"(?<=[.!?؟;])\s+|\n+", text):
        if done and not any(done) and DONE.search(plain(sentence)) and not NONE.search(plain(sentence)):
            return "nothing on the list is done yet"
    return ""


def told_again(bare: str, material: Material) -> str:
    """A title in other words. They can be wrong, and beside the title they are said twice."""
    said = {word[:5] for word in _telling(bare)} - {word[:5] for word in _telling(material.wish)}
    titles = [{word[:5] for word in _telling(title)} for title in material.numbered]
    for number, one in enumerate(titles, 1):
        words = {word for word in one if sum(word in other for other in titles) == 1}  # "lesson 1" and "lesson 2"
        if words and len(words & said) >= min(2, len(words)):
            return f"it says in its own words what [{number}] is about, but only [{number}] may stand there"
    return ""


def _translated(text: str, material: Material) -> str:
    """Arabic words about things that are written in Latin letters, or the other way round, without one real name.

    Small models translate wrongly ("call the designer" for the plumber), and nothing here could notice it."""
    titles = " ".join(material.numbered)
    if not titles or MARK.search(text) or HOW_MANY.search(plain(material.wish)):
        return ""
    if _is_arabic(titles) == _is_arabic(text):
        return ""
    if FULLEST.search(plain(text)) or SOME.search(plain(text)):
        return ""  # "three things", "the fullest day": that needs no name, and is checked by itself
    return "it says in its own words what is on the list. Name things only by their numbers, such as [1]"


def _is_arabic(text: str) -> bool:
    return len(re.findall(r"[\u0600-\u06ff]", text)) > len(re.findall(r"[A-Za-z\u00c0-\u024f]", text))


def _telling(text: str) -> set[str]:
    """The words that say what something is about."""
    usual = {plain(day) for day in (*dates.WEEKDAYS, "today", "tomorrow", "heute", "morgen", "اليوم")}
    return {word for word in re.findall(r"\w{4,}", plain(text)) if word not in usual and word not in COUNTS}


def as_text(groups: list[Group], texts: list[tuple[str, str]], missing: Iterable[str] = ()) -> str:
    """The list for a later question in the same chat."""
    lines = []
    for group in groups:
        lines.append(f"{GROUPS[group.what]}:")
        lines += [f"- {one.title}" + (f" ({one.day} {one.time})".replace(" )", ")") if one.day else "")
                  for one in group.entries]  # fmt: skip
    lines += [
        f"{where} couldn't be looked up, so what is due there now isn't known. An older list may be wrong."
        for where in missing
    ]
    return "\n".join([*lines, *(f"{where}: {json.dumps(text[:300], ensure_ascii=False)}" for where, text in texts)])
