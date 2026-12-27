"""Compares words the way a person reads them: capitals, accents and Arabic vowel signs make no difference."""

import re
import unicodedata
from functools import lru_cache

MARKS = "\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640\u200c-\u200f\u202a-\u202e\u2066-\u2069"
SPACES = "\t\n\r\v\f\xa0()[]{}<>\"'`*_#~|«»“”„‘’،؛؟"


def _table() -> dict[int, str | None]:
    table: dict[int, str | None] = {}
    for code in (*range(0x41, 0x250), *range(0x370, 0x530), *range(0x1E00, 0x2000)):
        letter = chr(code)
        base = unicodedata.normalize("NFD", letter)[0].lower()
        if base != letter and len(base) == 1:
            table[code] = base
    # Arabic is often written without these differences, and Persian keyboards have letters of their own.
    table |= dict.fromkeys(map(ord, "أإآٱ"), "ا")
    table |= {ord("ى"): "ي", ord("ی"): "ي", ord("ئ"): "ي", ord("ؤ"): "و", ord("ة"): "ه", ord("ک"): "ك"}
    table |= {ord("٠") + number: str(number) for number in range(10)}
    table |= {ord("۰") + number: str(number) for number in range(10)}
    for code in range(0x300, 0x206A):
        if re.match(f"[{MARKS}]", chr(code)):
            table[code] = None
    table |= dict.fromkeys(map(ord, SPACES), " ")
    return table


TABLE = _table()
VARIANTS: dict[str, str] = {}
for _code, _base in TABLE.items():
    if _base and _base != " ":
        VARIANTS[_base] = VARIANTS.get(_base, "") + chr(_code)


def plain(text: str | None) -> str:
    """Only for comparing. It begins with a space, so that every word has one in front."""
    return " " + (text or "").translate(TABLE)


def wanted(query: str) -> list[str]:
    """The words of a search. An Arabic article at the front is no reason not to find a word."""
    found = []
    for word in plain(query).split():
        word = word.strip(".,:;!?…-+=/\\") or word
        if word.startswith("ال") and len(word) > 4:
            word = word[2:]
        if word not in found:
            found.append(word)
    return found[:12]


@lru_cache(maxsize=200)
def pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    """Finds the words in a text as it was written."""
    longest_first = sorted(words, key=len, reverse=True)
    return re.compile("|".join(_article(word) + "".join(map(_any_of, word)) for word in longest_first))


def _article(word: str) -> str:
    """In Arabic it is part of the word, so it is marked along with it."""
    return f"(?:(?<!\\w){_any_of('ا')}{_any_of('ل')})?" if "\u0621" <= word[0] <= "\u064a" else ""


def _any_of(letter: str) -> str:
    return f"[{re.escape(letter + VARIANTS.get(letter, ''))}][{MARKS}]*"


