"""Works out what words such as "next Thursday" mean. Models are bad at it, so they get told.

It knows English, German and Arabic. A word that names a weekday means the next one after today.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise
from typing import Any

from .words import plain

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")  # fmt: skip


@dataclass(frozen=True)
class Found:
    words: str
    first: date
    last: date  # the same, unless the words mean several days
    at: tuple[int, int]

    @property
    def exact(self) -> bool:
        return self.first == self.last


WEEKDAYS = {
    **{name: number for number, names in enumerate((
        "monday montag", "tuesday dienstag", "wednesday mittwoch", "thursday donnerstag", "friday freitag",
        "saturday samstag sonnabend", "sunday sonntag",
    )) for name in names.split()},
    # As [plain] writes them: without hamza, and with a plain h at the end.
    "اثنين": 0, "ثلاثاء": 1, "ثلاثا": 1, "اربعاء": 2, "اربعا": 2, "خميس": 3, "جمعه": 4, "سبت": 5, "احد": 6,
}  # fmt: skip
MONTH_NAMES = {
    **{name: number for number, names in enumerate((
        "january januar jan يناير كانون الثاني", "february februar feb فبراير شباط", "march marz mar مارس اذار",
        "april apr ابريل نيسان", "may mai مايو ايار", "june juni jun يونيو حزيران", "july juli jul يوليو تموز",
        "august aug اغسطس اب", "september sep sept سبتمبر ايلول", "october oktober oct okt اكتوبر",
        "november nov نوفمبر", "december dezember dec dez ديسمبر",
    ), 1) for name in names.split() if name not in ("كانون", "الثاني")},
    "تشرين الاول": 10, "تشرين الثاني": 11, "كانون الاول": 12, "كانون الثاني": 1,
}  # fmt: skip
NUMBERS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10,
    "einem": 1, "einer": 1, "ein": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "funf": 5, "sechs": 6, "sieben": 7,
    "zehn": 10, "ثلاثه": 3, "ثلاث": 3, "اربعه": 4, "اربع": 4, "خمسه": 5, "خمس": 5, "سته": 6, "سبعه": 7, "عشره": 10,
}  # fmt: skip

_number = "|".join(sorted(NUMBERS, key=len, reverse=True))
_count = rf"(\d{{1,3}}|{_number})"
_weekday = "|".join(name for name in WEEKDAYS if name.isascii())
_arabic_weekday = "|".join(name for name in WEEKDAYS if not name.isascii())
_month = "|".join(sorted(MONTH_NAMES, key=len, reverse=True))
B, E = r"(?<!\w)", r"(?!\w)"  # beginning and end of a word

Make = Callable[[re.Match[str], date], tuple[date, date] | date | None]


def _in(match: re.Match[str], today: date) -> date:
    count = NUMBERS.get(match[1]) or int(match[1])
    unit = match[2]
    if unit.startswith(("m", "شهر", "اشهر")):
        return _months_later(today, count)
    return today + timedelta(count * (7 if unit.startswith(("w", "اس")) else 1))


def _months_later(day: date, count: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + count, 12)
    for last in (day.day, 30, 29, 28):
        try:
            return date(year, month + 1, last)
        except ValueError:
            continue
    raise AssertionError("unreachable")


def _next(today: date, weekday: int) -> date:
    return today + timedelta((weekday - today.weekday() - 1) % 7 + 1)


def _last(today: date, weekday: int) -> date:
    return today - timedelta((today.weekday() - weekday - 1) % 7 + 1)


def _week(today: date, later: int, start: int = 0) -> tuple[date, date]:
    first = today - timedelta((today.weekday() - start) % 7) + timedelta(7 * later)
    return first, first + timedelta(6)


def _in_week(later: int) -> Make:
    return lambda match, today: _week(today, later)[0] + timedelta(WEEKDAYS[match[1]])


def _month_span(today: date, later: int) -> tuple[date, date]:
    first = _months_later(today.replace(day=1), later)
    return first, _months_later(first, 1) - timedelta(1)


def _weekend(today: date, later: int) -> tuple[date, date]:
    saturday = today - timedelta(1) if today.weekday() == 6 else today + timedelta(5 - today.weekday())
    return saturday + timedelta(7 * later), saturday + timedelta(7 * later + 1)


def _arabic_weekend(today: date, later: int) -> tuple[date, date]:
    """Friday and Saturday, as in most countries where Arabic is spoken."""
    friday = today - timedelta(1) if today.weekday() == 5 else today + timedelta((4 - today.weekday()) % 7)
    return friday + timedelta(7 * later), friday + timedelta(7 * later + 1)


def _between(today: date, one: int, other: int) -> tuple[date, date] | None:
    """ "From the 28th to the 3rd." """
    first = _coming(today, one)
    last = _coming(first, other) if first else None
    return (first, last) if first and last else None


def _in_a_month(today: date, month: int, one: str, other: str) -> tuple[date, date] | None:
    """ "January 1 to 10"."""
    first = _named(today, one, month, None)
    if first is None or int(other) <= int(one):
        return None
    try:
        return first, first.replace(day=int(other))
    except ValueError:
        return None


def _named(today: date, day: str, month: int, year: str | None) -> date | None:
    """That day this year, or next year once it is well past."""
    for candidate in [_year(year)] if year else [today.year, today.year + 1]:
        try:
            found = date(candidate, month, int(day))
        except ValueError:
            continue
        if year or found >= today - timedelta(60):
            return found
    return None


def _with_slash(today: date, one: int, other: int, year: str | None) -> date | None:
    """ "12/28" can only be one day. "5/6" is two, depending on who writes it, so nobody guesses."""
    if (one > 12) == (other > 12):
        return None
    return _named(today, str(max(one, other)), min(one, other), year)


def _coming(today: date, day: int) -> date | None:
    """The next day with this number."""
    for later in range(4):
        month = _months_later(today.replace(day=1), later)
        try:
            found = month.replace(day=day)
        except ValueError:
            continue
        if found >= today:
            return found
    return None


def _year(text: str) -> int:
    return int(text) + 2000 if len(text) == 2 else int(text)


def _month_name(name: str) -> int:
    return MONTH_NAMES[re.sub(r"\s+", " ", name)]


def _fixed(days: int) -> Make:
    return lambda _, today: today + timedelta(days)


# The first rule that fits wins, and what it took is not looked at again.
RULES: list[tuple[str, Make]] = [
    (rf"{B}(?:from\s+|between\s+)?({_month})\s+(\d{{1,2}})(?:st|nd|rd|th)?\s*(?:to|until|till|through|and|[-–])\s*(?:the\s+)?"
     rf"(\d{{1,2}})(?:st|nd|rd|th)?{E}(?!\s+(?:{_month})|:)",
     lambda m, today: _in_a_month(today, _month_name(m[1]), m[2], m[3])),
    (rf"{B}(?:من\s+|vom\s+|from\s+)?(\d{{1,2}})\.?\s*(?:to|until|bis|الي|حتي|[-–])\s*(\d{{1,2}})\.?\s+({_month}){E}",
     lambda m, today: _in_a_month(today, _month_name(m[3]), m[1], m[2])),
    (rf"{B}(?:between|zwischen|بين)\s+(?:the\s+|dem\s+)?(\d{{1,2}})(?:st|nd|rd|th|\.)?\s+(?:and\s+|und\s+|و\s*)(?:the\s+|dem\s+)?"
     rf"(\d{{1,2}})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?({_month}){E}",
     lambda m, today: _in_a_month(today, _month_name(m[3]), m[1], m[2])),
    (rf"{B}(\d{{4}})-(\d{{1,2}})-(\d{{1,2}})(?!\d)", lambda m, today: _named(today, m[3], int(m[2]), m[1])),
    (rf"{B}(\d{{1,2}})\.(\d{{1,2}})\.(\d{{4}}|\d\d)?(?!\d)", lambda m, today: _named(today, m[1], int(m[2]), m[3])),
    (rf"{B}(\d{{1,2}})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?({_month}){E}(?:,?\s+(\d{{4}}))?",
     lambda m, today: _named(today, m[1], _month_name(m[2]), m[3])),
    (rf"{B}({_month})\s+(?:the\s+)?(\d{{1,2}})(?:st|nd|rd|th)?{E}(?:,?\s+(\d{{4}}))?",
     lambda m, today: _named(today, m[2], _month_name(m[1]), m[3])),
    (rf"{B}(?:between|from)\s+the\s+(\d{{1,2}})(?:st|nd|rd|th)\s+(?:and|to|until|till|through)\s+(?:the\s+)?"
     rf"(\d{{1,2}})(?:st|nd|rd|th){E}", lambda m, today: _between(today, int(m[1]), int(m[2]))),
    (rf"{B}(?:on|by|until|till|before|for)\s+the\s+(\d{{1,2}})(?:st|nd|rd|th){E}",
     lambda m, today: _coming(today, int(m[1]))),
    # "on the 28th and the 31st", but not "and the 3rd chapter"
    (rf"(?<=\d(?:st|nd|rd|th))(?:,?\s+(?:and|or)|,)\s+(?:on\s+)?the\s+(\d{{1,2}})(?:st|nd|rd|th)"
     rf"(?=\s*(?:$|[.,;:!?)]|(?:and|or|please|together|in\s+all|in\s+total){E}))",
     lambda m, today: _coming(today, int(m[1]))),
    (rf"{B}(?:am|bis zum)\s+(\d{{1,2}})\.(?!\d)", lambda m, today: _coming(today, int(m[1]))),
    (rf"{B}(?:on|by|until|till|before|for|due|from|since|am|bis|vom|يوم|في|قبل|حتي)\s+(\d{{1,2}})/(\d{{1,2}})"
     r"(?:/(\d{4}|\d\d))?(?![\d/])", lambda m, today: _with_slash(today, int(m[1]), int(m[2]), m[3])),
    # The days that are the same each year, and known by a name
    (rf"{B}(?:(?:the\s+)?end of (?:the|this) year|(?:the\s+)?year[' ]?s end|jahresende|ende (?:des|dieses) jahres|"
     rf"نهايه (?:السنه|العام|هذه السنه|هذا العام)){E}", lambda _, today: _named(today, "31", 12, None)),
    (rf"{B}(?:christmas eve|heilig(?:er |en )?abend){E}", lambda _, today: _named(today, "24", 12, None)),
    (rf"{B}(?:new year(?:[' ]?s)? eve|silvester){E}", lambda _, today: _named(today, "31", 12, None)),
    (rf"{B}(?:the\s+)?(?:new year(?:[' ]?s)?(?: day)?|neujahr|راس السنه){E}",
     lambda _, today: _named(today, "1", 1, None)),
    (rf"{B}(?:boxing day){E}", lambda _, today: _named(today, "26", 12, None)),
    (rf"{B}(?:(?:christmas|xmas)(?: day)?|weihnachten|الكريسماس|كريسماس){E}",
     lambda _, today: _named(today, "25", 12, None)),
    # English
    (rf"{B}(?:the\s+)?day after tomorrow{E}", _fixed(2)),
    (rf"{B}(?:tomorrow|tmrw|tmr){E}", _fixed(1)),
    (rf"{B}(?:today|tonight|this (?:morning|afternoon|evening)){E}", _fixed(0)),
    (rf"{B}(?:the\s+)?day before yesterday{E}", _fixed(-2)),
    (rf"{B}(?:yesterday|last night){E}", _fixed(-1)),
    (rf"{B}(?:in|within)\s+{_count}\s+(day|week|month)s?{E}", _in),
    (rf"{B}{_count}\s+(day|week|month)s?\s+from\s+(?:now|today){E}", _in),
    (rf"{B}({_weekday})\s+(?:of\s+)?next\s+week{E}", _in_week(1)),
    (rf"{B}next\s+week(?:\s+on)?\s+({_weekday}){E}", _in_week(1)),
    (rf"{B}(?:a\s+week\s+(?:from|on)\s+({_weekday})|({_weekday})\s+week){E}",
     lambda m, today: _next(today, WEEKDAYS[m[1] or m[2]]) + timedelta(7)),
    (rf"{B}last\s+({_weekday}){E}", lambda m, today: _last(today, WEEKDAYS[m[1]])),
    (rf"{B}this\s+week{E}", lambda _, today: _week(today, 0)),
    (rf"{B}next\s+week{E}", lambda _, today: _week(today, 1)),
    (rf"{B}last\s+week{E}", lambda _, today: _week(today, -1)),
    (rf"{B}(?:this|the|at the)\s+weekend{E}", lambda _, today: _weekend(today, 0)),
    (rf"{B}next\s+weekend{E}", lambda _, today: _weekend(today, 1)),
    (rf"{B}(?:this|end of (?:the|this))\s+month{E}", lambda _, today: _month_span(today, 0)),
    (rf"{B}next\s+month{E}", lambda _, today: _month_span(today, 1)),
    # German
    (rf"{B}ubermorgen{E}", _fixed(2)),
    (rf"{B}(?:morgen\s+(?:fruh|vormittag|mittag|nachmittag|abend)|(?<!guten )(?<!heute )(?<!jeden )(?<!am )morgen){E}",
     _fixed(1)),
    (rf"{B}heute(?:\s+(?:morgen|abend|nacht|nachmittag|mittag|vormittag))?{E}", _fixed(0)),
    (rf"{B}vorgestern{E}", _fixed(-2)),
    (rf"{B}gestern{E}", _fixed(-1)),
    (rf"{B}in\s+{_count}\s+(?:(tag|woche|monat)(?:en|n|e)?){E}",
     lambda m, today: _months_later(today, NUMBERS.get(m[1]) or int(m[1])) if m[2] == "monat" else _in(m, today)),
    (rf"{B}nachste(?:n|r)?\s+woche(?:\s+am)?\s+({_weekday}){E}", _in_week(1)),
    (rf"{B}({_weekday})\s+(?:in\s+der\s+)?nachste(?:n|r)?\s+woche{E}", _in_week(1)),
    (rf"{B}letzte(?:n|r)?\s+({_weekday}){E}", lambda m, today: _last(today, WEEKDAYS[m[1]])),
    (rf"{B}diese(?:r)?\s+woche{E}", lambda _, today: _week(today, 0)),
    (rf"{B}nachste(?:n|r)?\s+woche{E}", lambda _, today: _week(today, 1)),
    (rf"{B}letzte(?:n|r)?\s+woche{E}", lambda _, today: _week(today, -1)),
    (rf"{B}(?:am|dieses|dem)\s+wochenende{E}", lambda _, today: _weekend(today, 0)),
    (rf"{B}nachstes\s+wochenende{E}", lambda _, today: _weekend(today, 1)),
    (rf"{B}diese(?:n|m|r)\s+monat{E}", lambda _, today: _month_span(today, 0)),
    (rf"{B}nachste(?:n|r)\s+monat{E}", lambda _, today: _month_span(today, 1)),
    (rf"{B}(?:(?:on|by|this|next|coming|until|till|am|an|bis|kommende[nr]?|nachste[nr]?|diese[nr]?)\s+)*({_weekday}){E}",
     lambda m, today: _next(today, WEEKDAYS[m[1]])),
    # Arabic, also as it is spoken
    (rf"{B}(?:بعد|عقب)\s+(?:غد|غدا|بكره|بكرا|باجر|باچر){E}", _fixed(2)),
    (rf"{B}(?:[بل]?|لل)(?:غدا|غد|بكره|بكرا|باجر|باچر){E}", _fixed(1)),
    (rf"{B}(?:اليوم|لليوم|الليله|هاليوم|النهارده){E}", _fixed(0)),
    (rf"{B}(?:اول|قبل)\s+(?:امس|امبارح|البارحه){E}", _fixed(-2)),
    (rf"{B}(?:امس|البارحه|امبارح){E}", _fixed(-1)),
    (rf"{B}(?:بعد|خلال)\s+يومين{E}", _fixed(2)),
    (rf"{B}(?:بعد|خلال)\s+اسبوعين{E}", _fixed(14)),
    (rf"{B}(?:بعد|خلال)\s+(?:يوم){E}", _fixed(1)),
    (rf"{B}(?:بعد|خلال)\s+(?:اسبوع){E}", _fixed(7)),
    (rf"{B}(?:بعد|خلال)\s+(?:شهر){E}", lambda _, today: _months_later(today, 1)),
    (rf"{B}(?:بعد|خلال)\s+{_count}\s+(يوم|ايام|اسبوع|اسابيع|شهر|اشهر){E}", _in),
    (rf"{B}نهايه\s+(?:هذا\s+)?الاسبوع\s+(?:القادم|المقبل|الجاي){E}", lambda _, today: _arabic_weekend(today, 1)),
    (rf"{B}(?:نهايه\s+(?:هذا\s+)?الاسبوع|الويكند|الويك\s?اند){E}", lambda _, today: _arabic_weekend(today, 0)),
    (rf"{B}(?:هذا|هذ|ها)\s*(?:الاسبوع|لاسبوع){E}", lambda _, today: _week(today, 0, 6)),
    (rf"{B}الاسبوع\s+(?:القادم|المقبل|الجاي|الجاى){E}", lambda _, today: _week(today, 1, 6)),
    (rf"{B}الاسبوع\s+(?:الماضي|الفايت){E}", lambda _, today: _week(today, -1, 6)),
    (rf"{B}(?:هذا\s+)?الشهر\s+(?:القادم|المقبل|الجاي){E}", lambda _, today: _month_span(today, 1)),
    (rf"{B}هذا\s+الشهر{E}|{B}نهايه\s+(?:هذا\s+)?الشهر{E}", lambda _, today: _month_span(today, 0)),
    (rf"{B}(?:(?:يوم|نهار|ليله)\s+)?ال({_arabic_weekday})\s+(?:الماضي|الفايت){E}",
     lambda m, today: _last(today, WEEKDAYS[m[1]])),
    (rf"{B}(?:يوم|نهار)\s+(\d{{1,2}}){E}(?!\s*[:.,]?\d)", lambda m, today: _coming(today, int(m[1]))),
    (rf"{B}[بو]?(?:(?:يوم|نهار|ليله)\s+ال?|ال|لل)({_arabic_weekday})(?:\s+(?:القادم|المقبل|الجاي))?{E}",
     lambda m, today: _next(today, WEEKDAYS[m[1]])),
]  # fmt: skip
COMPILED = [(re.compile(pattern), make) for pattern, make in RULES]


TO = re.compile(r"\s*(?:[-–—]|(?:up )?to\b|till?\b|until\b|through\b|thru\b|bis\b|الي\b|حتي\b)")
BETWEEN = re.compile(r"\b(?:between|zwischen)(?: (?:the|dem|den))?\s*$|(?:^|\s)بين(?: يوم)?\s*$")
AND = re.compile(r"\s*(?:(?:and|und)\b|و)")
EVERY_WEEK = re.compile(
    r"\b(?:every|each|weekly|weeks|plan|schedule|routine|menu|timetable|jede\w*|wochentlich\w*|wochen|\w*plan)\b|"
    r"\bكل\b|اسبوعي|اسابيع|خطه|جدول"
)


def find(text: str, today: date) -> list[Found]:
    """Every date that a text names, in the order it names them."""
    low, places = _even(text[:20_000])
    taken: list[tuple[int, int]] = []
    found: list[Found] = []
    for pattern, make in COMPILED:
        for match in pattern.finditer(low):
            start, end = match.span()
            if any(start < other_end and other_start < end for other_start, other_end in taken):
                continue
            try:
                made = make(match, today)
            except (ValueError, OverflowError):
                continue
            if made is None:
                continue
            first, last = made if isinstance(made, tuple) else (made, made)
            taken.append((start, end))
            at = places[start], places[end - 1] + 1
            found.append(Found(" ".join(text[at[0] : at[1]].split()), first, last, at))
    found.sort(key=lambda one: one.at)
    for number, (one, other) in enumerate(pairwise(found)):
        behind = timedelta(7) if _goes_on(text, one, other) and other.first < one.first else timedelta(0)
        found[number + 1] = replace(other, first=other.first + behind, last=other.last + behind)
    return found


def joined(text: str, one: Found, other: Found) -> bool:
    """Whether one day is where something begins, and the other where it ends."""
    behind = text[one.at[1] : other.at[1]]
    if BETWEEN.search(plain(text[: one.at[0]])) and AND.match(plain(behind)):
        return True
    return TO.match(plain(behind).strip() if re.match(r"\s*\w", behind) else behind) is not None


def _goes_on(text: str, one: Found, other: Found) -> bool:
    """ "Monday to Friday": the Friday after that Monday, also on a Wednesday."""
    both = one.exact and other.exact and abs((other.first - one.first).days) < 7
    return both and joined(text, one, other)


def span(wish: str, today: date) -> tuple[date, date] | None:
    """The days from one to another: "Monday to Friday next week", "between the 28th and the 31st"."""
    found = find(wish, today)
    ends = [one for one in found if one.exact]
    if len(ends) != 2 or not joined(wish, *ends) or not today <= ends[1].first >= ends[0].first:
        return None
    around = [one for one in found if not one.exact]  # "next week, from Monday to Friday"
    if any(one.last < ends[0].first or one.first > ends[1].first for one in around):
        return None
    return max(today, ends[0].first), ends[1].first


def without(text: str, today: date) -> str:
    """The text without the dates in it."""
    for one in reversed(find(text, today)):
        text = f"{text[: one.at[0]]} {text[one.at[1] :]}"
    return text


# Words that say for how many days a message is meant.
NEXT_DAY = re.compile(r"\b(?:tomorrow|(?<!guten )(?<!heute )(?<!jeden )(?<!am )morgen)\b|غدا")
DAYS_ON = re.compile(
    r"\b(?:(?<!last )(?<!past )week|weekend|which day|what day|(?:next|coming|following) (?:few |\w+ )?days|"
    r"mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|(?<!letzte )(?<!letzten )woche|wochenende|"
    r"welcher tag|nachsten tage|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b|"
    r"اسبوع(?! الماضي)|اي يوم|الايام القادمه"
)
SPAN = re.compile(
    r"\b(?:today|tonight|heute|this (?:morning|afternoon|evening)|yesterday|gestern|(?:last|past) \w+|letzten?)\b|"
    r"اليوم|الليله|امس|الماضي"
)
THIS_MONTH = re.compile(r"\b(?:(?:this|the|of the) month|(?:diesen|diesem|dieser) monats?)\b|(?:هذا|نهايه) (?:ال)?شهر")
NEXT_MONTH = re.compile(r"\b(?:(?:next|coming|following) month|nachsten? monats?)\b|الشهر (?:القادم|المقبل)")
MOST_DAYS = 366  # for somebody who names a day that is far away
UNTIL = re.compile(  # in front of a day, or at the start of its words
    r"(?:\b(before|vor)|\b(?:by|until|till|up to|bis))(?: (?:the|dem|den|zum|zu|zur))?"
    r"( end(?:e)?(?: (?:of|des|der|von))?(?: the)?)?|(?:^|\s)(?:(قبل)|حتي|لغايه)(?: يوم)?( نهايه)?"
)
END_OF = re.compile(r"\b(?:end of|year s end|ende|jahresende)\b|نهايه")


def limit(wish: str, today: date) -> int | None:
    """For how many days "How many are left before Monday?" is meant: until Sunday, and not a day longer.

    None when a wish isn't only about what comes up to one day."""
    found = find(wish, today)
    if len(found) != 1:
        return None
    one, asks = found[0], plain(without(wish, today))
    if any(about.search(asks) for about in (NEXT_DAY, DAYS_ON, THIS_MONTH, NEXT_MONTH, SPAN)):
        return None
    front = [*re.finditer(rf"(?:{UNTIL.pattern})\s*$", plain(wish[: one.at[0]])), *UNTIL.finditer(plain(one.words))]
    if not front or (front[0].string == plain(one.words) and front[0].start() > 1):
        return None
    before = front[0][1] or front[0][3]
    whole = front[0][2] or front[0][4] or END_OF.search(plain(one.words))
    last = one.first - timedelta(1) if before and not whole else one.last
    return min((last - today).days, MOST_DAYS) if last >= today else None


