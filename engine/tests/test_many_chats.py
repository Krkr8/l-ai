"""An archive for chats that are done, and changes to several chats at once."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from conftest import World
from l_ai import store
from l_ai.store import Store, migrations

Live = Callable[[Any], None]


async def said(here: World, title: str) -> str:
    page = await here.chat("echo")
    await here.send(page, f"About {title}")
    await page.finished()
    (await here.http.patch(f"/api/chats/{page.chat}", json={"title": title})).raise_for_status()
    return str(page.chat)


def brief(here: World, chat: str) -> dict[str, Any]:
    return here.engine.chats.brief(chat)


async def change(here: World, chats: list[Any], **how: Any) -> Any:
    return await here.http.post("/api/chats/several", json={"chats": chats, **how})


def test_an_archived_chat_stays_findable_and_comes_back_when_it_goes_on(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        await here.send(page, "Where do I plant roses?")
        await page.finished()
        chat = str(page.chat)
        assert brief(here, chat)["archived"] is False
        await here.http.patch(f"/api/chats/{chat}", json={"pinned": True})
        (await here.http.patch(f"/api/chats/{chat}", json={"archived": True})).raise_for_status()
        assert (brief(here, chat)["archived"], brief(here, chat)["pinned"]) == (True, False)
        found = (await here.http.get("/api/search", params={"q": "roses"})).json()
        assert [one["chat"] for one in found["messages"]], "it can still be found"

        # A new answer to the same question is no reason to bring it back. What the person writes is.
        await here.http.post(f"/api/messages/{page.messages[-1]['id']}/again", json={})
        await page.finished()
        assert brief(here, chat)["archived"] is True
        await here.send(page, "And tulips?")
        await page.finished()
        assert brief(here, chat)["archived"] is False

        await here.http.patch(f"/api/chats/{chat}", json={"archived": True})
        await here.http.patch(f"/api/chats/{chat}", json={"pinned": True})
        assert (brief(here, chat)["archived"], brief(here, chat)["pinned"]) == (False, True)
        assert (await here.http.patch(f"/api/chats/{chat}", json={"archived": "yes"})).status_code == 400

    live(check)


def test_several_at_once(live: Live) -> None:
    async def check(here: World) -> None:
        chats = [await said(here, name) for name in ("Roses", "Beans", "Peas", "Taxes")]
        garden = (await here.http.post("/api/projects", json={"name": "Garden"})).json()["project"]["id"]
        some = chats[:3]
        assert (await change(here, [*some, "gone long ago"], project=garden)).json() == {"changed": 3}
        assert [brief(here, chat)["project"] for chat in chats] == [garden, garden, garden, None]
        await change(here, some[:2], archived=True)
        assert [brief(here, chat)["archived"] for chat in chats] == [True, True, False, False]
        assert (await change(here, some, deleted=True)).json() == {"changed": 3}
        assert [one["id"] for one in here.engine.chats.briefs()] == [chats[3]]
        assert (await change(here, some, deleted=False)).json() == {"changed": 3}
        assert [brief(here, chat)["archived"] for chat in chats] == [True, True, False, False], "as they were"
        await change(here, some, archived=False, project=None)
        assert not any(brief(here, chat)["archived"] or brief(here, chat)["project"] for chat in chats)

        for wrong in ({}, {"archived": 1}, {"project": "nowhere"}, {"deleted": "yes"}, {"title": "x"}):
            assert (await change(here, some, **wrong)).status_code in (400, 404), wrong
        assert (await change(here, [], archived=True)).status_code == 400
        assert (await change(here, [7], archived=True)).status_code == 400
        assert (await here.http.post("/api/chats/several", json={"archived": True})).status_code == 400

    live(check)


def test_the_pages_hear_of_it_once(live: Live) -> None:
    """With hundreds of chats, a page would draw its list anew for each of them."""

    async def check(here: World) -> None:
        chats = [await said(here, name) for name in ("Roses", "Beans", "Peas")]
        told: list[tuple[str, Any]] = []
        usual = here.engine.hub.tell

        def tell(kind: str, **facts: Any) -> None:
            told.append((kind, facts))
            usual(kind, **facts)

        here.engine.hub.tell = tell  # type: ignore[method-assign]
        await change(here, chats, archived=True)
        ((kind, facts),) = told
        assert kind == "chats" and {one["id"] for one in facts["chats"]} == set(chats) and facts["gone"] == []
        assert all(one["archived"] for one in facts["chats"])
        told.clear()
        await change(here, chats[:2], deleted=True)
        ((kind, facts),) = told
        assert (kind, facts["chats"], set(facts["gone"])) == ("chats", [], set(chats[:2]))

    live(check)


def test_a_reply_that_is_being_written_ends_when_its_chat_is_deleted(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("slow")
        await here.send(page, "Go on.")
        await page.until(lambda: page.text() != "")
        assert here.engine.replies.jobs
        await change(here, [page.chat], deleted=True)
        assert not here.engine.replies.jobs

    live(check)


def test_the_chat_of_today_has_a_place_of_its_own(live: Live) -> None:
    async def check(here: World) -> None:
        today = here.engine.chats.create(kind="today", title="Today")
        assert (await here.http.patch(f"/api/chats/{today}", json={"archived": True})).status_code == 400
        assert (await change(here, [today], archived=True)).json() == {"changed": 0}
        assert brief(here, today)["archived"] is False

    live(check)


def test_older_chats_are_not_archived(tmp_path: Path, monkeypatch: Any) -> None:
    with monkeypatch.context() as patch:
        patch.setattr("l_ai.store.migrations", lambda: migrations()[:14])
        old = Store(tmp_path)
        old.run("INSERT INTO chats (id, created_at, updated_at) VALUES ('a', 1, 1)")
        old.close()
    now = Store(tmp_path)
    row = now.one("SELECT * FROM chats")
    assert row is not None and row["archived_at"] is None
    now.close()
    assert store.migrations()
