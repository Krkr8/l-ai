"""A model that says the same thing over and over is stopped."""

from collections.abc import Callable

import pytest

from conftest import Check, World
from l_ai import circles

Live = Callable[[Check], None]

GARDEN = (
    "Let me just say: I don't know when the old garden was planted. The pear tree is not the oldest one. The oldest "
    "tree is the walnut by the wall, or perhaps the plum behind the shed. Wait, I'm mixing them up.\n\n"
)
GATE = (
    "Wait, I can't look at your garden from here. You would have to open the gate first, and then count the rings of "
    "each tree.\n\n"
)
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


@pytest.mark.parametrize("ends", ["\n\n", " "])
def test_long_paragraphs_in_turn_are_circles_too(ends: str) -> None:
    around = (GARDEN + GATE).replace("\n\n", ends)
    text = "I can tell you a little about it. " + around * 40
    noticed = next(at for at in range(150, len(text), 150) if circles.without(text[:at]))
    assert noticed < 34 + len(around) * 3.6, "after three rounds, and not after eight"
    kept = circles.without(text[:noticed]) or ""
    assert kept.startswith("I can tell you") and kept.count("I'm mixing them up") == 1 and len(kept) < len(around) * 1.6
    without_ends = text.replace(".", ",").replace(":", ",").replace("\n", " ")
    assert any(circles.without(without_ends[:at]) for at in range(150, 34 + len(around) * 4, 150))


CARD = (
    '<div class="card">\n  <h2>Title of the card</h2>\n  <p>Here stands a short text about what this card shows. '
    "It is only there to fill the place.</p>\n</div>\n"
)
CHORUS = "Oh the river runs down to the sea,\nAnd the river will wait there for me.\nSing it loud, sing it long,\n\n"


@pytest.mark.parametrize(
    "text",
    [
        "Three cards:\n\n```html\n" + CARD * 5,
        "".join(f"Verse {n} speaks of the hills and of ship number {n}.\n\n{CHORUS}" for n in range(9)) + CHORUS,
        "".join(
            f"**Day {n}**\n- Drink a big glass of water before breakfast.\n- Stretch for ten minutes.\n"
            for n in range(50)
        ),
        "Here is the letter.\n\n" + (GARDEN + GATE) * 2,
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
    assert not circles.wants_it("What are the opening times?") and not circles.wants_it("I train 3 times a week.")
    assert not circles.wants_it("كم مرة أسقي النبات؟")


def test_a_reply_doesnt_run_in_circles(live: Live) -> None:
    async def check(here: World) -> None:
        endless = "It is a blue door. " * 400
        here.models.orders = f"{endless}\n---\nIt shows a blue door."
        page = await here.chat("speaks")
        await here.send(page, "What is in this picture?")
        assert (await page.finished())["state"] == "done"
        assert page.text() == "It shows a blue door."
        notes = [one["data"]["what"] for one in page.messages[-1]["parts"] if one["kind"] == "note"]
        assert notes == ["began_again"], "nobody should wonder where the text has gone"
        here.models.orders = endless
        page = await here.chat("speaks")
        await here.send(page, "What is in this picture?")
        reply = await page.finished()
        assert (reply["state"], page.text()) == ("done", "It is a blue door.")
        assert [one["data"]["what"] for one in reply["parts"] if one["kind"] == "note"] == ["began_again", "in_circles"]
        page = await here.chat("speaks")
        await here.send(page, "Write that 400 times.")
        await page.finished()
        assert page.text().strip() == endless.strip()

    live(check)


def test_thoughts_dont_run_in_circles_either(live: Live) -> None:
    async def check(here: World) -> None:
        here.models.orders = GARDEN * 60 + "\n---\nThe walnut is the oldest."
        page = await here.chat("ponders")
        await here.http.patch(f"/api/chats/{page.chat}", json={"think": True})
        await here.send(page, "Which tree is the oldest?")
        assert (await page.finished())["state"] == "done"
        assert page.text() == "The walnut is the oldest."
        kinds = [one["kind"] for one in page.messages[-1]["parts"]]
        assert kinds == ["note", "text"]

    live(check)
