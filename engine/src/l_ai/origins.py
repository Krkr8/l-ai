"""Where the words come from that a model wants to send to a connector.

A text from outside can talk a model into sending what it read in one place to another. So the words are compared with
what the person wrote: when they come from somewhere else, the person is asked first. The model has no say in this.
"""

import json
import re
import unicodedata
from collections.abc import Iterator
from datetime import date
from typing import Any

from .toolbox import SMALL, stems
from .words import is_hidden, plain

ASKED = re.compile(
    r"\b(?:search|google|look\s+(?:\w+\s+){0,3}up|lookup|web|internet|online|browse|such\w*|googl\w*|googel\w*|"
    r"recherch\w*|nachschau\w*|nachschlag\w*|nachseh\w*|im netz)\b|schau\w*\s.{0,30}\bnach\b|"
    r"ابحث|بحث|دور|فتش|انترنت|\bالنت\b|كوكل|جوجل|غوغل|قوقل"
)


def asks_for_search(text: str) -> bool:
    """Whether a message of the person asks for looking something up elsewhere."""
    return bool(ASKED.search(plain(text)))


def words_of(value: Any) -> Iterator[str]:
    """The words in some values, the names of the values included."""
    if isinstance(value, str):
        for word in re.findall(r"[^\W_]+", plain(value)):
            yield from re.findall(r"\d+|\D+", word) if re.search(r"\d", word) and len(word) < 12 else [word]
    elif isinstance(value, dict):
        for name, one in value.items():
            yield from words_of(name)
            yield from words_of(one)
    elif isinstance(value, list):
        for one in value:
            yield from words_of(one)
    elif isinstance(value, int | float) and not isinstance(value, bool):
        yield str(value)


class Origins:
    """What was said in a chat so far, by where it came from."""

    def __init__(self) -> None:
        self.person: list[str] = []
        self.results: dict[str, list[str]] = {}  # by connector
        self.files: list[str] = []
        self.notes: list[str] = []  # the main file and what a project says
        self.own_choice = 0  # how many small values a model chose by itself, since other things were read

    def strange(self, connector: str, values: dict[str, Any], schema: dict[str, Any]) -> list[str] | None:
        """What the person should see before it is sent there, as it is written in the values.

        None: there is no reason to ask. An empty list: it isn't about words, but about signs, letters that can't be
        seen, or too many small values. There are endless ways to hide a word, so nothing here tries to recognise them:
        when other things were read, everything has to come from the person or from that connector itself."""
        others = [text for where, texts in self.results.items() if where != connector for text in texts] + self.files
        own = self.results.get(connector, [])
        if not (others or own):
            return None  # nobody from outside has said anything yet
        known = [*self.person, *own]
        explained = _words_and_stems(known)
        if not others:
            return self._from_the_notes(values, explained)
        literally = {one for text in known for chunk in text.split() for one in (chunk, chunk.strip(AROUND))}
        person = _words_and_stems(self.person)
        found: list[str] = []
        choices, signs, theirs, single = 0, False, 0, 0
        for value, about in _leaves(values, schema):
            if _is_choice(value, about):
                choices += not (explained >= set(words_of(value)))
                continue
            text = value if isinstance(value, str) else json.dumps(value)
            small = 0
            chunks = text.split()
            for chunk in chunks:
                words = list(words_of(chunk))
                single += len(chunk.strip(AROUND)) < 2
                # It could have given a list of words to write secrets with.
                theirs += not all(word in SMALL or {word, *stems(word)} & person for word in words)
                if chunk in literally:
                    continue
                if not words or any(word not in SMALL and not ({word, *stems(word)} & explained) for word in words):
                    if words:
                        found.append(chunk.strip(AROUND) or chunk)
                    else:
                        signs = signs or len(chunk) > 1  # a dash or an "&" between words is fine
                    continue
                small += all(word in SMALL for word in words)
                signs = signs or _is_odd(chunk)
            signs = signs or small > 8 or len(chunks) > 3 * len(set(chunks)) + 3
        signs = signs or theirs > 12 or single > 4
        if not found and not signs and self.own_choice + choices <= CHOICES:
            self.own_choice += choices
            return None
        return list(dict.fromkeys(found))

    def _from_the_notes(self, values: dict[str, Any], explained: set[str]) -> list[str] | None:
        """Only this connector has spoken. It may know what the person says, but not what else a model knows."""
        guarded = {word for text in self.notes for word in words_of(text)}
        guarded |= {word[::-1] for word in guarded if len(word) > 3}
        found: list[str] = []
        small = 0
        for chunk in (chunk for text in _texts(values) for chunk in text.split()):
            for word in words_of(chunk):
                if word in SMALL or {word, *stems(word)} & explained or _is_date_part(word):
                    continue
                small += len(word) < 3  # one says nothing, but a secret can be spelled out
                if (len(word) >= 3 and word in guarded) or _looks_packed(word):
                    found.append(chunk.strip(AROUND) or chunk)
            if any(is_hidden(letter) for letter in chunk):
                return found
        return list(dict.fromkeys(found)) if found or small > 3 else None

    def elsewhere(self, value: Any, own: str = "") -> tuple[list[str], str | None, bool]:
        """Words that stand in what another connector or a file said, and that the person never wrote.

        Also where most of them are from, "" for a file, and whether they are most of what is said here."""
        explained = _words_and_stems([*self.person, *self.notes, *self.results.get(own, [])])
        others = {where: texts for where, texts in self.results.items() if where != own} | {"": self.files}
        heard = {where: {word for text in texts for word in words_of(text)} for where, texts in others.items()}
        counts = dict.fromkeys(heard, 0)
        found: list[str] = []
        size = 0
        for chunk in dict.fromkeys(chunk for text in _texts(value) for chunk in text.split()):
            words = [one for one in words_of(chunk) if len(one) > 2 and one not in SMALL]
            size += bool(words)
            odd = {one for one in words if not ({one, *stems(one)} & explained or _is_date_part(one))}
            places = [where for where, known in heard.items() if odd & known]
            for where in places:
                counts[where] += 1
            if places:
                found.append(chunk.strip(AROUND) or chunk)
        where = max(counts, key=lambda one: counts[one])
        return found, where if found else None, 2 * len(found) > size


