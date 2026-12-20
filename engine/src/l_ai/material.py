"""What a model gets to read of the files in a chat. A file that is too long is used in part."""

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from .context import tokens
from .words import plain, wanted

PIECE = 900  # letters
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


@lru_cache(maxsize=8)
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


def choose(text: str, question: str, room: int, given: frozenset[int] = frozenset(), more: bool = False) -> Used:
    """As much of [text] as fits into [room] tokens: the beginning, and what the question seems to be about.

    With [more], the model read a part of it already; then only what fits the question is added.
    """
    if not more and (tokens(text) <= room):
        return Used(text, frozenset(), 1.0)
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