IN_A_MONTH = re.compile(
    rf"{B}(?:(in|during|within|for|of|list|show|im|"
    rf"في|خلال|شهر|في شهر)|(before|by|until|till|vor|bis|قبل|حتي)(?: شهر)?) "
    rf"({'|'.join(name for name in MONTH_NAMES if len(name) > 2 and name != 'mar')})(?: (\d{{4}}))?{E}(?! \d)"
)


def months(wish: str, today: date) -> list[Found]:
    """The months that a wish about what is due names: "in January", or the days until then for "before January".

    Only for such wishes: "I was in Rome in May" is about the past."""
    low, places = _even(wish)
    taken = [one.at for one in find(wish, today)]  # "the 5th of January" is a day
    named = []
    for one in IN_A_MONTH.finditer(low):
        at = places[one.start()], places[one.end() - 1] + 1
        if any(at[0] < end and start < at[1] for start, end in taken):
            continue
        number = MONTH_NAMES[one[3]]
        year = int(one[4]) if one[4] else today.year + (number < today.month)
        first = date(year, number, 1)
        last = _months_later(first, 1) - timedelta(1)
        if one[2] and first > today:
            named.append(Found(wish[at[0] : at[1]], today, first - timedelta(1), at))
        elif last >= today:
            named.append(Found(wish[at[0] : at[1]], max(first, today), last, at))
    return named