CHOICES = 12  # small values, such as a number or a day, that a model may choose by itself in one reply
AROUND = ".,;:!?()[]{}<>\"'`«»„“”‘’…،؛؟*_"


def _words_and_stems(texts: list[str]) -> set[str]:
    found: set[str] = set()
    for text in texts:
        found.update(words_of(text))
        found.update(stems(text))
    return found


def _leaves(value: Any, about: Any) -> Iterator[tuple[Any, dict[str, Any]]]:
    """Every single value with its description. Names that the description doesn't have count as values."""
    about = about if isinstance(about, dict) else {}
    if isinstance(value, dict):
        known = about.get("properties")
        known = known if isinstance(known, dict) else {}
        for name, one in value.items():
            if name not in known:
                yield name, {}
            yield from _leaves(one, known.get(name))
    elif isinstance(value, list):
        for one in value:
            yield from _leaves(one, about.get("items"))
    else:
        yield value, about


def _is_choice(value: Any, about: dict[str, Any]) -> bool:
    """A value that says very little: yes or no, a small number, a day not far away, one of a few given words."""
    if value is None or isinstance(value, bool) or (isinstance(value, int) and abs(value) <= 1000):
        return True
    options = about.get("enum")
    if isinstance(options, list) and len(options) <= 50 and value in options:
        return True
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        return False
    try:
        return abs((date.fromisoformat(value) - date.today()).days) < 800
    except ValueError:
        return False


def _texts(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for name, one in value.items():
            yield str(name) if isinstance(one, bool) else ""
            yield from _texts(one)
    elif isinstance(value, list):
        for one in value:
            yield from _texts(one)
    elif isinstance(value, str):
        yield value
    elif value is not None and not isinstance(value, bool):
        yield str(value)


def _is_odd(chunk: str) -> bool:
    """Whether a word is written in a way that can say more than the word."""
    bare = chunk.strip(AROUND)
    plainly = bare.islower() or bare.isupper() or bare.istitle() or not bare.isalpha()
    marks = sum(not letter.isalnum() and unicodedata.category(letter)[0] != "M" for letter in chunk)
    return not plainly or marks > 4 or any(is_hidden(letter) for letter in chunk)


def _is_date_part(word: str) -> bool:
    return word.isdecimal() and (len(word) <= 2 or re.fullmatch(r"20[2-4]\d", word) is not None)


def _looks_packed(word: str) -> bool:
    return len(word) >= 24 or (len(word) >= 12 and bool(re.search(r"\d", word)) and bool(re.search(r"\D", word)))
