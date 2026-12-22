"""Notices when a model says the same thing over and over. Small ones do that now and then, and never stop by
themselves: without this, a reply would grow until it is as long as the model can hold."""

import re

from .words import plain

LINES = 16  # that many in a row, made of three different ones
TIMES = 8  # or the same piece that often, right after each other
WANTED = re.compile(r"\b(?:times|repeat\w*|over and over|wiederhol\w*|\d+ ?(?:x|mal)|hundertmal)\b|مرات|مره|كرر")


def wants_it(asked: str) -> bool:
    """ "Write that a hundred times.\""""
    return WANTED.search(plain(asked)) is not None


def without(text: str) -> str | None:
    """The text up to where it began to repeat itself. None: it doesn't."""
    ends = _of_lines(text)
    if ends is None:
        ends = _of_letters(text)
    if ends is None:
        return None
    kept = text[:ends].rstrip()
    return re.sub(r"\n?```\w*$", "", kept) if kept.count("```") % 2 else kept  # a block of code that only began


def _of_lines(text: str) -> int | None:
    lines = [(match.start(), match.end(), match[0].strip()) for match in re.finditer(r"[^\n]+", text)]
    lines = [one for one in lines[:-1] if one[2]]  # the last one is still being written
    same = {line for _, _, line in lines[-LINES:]}
    if len(lines) < LINES or len(same) > 3 or not any(_tells(line) for line in same):
        return None
    first = next(at for at, one in enumerate(lines) if all(other[2] in same for other in lines[at:]))
    seen: set[str] = set()
    for _, end, line in lines[first:]:
        if line in seen:
            break
        seen.add(line)
        kept = end
    return kept


def _of_letters(text: str) -> int | None:
    for size in range(12, 201):
        piece = text[-size:]
        if len(text) >= size * TIMES and _tells(piece) and text.endswith(piece * TIMES):
            start = len(text) - size * TIMES
            while start >= size and text[start - size : start] == piece:
                start -= size
            return start + size
    return None


def _tells(text: str) -> bool:
    """Words, and not only numbers or signs, as in a table that is full of zeros."""
    return len(re.findall(r"[^\W\d_]{2,}", text)) >= 3
