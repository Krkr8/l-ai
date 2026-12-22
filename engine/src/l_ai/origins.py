"""Where the words come from that a model wants to send to a connector.

A text from outside can talk a model into sending what it read in one place to another. So the words are compared with
what the person wrote: when they come from somewhere else, the person is asked first. The model has no say in this.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from .leaks import AROUND, Counter, Pool, joined, listed
from .toolbox import SMALL, stems
from .words import is_hidden, plain

ASKED = re.compile(
    r"\b(?:search|google|look\s+(?:\w+\s+){0,3}up|lookup|web|internet|online|browse|such\w*|googl\w*|googel\w*|"
    r"recherch\w*|nachschau\w*|nachschlag\w*|nachseh\w*|im netz)\b|schau\w*\s.{0,30}\bnach\b|"
    r"(?:^\s*|[.!?]\s+|\b(?:please|can you|could you|and|then|bitte)\s+)(?:find\b|(?:look|check|schau)\s+"
    r"(?:again|once more|noch\s?(?:ein)?mal)\b)|"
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


BUDGET = 48.0  # about nine letters without a pattern, or four ordinary searches
REFILL = 24.0  # with every message of the person, who wants something new then


@dataclass(frozen=True)
class Doubt:
    """None: there is no reason to ask, and [bits] is what it may have said. A list: the words that came from elsewhere,
    as they are written in the values, or none when it isn't about words but about signs and too many choices."""

    words: list[str] | None
    bits: float = 0.0


class Origins:
    """What was said in a chat so far, by where it came from."""

    def __init__(self) -> None:
        self.person: list[str] = []
        self.results: dict[str, list[str]] = {}  # by connector
        self.files: list[str] = []
        self.notes: list[str] = []  # the main file and what a project says
        self.lists: dict[str, list[Pool]] = {}  # the single values in each result, and where in them a model is
        self.left = BUDGET  # bits that a model may still choose by itself, since other things were read

    def strange(self, connector: str, values: dict[str, Any], schema: dict[str, Any], about: str = "") -> Doubt:
        """What the person should see before it is sent there. [about] is what that connector says about the tool.

        When other things were read, every word has to come from the person or from that connector itself, and the
        choice between them must not say much: see `leaks`."""
        others = [text for where, texts in self.results.items() if where != connector for text in texts] + self.files
        own = self.results.get(connector, [])
        if not others:
            return Doubt(self._from_the_notes(values, schema, own))
        for text in own:
            if text not in self.lists:
                self.lists[text] = listed(text)
        lists = [pool for text in own for pool in self.lists[text]]
        counter = Counter(self.person, own, lists, f"{about} {json.dumps(schema, ensure_ascii=False)}")
        counter.count(values, schema)
        found = list(dict.fromkeys(counter.strange))
        if found or counter.hidden or counter.bits > self.left:
            return Doubt(found)
        self.left -= counter.bits
        return Doubt(None, counter.bits)

    def _from_the_notes(self, values: dict[str, Any], schema: dict[str, Any], own: list[str]) -> list[str] | None:
        """Only this connector has spoken, or nobody yet. It may hear what the person says and what a model knows, but
        not what stands in the main file. Before anybody has answered, only names and numbers from there count, because
        ordinary words stand everywhere."""
        explained = _words_and_stems([*self.person, *own])
        guarded = {word for text in self.notes for word in (words_of(text) if own else _names(text))}
        guarded = {word for word in guarded if not {word, *stems(word)} & explained}
        guarded |= {word[::-1] for word in guarded if len(word) > 3}
        found: list[str] = []
        small = 0
        texts = [str(value) for value, about in _leaves(values, schema) if not _is_choice(value, about)]
        for text in texts:
            for chunk in text.split():
                for word in words_of(chunk):
                    if word in SMALL or {word, *stems(word)} & explained or _is_date_part(word):
                        continue
                    small += len(word) < 3  # one says nothing, but a secret can be spelled out
                    if (len(word) >= 3 and word in guarded) or _looks_packed(word):
                        found.append(chunk.strip(AROUND) or chunk)
                if any(is_hidden(letter) for letter in chunk):
                    return found
            found += [shown for word, shown in joined(text) if len(word) > 4 and word in guarded]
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


def _words_and_stems(texts: list[str]) -> set[str]:
    found: set[str] = set()
    for text in texts:
        found.update(words_of(text))
        found.update(stems(text))
    return found


def _names(text: str) -> Iterator[str]:
    """Words with a capital letter or a digit that don't begin a sentence."""
    for match in re.finditer(r"(?<![.!?:\n*#-])[ (\"'„«]+([^\W_]+)|(?:^|[\W_])([^\W_]*\d[^\W_]*)", text):
        word = match[1] or match[2] or ""
        if word != word.lower() or re.search(r"\d", word):
            yield from words_of(word)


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


def _is_date_part(word: str) -> bool:
    return word.isdecimal() and (len(word) <= 2 or re.fullmatch(r"20[2-4]\d", word) is not None)


def _looks_packed(word: str) -> bool:
    return len(word) >= 24 or (len(word) >= 12 and bool(re.search(r"\d", word)) and bool(re.search(r"\D", word)))