def month(wish: str, today: date) -> tuple[date, date] | None:
    """The month, when a wish names only that."""
    named = months(wish, today)
    return (named[0].first, named[0].last) if len(named) == 1 and not find(wish, today) else None


def _even(text: str) -> tuple[str, list[int]]:
    """The text as [plain] writes it, and where each letter stood before."""
    letters, places = [], []
    for place, letter in enumerate(text):
        for made in plain(letter)[1:]:
            letters.append("'" if letter == "’" else made)
            places.append(place)
    return "".join(letters), places


def named(day: date) -> str:
    return f"{DAYS[day.weekday()]}, {day.day} {MONTHS[day.month - 1]} {day.year}"


SOON = re.compile(
    r"\b(?:now|in\s+(?:a|an|one|half an|\d+)\s+(?:minute|hour)s?|(?:minutes?|hours?)\s+from\s+now|jetzt|gleich|"
    r"in\s+(?:einer|\d+|einer halben)\s+(?:minute|stunde)n?)\b|الان|هسه|"
    r"(?:بعد|خلال)\s+(?:\S+\s+)?(?:ساعه|ساعتين|ساعات|دقيقه|دقايق|دقيقتين)"
)


def note(text: str, when: datetime) -> str:
    """What the model is told along with a message. Empty when the message names no date."""
    found: dict[str, str] = {}
    named = find(text, when.date())
    if EVERY_WEEK.search(plain(text[:20_000])):  # "write a plan for four weeks, Monday to Sunday" means no dates
        pairs = [pair for pair in pairwise(named) if _goes_on(text, *pair)]
        named = [one for one in named if not any(one in pair for pair in pairs)]
    for one in named:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", one.words):
            continue
        meant = f"{one.first} ({DAYS[one.first.weekday()]})"
        if not one.exact:
            meant += f" to {one.last} ({DAYS[one.last.weekday()]})"
        found.setdefault(one.words, meant)
    parts = [f'"{words}" is {meant}' for words, meant in list(found.items())[:8]]
    if SOON.search(_even(text[:20_000])[0]):
        parts.append(f"it was {when:%H:%M} when this was written")
    return f"[Worked out by the app: {'; '.join(parts)}]" if parts else ""