def pieces(text: str, words: list[str], around: int = 70) -> list[list[str | bool]]:
    """The place in [text] where the words are, cut into [text, whether it was searched for]."""
    if not words:
        return [[" ".join(text[: around * 2].split()), False]]
    search = pattern(tuple(words))
    hits = [hit.span() for hit in search.finditer(text, 0)][:400]
    if not hits:
        return [[" ".join(text[: around * 2].split()), False]]
    # Where the most different words are close together.
    best, most = hits[0][0], 0
    for start, _ in hits:
        near = {plain(text[a:b]) for a, b in hits if start <= a < start + around * 2}
        if len(near) > most:
            best, most = start, len(near)
    # A line on the page ends soon, and what was searched for has to be in it.
    begin, end = max(0, best - around // 3) if best > around // 2 else 0, min(len(text), best + around * 2)
    if begin and (space := text.find(" ", begin, best)) > 0:
        begin = space + 1
    if end < len(text) and (space := text.rfind(" ", best + around, end)) > 0:
        end = space
    cut: list[list[str | bool]] = [["…", False]] if begin else []
    at = begin
    for start, stop in hits:
        if start < at or stop > end:
            continue
        cut += [[text[at:start], False], [text[start:stop], True]]
        at = stop
    cut += [[text[at:end], False], ["…" if end < len(text) else "", False]]
    return [[re.sub(r"\s+", " ", str(one)), hit] for one, hit in cut if one]


def as_written(text: str, words: list[str], most: int = 20) -> list[str]:
    """The different spellings in which the words occur, so that a page can mark them."""
    found: list[str] = []
    for hit in pattern(tuple(words)).finditer(text):
        if hit.group() not in found:
            found.append(hit.group())
            if len(found) == most:
                break
    return found


def names_it(text: str, name: str) -> bool:
    """Whether a text speaks of something by its name: "my tasks" and "a task" of "Tasks"."""

    def bare(word: str) -> str:
        return word[2:] if word.startswith("ال") and len(word) > 4 else word.removesuffix("s")

    said = {bare(word) for word in re.findall(r"[^\W_]+", plain(text))}
    words = re.findall(r"[^\W_]+", plain(name))
    return any(bare(word) in said for word in words if len(word) > 3 or len(words) == 1)


def is_hidden(letter: str) -> bool:
    """Letters that nobody sees: formats, controls, and those that only change the one before them."""
    return unicodedata.category(letter) in ("Cf", "Cc", "Co", "Cn", "Cs") or "\ufe00" <= letter <= "\ufe0f" or (
        "\U000e0100" <= letter <= "\U000e01ef" or letter in "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0"
    )  # fmt: skip


def visible(text: str) -> str:
    """A name without letters that nobody sees, which could turn it round or hide something."""
    return " ".join("".join(letter for letter in text if letter.isspace() or not is_hidden(letter)).split())


# What a sentence is about, in English, German and Arabic. For text as [plain] writes it.
LATE = re.compile(
    r"\b(?:overdue|from before|past due|(?:was|were) due|should have been|left over|uberfallig|liegen geblieben|"
    r"liegengeblieben|verpasst)\b|متاخر|تاخر|فات موعد"
)
HOW_MANY = re.compile(r"\b(?:how many|how much|number of|count|wie viele?|anzahl)\b|\b[وف]?كم\b|عدد")
COUNTS = {
    **{word: number for number, words in enumerate((
        "two zwei اثنان اثنين", "three drei ثلاث ثلاثه", "four vier اربع اربعه", "five funf خمس خمسه",
        "six sechs ست سته", "seven sieben سبع سبعه", "eight acht ثمان ثمانيه", "nine neun تسع تسعه",
        "ten zehn عشر عشره", "eleven elf", "twelve zwolf",
    ), 2) for word in words.split()},
}  # fmt: skip
NONE = re.compile(r"\b(?:nothing|no|not|none|neither|without|weder|ohne|nicht|nichts|keine?|kein)\b|لا |ليس|لم |دون ")


ASKS_FOR_THEIR_DAY = re.compile(
    r"\b(?:overdue|due|my tasks?|to do list|to-do list|appointments?|my calendar|agenda|deadlines?|still open|busiest|"
    r"fullest|what (?:is|s|i have|do i have|have i)(?: got)?(?: still| left)?(?: on| open| planned| up| coming| there|"
    r" to do)? (?:today|tomorrow|this week|next week)|what comes|(?:coming|next|my) (?:week|day) looks|"
    r"how (?:is|does|will) my|(?:uber)?fallig|meine aufgaben|termine?|"
    r"was (?:steht|liegt|kommt|habe ich)\b.{0,30}\b(?:heute|morgen|woche)|wie (?:sieht|wird) (?:mein|meine|die)|"
    r"was (?:heute|morgen) .{0,20}(?:ansteht|anliegt|offen ist|kommt)|(?:kommende|nachste|meine) woche aussieht)\b|"
    r"مهامي|مهام اليوم|موعد|مواعيد|تقويم|متاخر|مطلوب|مستحق|ازدحام|كيف يبدو|ما بقي|ماذا (?:لدي|عندي)"
)


def is_about_their_day(wish: str) -> bool:
    """Whether the person wants to hear what is due. Only a lookup can answer that."""
    return ASKS_FOR_THEIR_DAY.search(plain(wish)) is not None
