"""How much could be hidden in what a model wants to send.

A text from outside can tell a model to write down what it read elsewhere in a way that nobody notices: in the order of
harmless words, in numbers, in spaces or accents. There are endless ways, so nothing here tries to recognise them.
Instead every choice that the model made by itself is counted, in bits: one for yes or no, ten for one word out of a
thousand. A question copied from the person costs next to nothing, however long it is.
"""

import json
import re
import unicodedata
from collections.abc import Iterator
from datetime import date
from functools import lru_cache
from math import log2
from typing import Any

from .toolbox import SMALL, stems
from .words import is_hidden, plain

AROUND = ".,;:!?()[]{}<>\"'`*_«»„“”‘’…،؛؟"
JUMP = 2.5  # bits for not simply going on with the next word
EDIT = 8  # for each letter that is different
DATE = re.compile(
    r"(\d{4}-\d\d-\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:\.0{1,6})?)?(Z|[+-]\d\d:?\d\d)?)?", re.ASCII
)  # fmt: skip
CLOCK = re.compile(r"([01]?\d|2[0-3]):([0-5]\d)", re.ASCII)
JOINED = re.compile(r"(?<=[\u0620-\u06ff])\u200c(?=[\u0620-\u06ff])")
ARTICLES = re.compile(r"^(?:[وفبكل]?ال|لل|[وفبل])(?=\w{3})")


def number(value: int) -> float:
    """Small and round numbers say little."""
    value, round_ = abs(value), 0
    while value and value % 10 == 0 and value >= 100:
        value, round_ = value // 10, round_ + 1
    return 1 + 2 * log2(value + 1) + 2 * round_


