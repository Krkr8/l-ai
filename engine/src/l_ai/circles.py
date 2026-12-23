"""Notices when a model says the same thing over and over. Small ones do that now and then, and never stop by
themselves: without this, a reply would grow until it is as long as the model can hold."""

import re

from .words import plain

LINES = 16  # that many in a row, made of three different ones
TIMES = 8  # or the same piece that often, right after each other
ROUNDS = 3  # or whole sentences that often, in any order
ENOUGH = 500  # letters in a row that are nothing but such sentences
WORTH = 200  # letters that are an answer already, and not only its first words
LONGEST = 12_000  # letters at the end that are looked at
WANTED = re.compile(
    r"\b(?:\d+ ?(?:x|mal|times)|(?:ten|twelve|twenty|thirty|forty|fifty|sixty|hundred|thousand|many|several) times|"
    r"(?:write|say|print|give|sing|type|copy|schreib\w*)\b.{0,80} (?:two|three|four|five|six|seven|eight|nine) times|"
    r"repeat\w*|over and over|wiederhol\w*|"
    r"\w*(?:zig|zehn|hundert|tausend) ?mal)\b(?! (?:a|per|each|every|pro|am|in der) )|"
    r"مرات|\d+ مره|كرر"
)
SENTENCE = re.compile(r"[^.!?؟\n]*(?:[.!?؟]+(?=\s|$)|\n|$|[.!?؟]+)\s*")


def wants_it(asked: str) -> bool:
    """ "Write that a hundred times.\""""
    return WANTED.search(plain(asked)) is not None


def without(text: str) -> str | None:
    """The text up to where it began to repeat itself. None: it doesn't."""
    ends = _of_sentences(text)
    if ends is None:
        ends = _of_lines(text)
    if ends is None:
        ends = _of_letters(text)
    if ends is None:
        return None
    kept = text[:ends].rstrip()
    return re.sub(r"\n?```\w*$", "", kept) if kept.count("```") % 2 else kept  # a block of code that only began


def _of_sentences(text: str) -> int | None:
    """The end is made of sentences that were all said three times, with nothing new between them. A heading is
    something new: "Week 3" can have the same days as the two before it. In code, three like each other are normal."""
    if text.count("```") % 2:
        return None
    begins = max(0, len(text) - LONGEST)
    found = [
        (match.start(), " ".join(match[0].split()))
        for match in SENTENCE.finditer(text, begins)
        if match[0].strip()
    ]  # fmt: skip
    found = found[:-1]  # the last one is still being written
    said: dict[str, int] = {}
    for _, one in found:
        said[one] = said.get(one, 0) + 1
    letters = 0
    different: set[str] = set()
    for _, one in reversed(found):
        if said[one] < ROUNDS:
            break
        letters += len(one)
        different.add(one)
    if (
        letters < max(ENOUGH, (ROUNDS - 0.5) * sum(map(len, different)))
        or not _tells(" ".join(different))
        or max(map(len, different)) < 25
    ):
        return None
    # What is kept ends before the first sentence from which on nothing new came.
    seen: set[str] = set()
    ends = 0
    for at, one in found:
        if one in seen:
            ends = ends or at
        else:
            ends = 0
            seen.add(one)
    return ends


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
    """The same piece right after each other, also when it has no sentences. The longer it is, the sooner."""
    end = text[-LONGEST:]
    code = text.count("```") % 2
    for size in range(12, len(end) // ROUNDS + 1):
        times = TIMES if code or size < 60 else 5 if size < 150 else ROUNDS
        if len(end) < size * times or end[-size:] != end[-2 * size : -size] or not _tells(end[-size:]):
            continue
        if end[: len(end) - size].endswith(end[len(end) - size * (times - 1) :]):
            start = len(text) - size * times
            while start >= size and text[start - size : start] == text[-size:]:
                start -= size
            return start + size
    return None


def _tells(text: str) -> bool:
    """Words, and not only numbers or signs, as in a table that is full of zeros."""
    return len(re.findall(r"[^\W\d_]{2,}", text)) >= 3
