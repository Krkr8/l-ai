"""Marks that a model copied never reach the person, however the pieces are cut."""

import pytest

from l_ai.marks import Marks


def cleaned(text: str, size: int) -> str:
    marks = Marks()
    return "".join(marks.without(text[at : at + size]) for at in range(0, len(text), size)) + marks.end()


@pytest.mark.parametrize("size", [1, 2, 3, 7, 1000])
def test_marks_are_taken_out(size: int) -> None:
    def same(text: str) -> bool:
        return cleaned(text, size) == text

    assert cleaned("<result>\n- Basil\n- Mint\n</result>", size) == "\n- Basil\n- Mint\n"
    assert cleaned('So: <result from="a" tool="b">12</result>, <FILE name="x">y</file>.', size) == "So: 12, y."
    assert same("if a < b and <b>bold</b> <results> or <filename> then <")
    assert same("Write `<result>` or:\n\n```xml\n<result>\n\n<file>\n```\nDone")
    assert cleaned("A lone ` here\n\n<result>x</result>", size).endswith("\n\nx")
    assert cleaned("```\n<file>\n```\n<file>", size) == "```\n<file>\n```\n"
    assert cleaned("Two.\n[Worked out by the app: 2026-12-22 is today, Tuesday]", size) == "Two.\n"
    assert cleaned("[From the app, not from the person: say it again.] Yes, [1] and [From here](a).", size) == (
        " Yes, [1] and [From here](a)."
    )
    assert same("- [ ] Buy milk\n- [x] [From the app")
    assert same("Write `[From the app: a]`")