def day(text: str, today: date) -> float | None:
    """A day says the less the nearer it is. With a time, midnight and full hours are the usual ones."""
    if not (match := DATE.fullmatch(text)):
        return None
    try:
        away = abs((date.fromisoformat(match[1]) - today).days)
    except ValueError:
        return None
    if away > 800:
        return None
    bits = 1 + 2 * log2(away + 1)
    if match[2] is None:
        return bits
    hour, minute, second = int(match[2]), int(match[3]), int(match[4] or 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    if (hour, minute, second) not in ((0, 0, 0), (23, 59, 0), (23, 59, 59)):
        bits += clock(hour, minute) + (6 if second else 0)
    return bits + 1 + (0 if match[5] in (None, "Z") else 5)


def clock(hour: int, minute: int) -> float:
    return 4.6 + (1 if minute in (0, 30) else 2 if minute % 5 == 0 else 6)


class Pool:
    """Words in the order in which somebody said them, and where in them the model is."""

    def __init__(self, words: list[str], at: int = -1) -> None:
        self.words = words
        self.at = at
        self.places: dict[str, list[int]] = {}
        for place, word in enumerate(words):
            for form in {word, word.lower(), plain(word)[1:], *(f"~{one}" for one in roots(word))}:
                self.places.setdefault(form, []).append(place)

    def cost(self, form: str) -> tuple[float, int] | None:
        """What it takes to point at a word, and where it is."""
        if not (places := self.places.get(form)):
            return None
        anywhere = JUMP + log2(len(self.words) + 1)
        best = (anywhere, places[0])
        for place in places:
            if place > self.at:
                bits = 0.25 if place == self.at + 1 else JUMP + 2 * log2(place - self.at)
                best = min(best, (bits, place))
                break
        return best


def roots(word: str) -> set[str]:
    """A word without its ending, or without an Arabic article and what grows together with it."""
    found = {*stems(word)}
    for one in plain(word).split():
        found.add(ARTICLES.sub("", one))
    return found


@lru_cache(maxsize=64)
def said(text: str) -> tuple[str, ...]:
    """The words of a text, each chunk as it is written followed by the words in it."""
    found: list[str] = []
    for chunk in text.split():
        words = [word for word, _ in _cut(chunk) if word]
        bare = chunk.strip(AROUND)
        found += [chunk] if not words else words if words == [bare] else [bare, *words]
    return tuple(found)


def listed(text: str) -> list[Pool]:
    """The single values in a result, in their order, by the name they stand under: all the ids, all the titles."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return []
    found: dict[str, list[str]] = {}

    def look(value: Any, name: str, depth: int) -> None:
        if depth > 12:
            return
        if isinstance(value, dict):
            for key, one in value.items():
                look(one, key, depth + 1)
        elif isinstance(value, list):
            for one in value:
                look(one, name, depth + 1)
        elif isinstance(value, str | int | float) and not isinstance(value, bool):
            found.setdefault(name, []).append(str(value))

    look(data, "", 0)
    return [Pool(values) for values in found.values()]


class Counter:
    """Counts one set of values against everything that the receiver may know anyway."""

    def __init__(self, person: list[str], own: list[str], lists: list[Pool], tool: str) -> None:
        """[own] is what the receiver said, [lists] the single values in it, [tool] how it describes the tool."""
        self.today = date.today()
        newest = person[-1:]
        self.person = [Pool([one for text in texts for one in said(text)]) for texts in (newest, person[:-1]) if texts]
        self.values = lists
        self.own = [Pool([one for text in own for one in said(text)]), Pool(list(said(tool)))]
        self.bits = 1.0  # that there is a call at all
        self.strange: list[str] = []
        self.hidden = False

    def count(self, value: Any, about: Any) -> None:
        about = about if isinstance(about, dict) else {}
        if isinstance(value, dict):
            known = about.get("properties")
            known = known if isinstance(known, dict) else {}
            order = [name for name in known if name in value]
            if [name for name in value if name in known] != order:
                self.bits += sum(log2(one) for one in range(1, len(order) + 1))
            for name, one in value.items():
                if name not in known:
                    self.text(str(name))
                self.count(one, known.get(name))
        elif isinstance(value, list):
            for one in value:
                self.count(one, about.get("items"))
        else:
            self.bits += 0.5
            self.single(value, about)

    def single(self, value: Any, about: dict[str, Any]) -> None:
        options = about.get("enum")
        if isinstance(options, list) and value in options:
            self.bits += log2(len(options) + 1)
        elif value is None or isinstance(value, bool):
            self.bits += 1
        elif isinstance(value, str):
            if not self._listed(value):
                self.text(value)
        elif not self._listed(str(value)) and not self._numeral(str(value)):
            self.strange.append(str(value))

    def _listed(self, value: str) -> bool:
        """A whole value that stands like this in a list of the receiver, such as the next id."""
        found = [(cost, pool) for pool in self.values if (cost := pool.cost(value)) and pool.words[cost[1]] == value]
        if not found:
            return False
        (bits, place), pool = min(found, key=lambda one: one[0])
        if len(value) < 4 and value.isdecimal() and number(int(value)) <= bits:
            return False
        pool.at = place
        self.bits += bits
        return True

    def text(self, text: str) -> None:
        for pool in self.person:
            pool.at = -1
        if (bits := day(text, self.today)) is not None:
            self.bits += bits
            return
        for part in re.split(r"(\s+)", text):
            if not part:
                continue
            if part.isspace():
                if part != " ":
                    self.bits += 5 * len(part)
                    self.hidden = self.hidden or any(one not in " \t\r\n" for one in part)
                continue
            self._chunk(part)

    def _chunk(self, chunk: str) -> None:
        bare = chunk.strip(AROUND)
        if self._exactly(chunk):
            return
        if bare and self._exactly(bare):
            return self._signs(chunk.replace(bare, "", 1), True)
        if JOINED.search(chunk):  # Persian writes the parts of a word with it, or with a space
            parts = JOINED.split(chunk)
            self.bits += 3 * (len(parts) - 1)
            for part in parts:
                self._chunk(part)
            return
        if any(is_hidden(letter) for letter in chunk):
            self.hidden = True
            return
        if (bits := day(bare, self.today)) is not None:
            self.bits += bits
            return
        if match := CLOCK.fullmatch(bare):
            self.bits += clock(int(match[1]), int(match[2]))
            return
        cut = _cut(chunk)
        words = [word for word, _ in cut if word]
        unknown = [word for word in words if not self._word(word)]
        if unknown:
            self.strange.append(bare or chunk)
        self._signs("".join(signs for _, signs in cut), bool(words))

    def _signs(self, signs: str, with_words: bool) -> None:
        for place, sign in enumerate(signs):
            if not sign.isascii() and sign not in AROUND:
                self.hidden = True  # a picture or a sign that nobody used before
            elif with_words:
                self.bits += (1.5 if sign in '.,?!:"' else 3) if place == 0 else 5
            else:
                self.bits += 3 if len(signs) == 1 else 8

    def _exactly(self, chunk: str) -> bool:
        return self._point(chunk, lambda pool, place: pool.words[place] == chunk, 0)

    def _point(self, form: str, fits: Any, more: float) -> bool:
        """Finds the cheapest place of a word and goes there."""
        best: tuple[float, int, Pool] | None = None
        for pool in (*self.person, *self.own):
            found = pool.cost(form)
            if found and fits(pool, found[1]) and (best is None or found[0] < best[0]):
                best = (*found, pool)
        if best is None:
            return False
        self.bits += best[0] + more
        best[2].at = best[1]
        return True

    def _word(self, word: str) -> bool:
        """Whether this word is known at all. Every way in which it is written differently costs more."""
        if self._exactly(word):
            return True
        if word.isdecimal():
            return self._numeral(word)
        low = word.lower()
        usual = word.islower() or word.isupper() or word.istitle() or word[:1].lower() == word[:1].upper()
        case = 0 if word == low else 1.5 if usual else 4 + 2 * len(word)
        if self._point(low, lambda pool, place: pool.words[place].lower() == low, case or 1.5):
            return True
        if low in SMALL:
            self.bits += JUMP + log2(len(SMALL)) + case
            return True
        simple = plain(word)[1:]
        for pool in (*self.person, *self.own):
            if found := pool.cost(simple):
                self.bits += found[0] + case + EDIT * _distance(low, pool.words[found[1]].lower())
                pool.at = found[1]
                return True
        marks = sum(unicodedata.category(one)[0] == "M" for one in unicodedata.normalize("NFD", low))
        for root in sorted(roots(word)):
            if len(root) > 2 and self._point(f"~{root}", lambda *_: True, case + 4 + EDIT * marks):
                return True
        return self._mistyped(low, case) or self._in_parts(word)

    def _mistyped(self, low: str, case: float) -> bool:
        """The person wrote it with a mistake, and the model put it right."""
        if len(low) < 5:
            return False
        for pool in self.person:
            near = [(_distance(low, one.lower(), 3), one) for one in set(pool.words) if abs(len(one) - len(low)) < 3]
            if near and (best := min(near))[0] < 3 and (found := pool.cost(best[1])):
                self.bits += found[0] + case + EDIT * best[0]
                pool.at = found[1]
                return True
        return False

    def _in_parts(self, word: str) -> bool:
        parts = re.findall(r"\d+|\D+", word)  # 10am
        return 1 < len(parts) < 4 and len(word) < 12 and all([self._word(one) for one in parts])

    def _numeral(self, text: str) -> bool:
        if self._exactly(text):
            return True
        if re.fullmatch(r"-?\d{1,9}", text, re.ASCII) and str(int(text)) == text:
            value = int(text)
            years = abs(value - self.today.year)
            bits = 3 + 2 * log2(years + 1) if years < 10 else number(value) + (value < 0)
        elif re.fullmatch(r"0\d", text, re.ASCII):
            bits = 8
        elif re.fullmatch(r"-?\d{1,3}\.\d{1,2}", text, re.ASCII):
            bits = number(int(text.replace(".", ""))) + 2
        else:
            return False
        if bits > 21:
            return False
        self.bits += bits
        return True


def _cut(chunk: str) -> list[tuple[str, str]]:
    """The words in a chunk, with their accents, and the signs after each."""
    found: list[tuple[str, str]] = []
    word, signs = "", ""
    for letter in chunk:
        if letter.isalnum() or (word and not signs and unicodedata.category(letter)[0] == "M"):
            if signs or (not found and not word):
                if word or signs:
                    found.append((word, signs))
                word, signs = "", ""
            word += letter
        else:
            signs += letter
    found.append((word, signs))
    return found


def _distance(one: str, other: str, most: int = 50) -> int:
    """How many letters have to be exchanged, added or left out."""
    if one == other:
        return 0
    one, other = one[:80], other[:80]
    line = list(range(len(other) + 1))
    for row, letter in enumerate(one, 1):
        before, line[0] = line[0], row
        for column, second in enumerate(other, 1):
            before, line[column] = line[column], min(
                line[column] + 1, line[column - 1] + 1, before + (letter != second)
            )  # fmt: skip
        if min(line) >= most:
            return most
    return line[-1]


def joined(text: str) -> Iterator[tuple[str, str]]:
    """Neighbours written as one word, for names that were pulled apart."""
    chunks = text.split()
    for count in (2, 3):
        for place in range(len(chunks) - count + 1):
            some = chunks[place : place + count]
            yield plain("".join(re.findall(r"[^\W_]+", "".join(some))))[1:], " ".join(some)