def weekdays(text: str, today: date) -> str:
    """The days of the week for the dates in a result. Models get them wrong when they have to count."""
    found: dict[date, str] = {}
    for match in ISO.finditer(text):
        try:
            day = date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            continue
        near = {0: "today, ", 1: "tomorrow, ", -1: "yesterday, "}.get((day - today).days, "")
        found.setdefault(day, f"{day} is {near}{DAYS[day.weekday()]}")
        if len(found) == 14:
            break
    return f"[Worked out by the app: {'; '.join(found[day] for day in sorted(found))}]" if found else ""


# --- dates in what a model wants to send

ISO = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
DATE_NAME = re.compile(
    r"(?:^|_|\b)(?:date|day|due|deadline|when|start|end|from|until|till|since|before|after)(?:$|_|\b)", re.I
)


def _texts(value: Any, about: Any, name: str = "") -> Iterator[tuple[str, str, Any]]:
    if isinstance(value, str):
        yield name, value, about
    elif isinstance(value, dict):
        inside = about.get("properties") if isinstance(about, dict) else None
        for key, one in value.items():
            yield from _texts(one, (inside or {}).get(key) if isinstance(inside, dict) else None, key)
    elif isinstance(value, list):
        for one in value:
            yield from _texts(one, about.get("items") if isinstance(about, dict) else None, name)


