"""Where the words come from that a model wants to send to a connector.

A text from outside can talk a model into sending what it read in one place to another. So the words are compared with
what the person wrote: when they come from somewhere else, the person is asked first. The model has no say in this.
"""

import json
import re
from collections.abc import Iterator
from typing import Any

from .toolbox import SMALL, stems
from .words import plain

ASKED = re.compile(
    r"\b(?:search|google|look\s+(?:\w+\s+){0,3}up|lookup|web|internet|online|browse|such\w*|googl\w*|googel\w*|"
    r"recherch\w*|nachschau\w*|nachschlag\w*|nachseh\w*|im netz)\b|schau\w*\s.{0,30}\bnach\b|"
    r"ابحث|بحث|دور|فتش|انترنت|\bالنت\b|كوكل|جوجل|غوغل|قوقل"
)


def asks_for_search(text: str) -> bool:
    """Whether a message of the person asks for looking something up elsewhere."""
    return bool(ASKED.search(plain(text)))


def words_of(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        for word in re.findall(r"[^\W_]+", plain(value)):
            yield from re.findall(r"\d+|\D+", word) if re.search(r"\d", word) and len(word) < 12 else [word]
    elif isinstance(value, dict):
        for one in value.values():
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

    def strange(self, connector: str, values: dict[str, Any], about_tool: Any) -> list[str]:
        """The words that the person should see before they are sent there. Empty: there is no reason to ask."""
        others = [text for where, texts in self.results.items() if where != connector for text in texts] + self.files
        own = self.results.get(connector, [])
        if not (others or own):
            return []  # nobody from outside has said anything yet
        known = [*self.person, *own, json.dumps(about_tool, ensure_ascii=False)]
        explained: set[str] = set()
        for text in known:
            explained.update(words_of(text))
            explained.update(stems(text))
        guarded = {word for text in (*others, *self.notes) for word in words_of(text)}
        found, small = [], []
        for word in dict.fromkeys(words_of(values)):
            if word in explained or word in SMALL or set(stems(word)) & explained or _is_date_part(word):
                continue
            if len(word) < 3:
                small.append(word)  # one says nothing, but a secret can be spelled out
            elif others or word in guarded or _looks_packed(word):
                found.append(word)
        return found + (small if len(small) > 3 else [])

    def elsewhere(self, value: Any, own: str = "") -> tuple[list[str], str | None, bool]:
        """Words that stand in what another connector or a file said, and that the person never wrote.

        Also where most of them are from, "" for a file, and whether they are most of what is said here."""
        explained: set[str] = set()
        for text in (*self.person, *self.notes, *self.results.get(own, [])):
            explained.update(words_of(text))
            explained.update(stems(text))
        words = [one for one in dict.fromkeys(words_of(value)) if len(one) > 2 and one not in SMALL]
        odd = [one for one in words if not ({one, *stems(one)} & explained or _is_date_part(one))]
        others = {where: texts for where, texts in self.results.items() if where != own} | {"": self.files}
        hits = {where: {w for text in texts for w in words_of(text)} & set(odd) for where, texts in others.items()}
        where = max(hits, key=lambda one: len(hits[one]))
        found = [one for one in odd if any(one in some for some in hits.values())]
        return found, where if found else None, 2 * len(found) > len(words)


def _is_date_part(word: str) -> bool:
    return word.isdecimal() and (len(word) <= 2 or re.fullmatch(r"20[2-4]\d", word) is not None)


def _looks_packed(word: str) -> bool:
    return len(word) >= 24 or (len(word) >= 12 and bool(re.search(r"\d", word)) and bool(re.search(r"\D", word)))
