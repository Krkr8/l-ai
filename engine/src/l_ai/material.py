"""What a model gets to read of the files in a chat. A file that is too long is used in part."""

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from .context import tokens
from .toolbox import SMALL
from .words import plain, wanted

PIECE = 900  # letters
LEAST = 60  # tokens of each long file, so that a model knows what it is about
GAP = "[…]"
PAGE = re.compile(r"^\[Page \d+\]$", re.M)


@dataclass(frozen=True)
class Used:
    text: str
    places: frozenset[int]  # which pieces of the file
    share: float  # how much of the file that is, from 0 to 1


@dataclass(frozen=True)
class Cut:
    """A long text in pieces, each with the number of the page it is on."""

    pieces: tuple[str, ...]
    plain: tuple[str, ...]
    pages: tuple[str, ...]
    sizes: tuple[int, ...]


@lru_cache(maxsize=24)  # as many as a project can have, and some
def cut(text: str) -> Cut:
    pieces: list[str] = []
    now = ""
    for line in text.split("\n"):
        while len(line) > PIECE * 2:  # a whole chapter in one line
            at = line.rfind(" ", PIECE // 2, PIECE)
            at = at if at > 0 else PIECE
            pieces.append(f"{now}{line[:at]}")
            now, line = "", line[at:]
        if len(now) + len(line) > PIECE and now.strip():
            pieces.append(now.rstrip("\n"))
            now = ""
        now += line + "\n"
    if now.strip():
        pieces.append(now.rstrip("\n"))
    pages, page = [], ""
    for piece in pieces:
        pages.append("" if PAGE.match(piece) else page)
        if marks := PAGE.findall(piece):
            page = marks[-1]
    return Cut(tuple(pieces), tuple(map(plain, pieces)), tuple(pages), tuple(tokens(one) + 4 for one in pieces))


def _scores(text: str, question: str) -> list[float]:
    """How much each piece has to do with the question."""
    whole = cut(text)
    count = len(whole.pieces)
    words = [word for word in wanted(question) if len(word) > 2 or word.isdecimal()]
    scores = [0.0] * count
    for word in words:
        there = [index for index in range(count) if word in whole.plain[index]]
        if there and (len(there) <= count / 2 or count < 4):  # a word that is everywhere says nothing
            rare = math.log(1 + count / len(there)) - math.log(2) + 0.01
            for index in there:
                scores[index] += rare * (1 + 0.3 * min(whole.plain[index].count(word) - 1, 4))
    return scores


# Beside those that say nothing in any sentence
_ASKING = """
about any could did does give had many more most much should some tell than their them then there they was were where
why would gibt hat sind viel viele wann war warum was wer wie wieviel wo كم ما ماذا متي هل من اين كيف لماذا
"""
ASKING = SMALL | frozenset(_ASKING.split())


def is_about(question: str, texts: list[str]) -> bool:
    """Whether some words of the question stand in the texts, other than words that are everywhere in them."""
    words = {re.sub(r"(?<=\w{3})(ing|ed|es|s)$", "", word) for word in wanted(question) if word not in ASKING}
    words = {word for word in words if len(word) > 2}
    found: set[str] = set()
    for pieces in (cut(text).plain for text in texts):
        for word in words - found:
            there = sum(word in piece for piece in pieces)
            if there and (there <= len(pieces) / 2 or len(pieces) < 4):
                found.add(word)
    return bool(found) and len(found) * 3 >= len(words)


def share_out(texts: list[str], question: str, room: int, given: list[frozenset[int]] | None = None) -> list[Used]:
    """What of several files fits into [room] tokens together: small ones as they are, and more of a long one the more
    it has to do with the question. With [given], the model read those parts already; then only what fits is added."""
    best = [
        max((one for index, one in enumerate(_scores(text, question)) if not given or index not in given[n]), default=0)
        for n, text in enumerate(texts)
    ]
    found = [Used("", frozenset(), 0.0)] * len(texts)
    sizes = [tokens(text) for text in texts]
    order = sorted(range(len(texts)), key=lambda n: sizes[n])
    left = room
    while order and not given and sizes[order[0]] <= left // len(order):
        n = order.pop(0)
        found[n] = Used(texts[n], frozenset(), 1.0)
        left -= sizes[n]
    order.sort(key=lambda n: -best[n])
    for place, n in enumerate(order):
        rest = len(order) - place - 1
        share = left // (rest + 1)
        if best[n]:
            share = max(share, min(left // 2, left - rest * LEAST))
        found[n] = choose(texts[n], question, max(0, share), given[n] if given else frozenset(), bool(given))
        left -= tokens(found[n].text)
    return found


def choose(text: str, question: str, room: int, given: frozenset[int] = frozenset(), more: bool = False) -> Used:
    """As much of [text] as fits into [room] tokens: the beginning, and what the question seems to be about.

    With [more], the model read a part of it already; then only what fits the question is added.
    """
    if not more and (tokens(text) <= room):
        return Used(text, frozenset(), 1.0)
    whole = cut(text)
    count = len(whole.pieces)
    scores = _scores(text, question)
    chosen: set[int] = set()
    left = room

    def take(index: int) -> bool:
        nonlocal left
        if index in chosen or index in given or not 0 <= index < count or whole.sizes[index] > left:
            return False
        chosen.add(index)
        left -= whole.sizes[index]
        return True

    if not more:
        first = 0
        while first < count and left > room * 0.8 and take(first):
            first += 1
    best = sorted((index for index in range(count) if scores[index] > 0), key=lambda index: -scores[index])
    for index in best[:40]:
        take(index)
        if scores[index] >= scores[best[0]] * 0.6:
            take(index + 1)  # an answer often goes on
    if not more and count > 1:
        # What is left shows the rest of the file at regular distances.
        average = sum(whole.sizes) / count
        wishes = int(left / average)
        if wishes > 0:
            for number in range(wishes):
                take(round((number + 0.5) * count / wishes))
    if not chosen:
        if more:
            return Used("", frozenset(), 0.0)
        return Used(text[: room * 2], frozenset({0}), min(1.0, room * 2 / len(text)))
    parts, last = [], -1
    for index in sorted(chosen):
        if index != last + 1:
            parts.append(GAP)
            if whole.pages[index]:
                parts.append(whole.pages[index])
        parts.append(whole.pieces[index])
        last = index
    if last != count - 1:
        parts.append(GAP)
    share = sum(len(whole.pieces[index]) for index in chosen) / max(1, sum(map(len, whole.pieces)))
    return Used("\n".join(parts), frozenset(chosen), min(share, 0.99))