def is_date(name: str, about: Any) -> bool:
    if isinstance(about, dict):
        if about.get("format") in ("date", "date-time"):
            return True
        if "YYYY" in str(about.get("description", "")).upper():
            return True
    return bool(DATE_NAME.search(re.sub(r"([a-z])([A-Z])", r"\1_\2", name)))


def put_right(value: Any, about: Any, today: date, name: str = "") -> Any:
    """Turns "tomorrow" into a date, where a date belongs."""
    if isinstance(value, dict):
        inside = about.get("properties") if isinstance(about, dict) else None
        inside = inside if isinstance(inside, dict) else {}
        return {key: put_right(one, inside.get(key), today, key) for key, one in value.items()}
    if isinstance(value, list):
        return [put_right(one, about.get("items") if isinstance(about, dict) else None, today, name) for one in value]
    if not isinstance(value, str) or ISO.search(value) or not is_date(name, about):
        return value
    found = find(value, today)
    whole = len(found) == 1 and found[0].exact and found[0].at == (0, len(value.strip()))
    return found[0].first.isoformat() if whole else value


def in_values(values: dict[str, Any], schema: dict[str, Any]) -> set[date]:
    """The dates a model wants to send, as far as they stand where a date belongs."""
    found = set()
    for name, text, about in _texts(values, schema):
        if is_date(name, about):
            for match in ISO.finditer(text):
                try:
                    found.add(date(int(match[1]), int(match[2]), int(match[3])))
                except ValueError:
                    continue
    return found
