"""Texts that the person uses again and again."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from conftest import World
from l_ai import prompts

Live = Callable[[Any], None]


async def listed(here: World) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = (await here.http.get("/api/state")).json()["prompts"]
    return found


def test_they_are_kept_changed_and_removed(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        assert await listed(here) == []
        made = await here.http.post("/api/prompts", json={"name": " Shorter ", "text": "Say it in half the words:\n\n"})
        assert made.status_code == 201
        first = made.json()["prompt"]
        assert first["name"] == "Shorter" and first["text"] == "Say it in half the words:\n\n"
        await here.http.post("/api/prompts", json={"name": "بريد", "text": "اكتب ردًا مهذبًا."})
        await here.http.post("/api/prompts", json={"name": "answer", "text": "Answer kindly."})
        assert [one["name"] for one in await listed(here)] == ["answer", "Shorter", "بريد"]
        await page.until(lambda: page.events[-1]["kind"] == "prompts" and len(page.events[-1]["prompts"]) == 3)

        changed = {"name": "Shorter still", "text": "In one sentence:"}
        assert (await here.http.put(f"/api/prompts/{first['id']}", json=changed)).status_code == 200
        assert {**changed, "id": first["id"]} in await listed(here)
        assert (await here.http.delete(f"/api/prompts/{first['id']}")).status_code == 200
        assert [one["name"] for one in await listed(here)] == ["answer", "بريد"]
        assert (await here.http.put(f"/api/prompts/{first['id']}", json=changed)).status_code == 404
        assert (await here.http.delete(f"/api/prompts/{first['id']}")).status_code == 404

    live(check)


def test_what_makes_no_sense_is_refused(live: Live) -> None:
    async def check(here: World) -> None:
        for name, text in (("", "x"), ("  ", "x"), ("x", " \n "), ("x" * 61, "x"), ("x", "x" * 20_001)):
            answer = await here.http.post("/api/prompts", json={"name": name, "text": text})
            assert answer.status_code in (400, 413), (name[:5], text[:5])
        for number in range(prompts.MOST):
            here.engine.prompts.add(f"Number {number}", "x")
        answer = await here.http.post("/api/prompts", json={"name": "One more", "text": "x"})
        assert (answer.status_code, answer.json()["problem"]) == (400, "too_many_prompts")
        assert len(await listed(here)) == prompts.MOST

    live(check)


def test_a_backup_has_them(live: Live) -> None:
    async def check(here: World) -> None:
        for name in ("Shorter", "Kinder"):
            await here.http.post("/api/prompts", json={"name": name, "text": f"{name}, please."})
        made = (await here.http.post("/api/backup")).raise_for_status().json()
        assert made["counts"]["prompts"] == 2
        [_, shorter] = await listed(here)
        await here.http.put(f"/api/prompts/{shorter['id']}", json={"name": "Shorter", "text": "Mine."})
        content = await asyncio.to_thread(Path(made["path"]).read_bytes)
        looked = (await here.http.post("/api/backup/look", content=content)).raise_for_status().json()
        assert looked["counts"]["prompts"] == 2
        added = (await here.http.post("/api/backup/restore", json={"token": looked["token"]})).raise_for_status().json()
        # The one that was changed since comes back beside the new one. The other is here already.
        assert added["added"]["prompts"] == 1
        assert sorted(one["text"] for one in await listed(here)) == ["Kinder, please.", "Mine.", "Shorter, please."]

    live(check)
