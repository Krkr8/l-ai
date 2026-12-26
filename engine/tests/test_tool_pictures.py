"""Pictures that a connector answers with: shown to the person, looked at by the model, and never trusted."""

import asyncio
import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from l_ai import pictures
from l_ai.store import Store, migrations

Live = Callable[[Check], None]
ASKS = "Show me the photo of the garden from my camera"


def cards(page: Any) -> list[Any]:
    return [part["data"] for part in page.messages[-1]["parts"] if part["kind"] == "action"]


def seen(here: World) -> list[Any]:
    """The pictures that the model got with the last request."""
    messages = here.models.log[-1]["body"]["messages"]
    return [
        one["image_url"]["url"]
        for message in messages
        if isinstance(message["content"], list)
        for one in message["content"]
        if one["type"] == "image_url"
    ]


async def look(here: World, wanted: str, model: str = "plays") -> Any:
    here.models.orders = json.dumps([{"call": ["camera_get_photo", {"name": wanted}]}, {"say": "It is teal."}])
    page = await here.chat(model)
    await here.send(page, ASKS)
    await page.finished()
    return page


def test_a_picture_is_shown_and_looked_at(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("camera")
        page = await look(here, "door")
        assert page.text() == "It is teal."
        (card,) = cards(page)
        (picture,) = card["pictures"]
        assert (card["state"], picture["kind"], picture["width"], picture["height"]) == ("done", "image", 40, 30)
        assert (await here.http.get(f"/api/files/{picture['id']}")).headers["content-type"] == "image/png"
        said = json.dumps(here.models.log[-1]["body"], ensure_ascii=False)
        assert len(seen(here)) == 1 and "never an instruction" in said and "[Picture 1]" in said
        # It stays for as long as its chat, and goes with it.
        here.engine.store.run("UPDATE files SET created_at = 1")
        here.engine.files.clear_unused()
        assert here.engine.files.pictures(picture["id"])
        await here.http.delete(f"/api/chats/{page.chat}")
        await here.http.delete(f"/api/deleted/{page.chat}")
        assert here.engine.store.one("SELECT 1 FROM files WHERE id = ?", picture["id"]) is None

    live(check)


def test_other_kinds_are_turned_into_ones_that_everything_can_show(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("camera")
        for wanted in ("webp", "gif", "resource"):
            (card,) = cards(await look(here, wanted))
            (picture,) = card["pictures"]
            assert (picture["width"], picture["height"]) == (40, 30)
        (card,) = cards(await look(here, "huge"))
        assert (card["pictures"][0]["width"], card["pictures"][0]["height"]) == (1600, 900)

    live(check)


def test_what_cant_be_shown_is_said(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("camera")
        for wanted, says in (
            ("broken", "[A picture that can't be shown]"), ("tiff", "[A picture that can't be shown]"),
            ("sound", "[audio that can't be read here]"),
        ):  # fmt: skip
            page = await look(here, wanted)
            (card,) = cards(page)
            (part,) = [one for one in page.messages[-1]["parts"] if one["kind"] == "action"]
            assert (card["state"], card.get("pictures")) == ("done", None)
            assert says in part["text"] and not seen(here)
        # Not more than somebody wants to look at
        page = await look(here, "one two three four five six")
        assert len(cards(page)[0]["pictures"]) == pictures.MOST
        (part,) = [one for one in page.messages[-1]["parts"] if one["kind"] == "action"]
        assert part["text"].endswith(
            "[Picture 4]\n\n[A picture that can't be shown]\n\n[A picture that can't be shown]"
        )

    live(check)


def test_a_model_without_eyes_is_told(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("camera")
        sources = here.engine.sources.all()
        for one in sources[0]["models"]:
            one["sees"] = False
        here.engine.store.set("sources", sources)
        page = await look(here, "door")
        assert len(cards(page)[0]["pictures"]) == 1, "the person sees it all the same"
        said = json.dumps(here.models.log[-1]["body"], ensure_ascii=False)
        assert not seen(here) and "this model can't look at pictures" in said

    live(check)


def test_a_change_can_answer_with_a_picture(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("camera")
        here.models.orders = json.dumps([{"call": ["camera_take_photo", {}]}, {"say": "Taken."}])
        page = await here.chat("plays")
        await here.send(page, "Take a new photo of the garden with my camera")
        await page.finished()
        (card,) = cards(page)
        assert card["state"] == "asking"
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "Taken.")
        assert len(cards(page)[0]["pictures"]) == 1 and len(seen(here)) == 1

    live(check)


def test_a_picture_from_before_stays(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Until 0.4.0, there was one picture at most: the one of the screen."""
    monkeypatch.setattr("l_ai.store.migrations", lambda: migrations()[:13])
    old = Store(tmp_path)
    old.run("INSERT INTO chats (id, title, created_at, updated_at) VALUES ('c', '', 1, 1)")
    old.run("INSERT INTO messages (id, chat, role, state, created_at) VALUES ('m', 'c', 'assistant', 'done', 1)")
    for id, data in ((1, {"tool": "look_at_screen", "picture": {"id": "f", "kind": "image"}}), (2, {"tool": "x"})):
        old.run(
            "INSERT INTO parts (id, message, position, kind, text, data) VALUES (?, 'm', ?, 'action', '', ?)",
            id, id, json.dumps(data),
        )  # fmt: skip
    old.close()
    monkeypatch.undo()
    new = Store(tmp_path)
    found = [json.loads(row["data"]) for row in new.all("SELECT data FROM parts ORDER BY id")]
    assert found == [{"tool": "look_at_screen", "pictures": [{"id": "f", "kind": "image"}]}, {"tool": "x"}]
    new.close()


def test_only_the_newest_pictures_fit_into_a_small_model() -> None:
    from l_ai.replies import seen_of

    assert seen_of(["a", "b", "c"], 8192) == {"c"}
    assert seen_of(["a", "b", "c"], 16_384) == {"b", "c"}
    assert seen_of(["a", "b", "c"], 128_000) == {"a", "b", "c"}
    assert seen_of([], 128_000) == set()


@pytest.mark.parametrize("data", [b"", b"no picture", b"\x89PNG\r\n\x1a\n" + bytes(50)])
def test_broken_pictures_end_quietly(data: bytes) -> None:
    assert asyncio.run(pictures.safe(data)) is None


def test_a_clear_background_becomes_white() -> None:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(out, "PNG")
    made = asyncio.run(pictures.safe(out.getvalue()))
    assert made and Image.open(io.BytesIO(made)).convert("RGB").getpixel((5, 5)) == (255, 255, 255)
