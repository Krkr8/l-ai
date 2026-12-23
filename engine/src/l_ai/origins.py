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

# Somebody wants a search only when they give the order for one. The word alone is not enough: "Did you search the web?"
# and "Never look anything up" have it too. When in doubt, a question comes first, and that costs only a click.
POLITE = (
    r"(?:(?:please|kindly|then|and|now|ok|okay|yes|yeah|sure|thanks|thank you|hey|hi|hello|so|just|go|first|also|but|"
    r"can you|could you|would you|will you|can we|let s|lets|i want you to|i d like you to|i would like you to|"
    r"i need you to|bitte|dann|und|jetzt|ja|danke|"
    r"من فضلك|رجاء|لو سمحت|طيب|نعم|الان|ثم|هل يمكنك|هل تستطيع|ممكن|اريدك|اريد منك|ان)\s+)*"
)
ORDER = re.compile(
    rf"^\s*{POLITE}(?:"
    r"(?:search|google|browse)\b(?! (?:is|was|are|results?|engines?|history)\b)|"
    r"(?:do|run|make|try) (?:a|an|another|one more) (?:\w+ ){0,2}search\b|"
    r"look\s+(?:\w+\s+){0,6}up\b|lookup\b|look (?:\w+ ){0,3}(?:online|on the (?:web|internet))\b|"
    r"(?:use|try|ask) the (?:web|internet)\b|"
    r"(?:check|look|see|tell me|show me|get|read)\b.{0,80}\b(?:online|on the (?:web|internet)|on google)\b|"
    r"(?:look|check)\s+(?:again|once more)\b|find\b|"
    r"(?:such|suche|googl\w*|googel\w*|recherchier\w*)\b|(?:schau|sieh)\w*\s.{0,60}\bnach\b|"
    r"(?:schau|sieh)\w*\s+(?:noch\s?(?:ein)?mal)\b|"
    r"(?:kannst|konntest|wurdest) du\s.{0,80}\b(?:suchen|googeln|recherchieren|nachschauen|nachsehen|nachschlagen)\b|"
    r"و?(?:ابحث|تبحث|فتش|تفتش|دور|تدور)\b|(?:شوف|انظر)\b.{0,60}(?:انترنت|\bالنت\b|كوكل|جوجل|غوغل|قوقل)"
    r")"
)
# "Can you search the web now?" asks whether it works. Nothing says what for, so it is no yes to an earlier search.
ONLY_IF_IT_CAN = re.compile(
    r"^\s*(?:\S+ ){0,3}?(?:"
    r"(?:can|could|will|would) you (?:\w+ )??(?:search|google|browse|look (?:things|stuff|something|anything) up)"
    r"(?: (?:(?:on |in |through )?the (?:web|internet|net)|online|things|google|now|again|here|today|too|yourself|"
    r"at all|for me|this time|anything|something|or not))*|"
    r"(?:kannst|konntest) du (?:(?:jetzt|wieder|auch|hier|heute|mir|denn|etwas|was|im|in|das|dem|internet|"
    r"netz|web|online) )*"
    r"(?:suchen|googeln|recherchieren|nachschauen|nachsehen)|"
    r"(?:هل )?(?:يمكنك|تستطيع|ممكن) (?:ان )?(?:تبحث|البحث)"
    r"(?: (?:في|علي|الان|الويب|الانترنت|النت|الشبكه|لي|هنا|اليوم|مجددا))*"
    r")\s*$"
)
FORBIDS = re.compile(
    r"\b(?:not|never|don t|dont|doesn t|didn t|won t|can t|cannot|no|nothing|without|instead of|stop|avoid|"
    r"nicht|nichts|nie|niemals|ohne|keine?n?|statt)\b|\b(?:لا|لم|لن|دون|بدون|بلا)\b"
)
ABOUT_IT = re.compile(
    r"\b(?:search\w*|google|look\w*|web|internet|online|brows\w*|such\w*|googel\w*|recherch\w*|nach\w*|netz)\b|"
    r"بحث|دور|فتش|انترنت|\bالنت\b|كوكل|جوجل|غوغل|قوقل"
)
THE_WEB = re.compile(r"\b(?:google|web|internet|online|netz|googel\w*)\b|انترنت|\bالنت\b|كوكل|جوجل|غوغل|قوقل")


def _clauses(text: str) -> list[str]:
    own = re.sub(r"\"[^\"]*\"|“[^”]*”|„[^“”]*[“”]|«[^»]*»", " x ", text)  # what stands in quotes is no order
    return [plain(one).strip() for one in re.split(r"[.!?؟;:,،\n]+|\s[-–—]\s", own)]


def asks_for_search(text: str) -> bool:
    """Whether the person gives the order to look something up elsewhere, and says nowhere that they don't want it."""
    clauses = _clauses(text)
    if any(FORBIDS.search(one) and ABOUT_IT.search(one) for one in clauses):
        return False
    return any(ORDER.search(one) and not ONLY_IF_IT_CAN.search(one) for one in clauses)


def only_asks_if_it_can(text: str) -> bool:
    """ "Can you search the web now?", and nothing else that could be looked up."""
    clauses = [one for one in _clauses(text) if len(one.split()) > 2]
    return bool(clauses) and all(ONLY_IF_IT_CAN.search(one) for one in clauses)


NO_SEARCH = re.compile(
    r"^\s*(?:(?:but|and|please|bitte|und|aber|من فضلك) )*"
    r"(?:(?:do not|don t|dont|never|no|stop|avoid|without|nicht|ohne|kein\w*)\b|"
    r"(?:لا|دون|بدون)\s)|\b(?:without|ohne|بدون|دون)\b|\b(?:nicht|nichts)\b.{0,40}\b(?:such\w*|googel\w*|nach\w*)\b"
)
ASK_ME = re.compile(r"\b(?:ask\w*|permission|frag\w*|erlaubnis)\b|تسال|سوال|اذن")


def forbids_search(text: str) -> str:
    """The words in which the person says that nothing should be looked up now. "Not without asking me" is a wish to be
    asked, and "I couldn't look it up" is none."""
    return next(
        (one for one in _clauses(text) if NO_SEARCH.search(one) and ABOUT_IT.search(one) and not ASK_ME.search(one)), ""
    )


def names_the_web(text: str) -> bool:
    return THE_WEB.search(plain(text)) is not None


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
