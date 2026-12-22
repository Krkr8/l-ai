"""A model that says the same thing over and over is stopped."""

from collections.abc import Callable

import pytest

from conftest import Check, World
from l_ai import circles

Live = Callable[[Check], None]

LOOP = "The text in the image is:\n\n```text\n\n"


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Here it is.\n\n" + LOOP * 12, "Here it is.\n\nThe text in the image is:"),
        ("A list. " + "It is a nice day today. " * 9, "A list. It is a nice day today."),
        ("أهلًا. " + "هذا يوم جميل جدًا اليوم. " * 9, "أهلًا. هذا يوم جميل جدًا اليوم."),
    ],
)
def test_circles_are_noticed(text: str, kept: str) -> None:
    assert (circles.without(text) or "").rstrip() == kept


@pytest.mark.parametrize(
    "text",
    [
        "| 0 | 0 | 0 |\n" * 40,
        "\n".join(f"{n}. Water the plant number {n} in the morning." for n in range(60)),
        "ha" * 300,
        "    },\n" * 30,
        "It is a nice day today. " * 4,
        "".join(f"<li>Item {n} of the long list</li>\n" for n in range(50)),
    ],
)
def test_what_only_looks_alike_stays(text: str) -> None:
    assert circles.without(text) is None


def test_who_wants_it_gets_it() -> None:
    assert circles.wants_it("Write 'I must not talk in class' 100 times")
    assert circles.wants_it("Schreib das 50 mal") and circles.wants_it("اكتب ذلك عشر مرات")
    assert not circles.wants_it("What do these files say?")


def test_a_reply_doesnt_run_in_circles(live: Live) -> None:
    async def check(here: World) -> None:
        endless = "It is a blue door. " * 400
        here.models.orders = f"{endless}\n---\nIt shows a blue door."
        page = await here.chat("speaks")
        await here.send(page, "What is in this picture?")
        assert (await page.finished())["state"] == "done"
        assert page.text() == "It shows a blue door."
        here.models.orders = endless
        page = await here.chat("speaks")
        await here.send(page, "What is in this picture?")
        reply = await page.finished()
        assert (reply["state"], page.text()) == ("done", "It is a blue door.")
        assert [one["data"]["what"] for one in reply["parts"] if one["kind"] == "note"] == ["in_circles"]
        page = await here.chat("speaks")
        await here.send(page, "Write that 400 times.")
        await page.finished()
        assert page.text().strip() == endless.strip()

    live(check)
