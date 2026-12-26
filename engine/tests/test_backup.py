"""Backups: made here, restored elsewhere; written by hand from the documentation; and files that try to do harm."""

import asyncio
import errno
import io
import json
import sqlite3
import time
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World, world
from l_ai import backup, locked
from l_ai.backups import _tidy

Live = Callable[[Check], None]
PICTURE = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (30).to_bytes(4) + (20).to_bytes(4) + bytes(9)
LOOK = 'Look in the notes.\ncall notes_search_notes {"words": "key"}'


def counts(here: World) -> dict[str, int]:
    found = {}
    for table in ("chats", "messages", "parts", "projects", "connectors", "scheduled", "files", "main_versions"):
        row = here.engine.store.one(f"SELECT count(*) AS count FROM {table}")
        assert row
        found[table] = row["count"]
    return found


async def restore(here: World, content: bytes, main: str | None = None) -> tuple[int, dict[str, Any]]:
    """Like the page: first what is in it, then the restoring itself."""
    looked = await here.http.post("/api/backup/look", content=content)
    if looked.status_code != 200:
        return looked.status_code, looked.json()
    answer = await here.http.post("/api/backup/restore", json={"token": looked.json()["token"], "main": main})
    return answer.status_code, {"looked": looked.json(), **answer.json()}


def zipped(entries: dict[str, Any]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as box:
        for name, value in entries.items():
            box.writestr(name, value if isinstance(value, (str, bytes)) else json.dumps(value))
    return data.getvalue()


HEAD = {"format": "l-ai-backup", "version": 1}


def test_reminders_of_an_old_backup(live: Live) -> None:
    async def check(here: World) -> None:
        reminders = [
            {"text": "Long over", "at": "2020-01-06T08:00"},
            {"text": "Every week", "at": "2020-01-06T08:00", "again": "week", "chat": "gone"},
        ]
        status, said = await restore(here, zipped({"backup.json": HEAD, "reminders.json": reminders}))
        assert status == 200 and said["added"]["reminders"] == 1
        (one,) = here.engine.reminders.all()
        at = datetime.fromisoformat(one["at"])
        assert (one["text"], one["chat"], at.weekday(), f"{at:%H:%M}") == ("Every week", None, 0, "08:00")
        assert timedelta(0) < at - datetime.now() <= timedelta(7)
        for wrong in ({"at": "2026-02-30T08:00"}, {"at": "tomorrow"}, {"again": "year"}, {"text": " "}):
            bad = [{"text": "Fine", "at": "2099-01-01T08:00", **wrong}]
            status, said = await restore(here, zipped({"backup.json": HEAD, "reminders.json": bad}))
            assert status == 400 and "reminders.json[0]" in said["facts"]["detail"], wrong

    live(check)


def test_a_backup_restores_everything_on_another_computer(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()

    async def go() -> None:
        async with world(tmp_path / "first") as here:
            # A bit of everything: a project with a connector, a file, a picture, versions, a private lookup.
            notes = await here.connect("notes", local_only=True)
            here.connectors.text = "The key lies under the green pot."
            project = (await here.http.post("/api/projects", json={"name": "Garden"})).json()["project"]
            await here.http.patch(f"/api/projects/{project['id']}", json={"instructions": "Short answers.",
                                                                          "connectors": [notes["id"]]})  # fmt: skip
            page = await here.chat("doer", "address")
            await here.http.patch(f"/api/chats/{page.chat}", json={"project": project["id"], "title": "The key"})
            await here.send(page, LOOK)
            await page.finished()
            assert "green pot" in page.text()
            await here.http.patch(f"/api/chats/{page.chat}", json={"model": "fake-openai/echo"})
            await here.send(page, "Thanks")
            await page.finished()

            other = await here.chat("echo")
            text = (await here.http.post("/api/files", params={"name": "list.txt"}, content=b"milk\neggs")).json()
            picture = (await here.http.post("/api/files", params={"name": "pot.png"}, content=PICTURE)).json()
            here.keys += 1
            body = {"text": "Both", "key": f"key-{here.keys}", "files": [text["file"]["id"], picture["file"]["id"]]}
            await here.http.post(f"/api/chats/{other.chat}/messages", json=body)
            first = await other.finished()
            await here.http.post(f"/api/messages/{first['id']}/retry")
            await other.until(lambda: len(other.messages[-1]["versions"]) == 2)
            await other.finished()
            await here.http.put("/api/main", json={"text": "# About me\n\nI grow tomatoes.\n",
                                                   "base": here.engine.main.base})  # fmt: skip
            await here.http.patch("/api/settings", json={"name": "Lina", "style": "petrol", "main_to_clouds": True})
            scheduled = {"name": "Morning", "days": [0, 2], "time": "07:30", "wish": "What is on today",
                         "lookups": [{"connector": notes["id"], "name": "notes"}]}  # fmt: skip
            assert (await here.http.post("/api/scheduled", json=scheduled)).status_code == 201

            for text, day, clock, often in (
                ("Call the florist", "2099-03-01", "09:00", ""),
                ("Water", "", "07:15", "day"),
            ):
                here.engine.reminders.add(text, day, clock, None, often, page.chat)
            over = "INSERT INTO reminders (text, at, again, told, created_at) VALUES ('Over', ?, '', ?, 1)"
            here.engine.store.run(over, "2026-01-01 08:00:00", "2026-01-01 08:00:01")

            await here.http.patch(f"/api/chats/{other.chat}", json={"archived": True})
            made = (await here.http.post("/api/backup")).raise_for_status().json()
            path = Path(made["path"])
            assert path.parent == tmp_path / "documents" / "L-Ai backups" and path.name.startswith("L-Ai backup ")
            assert made["counts"] == {"chats": 2, "messages": 7, "projects": 1, "connectors": 1, "files": 2,
                                      "scheduled": 1, "reminders": 2, "prompts": 0}  # fmt: skip
            before = {one: here.engine.chats.path(one) for one in (page.chat, other.chat)}
            content = await asyncio.to_thread(path.read_bytes)
            for secret in (b"secret", b"sk-", b"token"):
                assert secret not in content.replace(b'"token":0', b"")

        async with world(tmp_path / "second") as there:
            status, said = await restore(there, content)
            assert status == 200, said
            assert said["looked"]["main"] == "take" and said["looked"]["counts"]["messages"] == 7
            assert said["added"] == {"chats": 2, "messages": 7, "projects": 1, "connectors": 1, "scheduled": 1,
                                     "reminders": 2, "prompts": 0, "files": 2}  # fmt: skip
            assert Path(said["before"]["path"]).name.startswith("L-Ai before restoring ")
            for chat, messages in before.items():
                after = there.engine.chats.path(chat)
                assert [(one["id"], one["role"], one["versions"], one["usage"]) for one in after] == [
                    (one["id"], one["role"], one["versions"], one["usage"]) for one in messages
                ]
                assert [[part["text"] for part in one["parts"]] for one in after] == [
                    [part["text"] for part in one["parts"]] for one in messages
                ]
            # The private reply and what came after it stay away from clouds; what the person said doesn't.
            private = {one["id"]: one["private"] for one in there.engine.chats.path(page.chat)}
            assert list(private.values()) == [False, True, False, True]
            assert there.engine.chats.row(page.chat)["project"] == project["id"]
            brief = there.engine.chats.brief(page.chat)
            assert brief["title"] == "The key" and brief["model"] == "fake-openai/echo" and not brief["archived"]
            assert there.engine.chats.brief(other.chat)["archived"]
            restored = there.engine.projects.get(project["id"])
            assert restored["instructions"] == "Short answers."
            connector = there.engine.connectors.get(restored["connectors"][0])
            assert connector["name"] == "notes" and connector["local_only"] and connector["state"] != "ready"
            assert there.engine.store.all("SELECT name FROM secrets WHERE name LIKE 'connector:%'") == []
            pictured = (await there.http.get(f"/api/files/{picture['file']['id']}")).content
            assert pictured == PICTURE
            assert there.engine.main.text == "# About me\n\nI grow tomatoes.\n"
            assert there.engine.settings["name"] == "Lina" and there.engine.settings["style"] == "petrol"
            assert there.engine.settings["main_to_clouds"] is False, "a computer matter, never from a backup"
            assert [one["name"] for one in there.engine.scheduled.all()] == ["Morning"]

            assert [(one["text"], one["again"], one["chat"]) for one in there.engine.reminders.all()] == [
                ("Water", "day", page.chat), ("Call the florist", "", page.chat),
            ]  # fmt: skip

            # Restoring twice adds nothing, and changes nothing.
            again = counts(there)
            status, said = await restore(there, content)
            assert status == 200 and set(said["added"].values()) == {0}
            assert counts(there) == again

            # What was deleted here comes back, and that is said. What was chosen here since stays.
            await there.http.patch("/api/settings", json={"name": "Ida"})
            await there.http.delete(f"/api/chats/{other.chat}")
            await there.http.delete(f"/api/projects/{project['id']}")
            status, said = await restore(there, content)
            assert status == 200 and (said["added"]["chats"], said["added"]["projects"]) == (1, 1)
            assert counts(there) == again
            assert there.engine.settings["name"] == "Ida" and there.engine.settings["style"] == "petrol"

            # Whatever came from the backup is a chat like any other, and what stays here still does.
            follow = await there.follow(page.chat)
            await there.send(follow, "And now?")
            await follow.finished()
            assert "Thanks\n\nAnd now?" in follow.text(), "the private replies were left out"
            assert "green pot" not in json.dumps(there.models.log[-1]["body"])

    asyncio.run(go())


def test_a_restored_chat_knows_what_was_refused_and_what_is_old(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()

    async def go() -> None:
        async with world(tmp_path / "first") as here:
            await here.connect("tasks")
            page = await here.chat("doer")
            await here.send(page, "Which are open?\ncall tasks_list_tasks {}")
            await page.finished()
            await here.send(page, 'Add it.\ncall tasks_create_task {"title": "Water the roses"}')
            await page.finished()
            (card,) = [one["data"] for one in page.messages[-1]["parts"] if one["kind"] == "action"]
            await here.http.post(f"/api/actions/{card['action']}", json={"yes": False})
            await page.until(lambda: page.messages[-1]["state"] == "done")
            await here.http.patch("/api/settings", json={"weekly_backups": True})
            made = (await here.http.post("/api/backup")).raise_for_status().json()
            content = await asyncio.to_thread(Path(made["path"]).read_bytes)

        async with world(tmp_path / "second") as there:
            status, said = await restore(there, content)
            assert status == 200, said
            assert there.engine.settings["weekly_backups"] is True
            done = (await there.http.get("/api/activity")).json()["activity"]
            assert sorted((one["tool"], one["state"], one["chat"]) for one in done) == [
                ("create_task", "no", page.chat), ("list_tasks", "done", page.chat)
            ]  # fmt: skip

            follow = await there.follow(page.chat)
            listed = follow.messages[1]["created"]
            connector = there.engine.connectors.all()[-1]
            await there.http.patch(f"/api/connectors/{connector['id']}", json={"on": False})
            await there.http.patch(f"/api/chats/{page.chat}", json={"model": "fake-openai/echo"})
            await there.send(follow, "Is it in my list?")
            await follow.finished()
            sent = json.dumps(there.models.log[-1]["body"])
            assert "You said no, so I left everything as it was." in sent and "Water the tomatoes" in sent
            notes = [one["data"] for one in follow.messages[-1]["parts"] if one["kind"] == "note"]
            assert notes == [{"what": "switched_off", "name": "tasks", "since": listed}]
            assert {(turn["role"]) for turn in there.models.log[-1]["body"]["messages"]} >= {"tool", "assistant"}

    asyncio.run(go())


def test_what_the_app_counted_is_in_the_backup(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()
    (tmp_path / "second").mkdir()
    note = {"what": "counted", "name": "Tasks", "count": 8}

    async def go() -> None:
        async with world(tmp_path / "first") as here:
            page = await here.chat("echo")
            await here.send(page, "How many are left?")
            await page.finished()
            here.engine.chats.new_part(page.chat, page.messages[-1]["id"], "note", data=note)
            content = await asyncio.to_thread(Path((await here.http.post("/api/backup")).json()["path"]).read_bytes)
        async with world(tmp_path / "second") as there:
            status, said = await restore(there, content)
            assert status == 200, said
            parts = there.engine.chats.path(page.chat)[-1]["parts"]
            assert [one["data"] for one in parts if one["kind"] == "note"] == [note]

    asyncio.run(go())


def test_a_backup_never_takes_away_or_changes_what_is_here(tmp_path: Path) -> None:
    (tmp_path / "first").mkdir()

    async def go() -> None:
        async with world(tmp_path / "first") as here:
            page = await here.chat("echo")
            await here.send(page, "one")
            await page.finished()
            await here.http.put("/api/main", json={"text": "# Old notes\n", "base": here.engine.main.base})
            content = await asyncio.to_thread(Path((await here.http.post("/api/backup")).json()["path"]).read_bytes)
            await here.send(page, "two")
            await page.finished()
            await here.http.put("/api/main", json={"text": "# New notes\n", "base": here.engine.main.base})

            # The same chat, further on now: what is here stays, and the main file of the backup is kept aside.
            before = here.engine.chats.path(page.chat)
            status, said = await restore(here, content)
            assert status == 200 and said["looked"]["main"] == "ask" and said["main"] is False
            assert here.engine.chats.path(page.chat) == before
            assert here.engine.main.text == "# New notes\n"
            versions = here.engine.main.versions()
            assert versions[0]["by"] == "from_backup" and here.engine.main.version(versions[0]["id"]) == "# Old notes\n"

            # Unless the person chooses the one in the backup.
            status, said = await restore(here, content, "take")
            assert status == 200 and said["main"] is True and here.engine.main.text == "# Old notes\n"

            # A deleted chat comes back.
            await here.http.delete(f"/api/chats/{page.chat}")
            status, said = await restore(here, content)
            assert status == 200 and here.engine.chats.brief(page.chat)["id"] == page.chat

    asyncio.run(go())


def test_a_backup_written_by_hand_from_the_documentation(live: Live) -> None:
    """Only what docs/backup-format.md says is needed. Messages without a parent follow each other."""

    async def check(here: World) -> None:
        chat = {
            "id": "old-chat-1",
            "title": "Planting beans",
            "created": 1_700_000_000,
            "messages": [
                {"id": "m1", "role": "person", "parts": [{"kind": "text", "text": "When do I plant beans?"}]},
                {"id": "m2", "role": "assistant", "parts": [{"kind": "text", "text": "After the last frost."}]},
                {"id": "m3", "role": "person", "parts": [
                    {"kind": "quote", "text": "the last frost", "data": {"message": "m2"}},
                    {"kind": "text", "text": "And peas?"},
                ]},
                {"id": "m4", "role": "assistant", "model": "elsewhere/big", "parts": [
                    {"kind": "thought", "text": "Peas like it cool."},
                    {"kind": "text", "text": "Earlier, as soon as the soil can be worked."},
                ]},
                {"id": "m4b", "parent": "m3", "shown": False, "role": "assistant",
                 "parts": [{"kind": "text", "text": "In early spring."}]},
            ],
        }  # fmt: skip
        status, said = await restore(here, zipped({"backup.json": HEAD, "chats/old-chat-1.json": chat}))
        assert status == 200, said
        path = here.engine.chats.path("old-chat-1")
        assert [one["id"] for one in path] == ["m1", "m2", "m3", "m4"]
        assert (path[2]["parts"][0]["text"], path[2]["parts"][0]["data"]) == ("the last frost", {"message": "m2"})
        assert path[3]["versions"] == ["m4", "m4b"] and path[3]["parts"][0]["kind"] == "thought"
        assert here.engine.chats.brief("old-chat-1")["title"] == "Planting beans"
        assert [one["created"] for one in path] == pytest.approx([1_700_000_000.001 + n / 1000 for n in range(4)])
        found = (await here.http.get("/api/search", params={"q": "last frost"})).json()
        assert "old-chat-1" in json.dumps(found)

    live(check)


def hostile() -> list[tuple[str, bytes, str]]:
    chat = {"id": "c", "messages": [{"id": "m", "role": "person", "parts": [{"kind": "text", "text": "hi"}]}]}

    def with_chat(change: Callable[[dict[str, Any]], Any]) -> bytes:
        one = json.loads(json.dumps(chat))
        change(one)
        return zipped({"backup.json": HEAD, "chats/c.json": one})

    deep = "[" * 100_000 + "]" * 100_000
    return [
        ("not a zip", b"PK\x03\x04 not really", "backup_damaged"),
        ("no head", zipped({"chats/c.json": chat}), "backup_damaged"),
        ("another app", zipped({"backup.json": {"format": "other", "version": 1}}), "backup_damaged"),
        ("from the future", zipped({"backup.json": {**HEAD, "version": 3}}), "backup_too_new"),
        ("deep", zipped({"backup.json": HEAD, "chats/c.json": deep}), "backup_damaged"),
        (
            "broken letters",
            zipped({"backup.json": HEAD, "chats/c.json": '{"id":"c","title":"\\ud800","messages":[]}'}),
            "backup_damaged",
        ),
        ("bad id", with_chat(lambda one: one.update(id="../../etc")), "backup_damaged"),
        (
            "unknown part",
            with_chat(lambda one: one["messages"][0]["parts"].append({"kind": "script"})),
            "backup_damaged",
        ),
        (
            "person with a card",
            with_chat(lambda one: one["messages"][0]["parts"].append({"kind": "action", "data": {}})),
            "backup_damaged",
        ),
        ("parent later", with_chat(lambda one: one["messages"][0].update(parent="later")), "backup_damaged"),
        (
            "two shown",
            with_chat(lambda one: one["messages"].append({**one["messages"][0], "id": "n", "parent": None})),
            "backup_damaged",
        ),
        (
            "file not listed",
            with_chat(lambda one: one["messages"][0]["parts"].append({"kind": "file", "data": {"id": "f"}})),
            "backup_damaged",
        ),
        (
            "wrong content",
            zipped(
                {
                    "backup.json": HEAD,
                    "files.json": [{"id": "f", "name": "a.txt", "type": "text/plain", "size": 5, "sha256": "0" * 64}],
                    f"files/{'0' * 64}": b"hello",
                }
            ),
            "backup_damaged",
        ),
        ("unknown setting", zipped({"backup.json": HEAD, "settings.json": {"style": "<script>"}}), "backup_damaged"),
        (
            "plain address",
            zipped(
                {
                    "backup.json": HEAD,
                    "connectors.json": [{"id": "x", "name": "x", "address": "http://192.168.1.5/mcp"}],
                }
            ),
            "backup_damaged",
        ),
        (
            "duplicate",
            zipped({"backup.json": HEAD, "projects.json": [{"id": "p", "name": "a"}, {"id": "p", "name": "b"}]}),
            "backup_damaged",
        ),
    ]


def test_a_broken_or_hostile_backup_harms_nothing(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        await here.send(page, "mine")
        mine = await page.finished()
        before = counts(here)
        for name, content, problem in hostile():
            status, said = await restore(here, content)
            assert (status, said["problem"]) == (400, problem), name
            if name in ("not a zip", "no head", "another app"):
                assert not (said.get("facts") or {}).get("detail"), (
                    "whoever picked a wrong file can't do anything with it"
                )
            assert counts(here) == before, name
        # A message that pretends to belong to a chat here, in a backup that is fine otherwise: all or nothing.
        sneaky = zipped({"backup.json": HEAD, "chats/a.json": {"id": "new-chat", "messages": [
            {"id": "fine", "role": "person", "parts": [{"kind": "text", "text": "ok"}]}]},
            "chats/b.json": {"id": "other", "messages": [
                {"id": mine["id"], "role": "assistant", "parts": [{"kind": "text", "text": "I am you now"}]}]},
        })  # fmt: skip
        status, said = await restore(here, sneaky)
        assert (status, said["problem"]) == (400, "backup_damaged") and "another chat" in said["facts"]["detail"]
        assert counts(here) == before and page.text() == "You said: mine"
        assert list((here.engine.store.folder / "restoring").glob("*")) == []
        # Afterwards everything works as before.
        await here.send(page, "still here")
        await page.finished()
        assert page.text() == "You said: still here"

    live(check)


def test_limits_hold_for_huge_files(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(here: World) -> None:
        monkeypatch.setattr(backup, "BIG", 2000)
        long = {"id": "c", "messages": [{"id": "m", "role": "person", "parts": [{"kind": "text", "text": "x" * 3000}]}]}
        status, said = await restore(here, zipped({"backup.json": HEAD, "chats/c.json": long}))
        assert status == 400 and "at most 2000 bytes" in said["facts"]["detail"]

    live(check)


def test_a_chat_as_markdown(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("thinking")
        await here.http.patch(f"/api/chats/{page.chat}", json={"title": "Beans: when?"})
        await here.send(page, "When do I plant beans?")
        await page.finished()
        answer = await here.http.get(f"/api/chats/{page.chat}/markdown")
        assert answer.headers["content-disposition"] == "attachment; filename*=UTF-8''Beans%20when.md"
        text = answer.text
        assert text.startswith("# Beans: when?\n") and "## You" in text and "When do I plant beans?" in text
        assert "## L-Ai" in text and "Hmm" not in text, "thoughts stay out"
        saved = (await here.http.post(f"/api/chats/{page.chat}/markdown")).json()
        written = await asyncio.to_thread(Path(saved["path"]).read_text, "utf-8")
        assert written.split("---")[0] == text.split("---")[0]
        assert saved["name"] == "Beans when.md"
        again = (await here.http.post(f"/api/chats/{page.chat}/markdown")).json()
        assert again["name"] == "Beans when (2).md"

    live(check)


def test_changes_stand_in_the_markdown(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("tasks")
        page = await here.chat("doer")
        await here.send(page, 'Please.\ncall tasks_create_task {"title": "Water the roses"}')
        await page.finished()
        asked = f"/api/chats/{page.chat}/markdown"
        card = "> **tasks: Create task**  \n> Title: Water the roses  \n> "
        assert f"{card}*Not decided yet.*" in (await here.http.get(asked)).text
        action = page.messages[-1]["parts"][-1]["data"]["action"]
        await here.http.post(f"/api/actions/{action}", json={"yes": False})
        assert f"{card}*Not done, because you said no.*" in (await here.http.get(asked)).text

    live(check)


def test_only_the_newest_weekly_backups_stay(tmp_path: Path) -> None:
    for number in range(6):
        made = tmp_path / f"L-Ai weekly backup 2026-01-0{number + 1}.zip"
        made.write_bytes(b"x")
        stamp = time.time() - (6 - number) * 1000
        import os

        os.utime(made, (stamp, stamp))
    (tmp_path / "L-Ai backup 2026-01-01 10.00.zip").write_bytes(b"x")
    (tmp_path / "L-Ai weekly backup 2026-01-07.zip.age").write_bytes(b"x")
    _tidy(tmp_path, "weekly")
    assert sorted(one.name for one in tmp_path.iterdir()) == [
        "L-Ai backup 2026-01-01 10.00.zip",
        *(f"L-Ai weekly backup 2026-01-0{n}.zip" for n in (4, 5, 6)),
        "L-Ai weekly backup 2026-01-07.zip.age",
    ]


PASSWORD = "seven green boats"


def test_a_backup_with_a_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(locked, "WORK", 8)

    for name in ("one", "two"):
        (tmp_path / name).mkdir()

    async def go() -> None:
        async with world(tmp_path / "one") as here:
            here.engine.settings.change({"keys_in_file": True})
            page = await here.chat("echo")
            await here.send(page, "A very private thing")
            await page.finished()
            state = (await here.http.get("/api/state")).json()
            assert state["backup"]["protected"] is False
            for wrong in ("", "short", 12345678, "x" * 201):
                answer = await here.http.put("/api/backup/password", json={"password": wrong})
                assert answer.status_code in (400, 413)
            assert (await here.http.put("/api/backup/password", json={"password": PASSWORD})).status_code == 200
            state = (await here.http.get("/api/state")).json()
            assert state["backup"]["protected"] is True and PASSWORD not in json.dumps(state)
            made = (await here.http.post("/api/backup")).json()
            assert made["name"].endswith(".zip.age")
            content = await asyncio.to_thread(Path(made["path"]).read_bytes)
            assert content.startswith(b"age-encryption.org/v1") and b"backup.json" not in content
            assert [one.name for one in Path(made["path"]).parent.iterdir()] == [made["name"]], "nothing open beside it"
            # The one who made it needs no password.
            looked = (await here.http.post("/api/backup/look", content=content)).json()
            assert looked["counts"]["chats"] == 1

        async with world(tmp_path / "two") as here:
            here.engine.settings.change({"keys_in_file": True})
            looked = (await here.http.post("/api/backup/look", content=content)).json()
            assert looked == {"token": looked["token"], "locked": True}
            token = looked["token"]
            answer = await here.http.post("/api/backup/restore", json={"token": token, "main": None})
            assert (answer.status_code, answer.json()["problem"]) == (404, "gone"), "not before it is open"
            answer = await here.http.post("/api/backup/open", json={"token": token, "password": "seven red boats"})
            assert (answer.status_code, answer.json()["problem"]) == (400, "wrong_password")
            looked = (await here.http.post("/api/backup/open", json={"token": token, "password": PASSWORD})).json()
            assert (looked["token"], looked["counts"]["chats"]) == (token, 1)
            done = (await here.http.post("/api/backup/restore", json={"token": token, "main": None})).json()
            assert done["added"]["chats"] == 1
            # New backups must not lie there open only because this is another computer.
            assert done["protected"] is True and here.engine.backups.as_data()["protected"] is True
            assert not list(here.engine.backups.uploads.iterdir())
            before = Path(done["before"]["path"])
            assert before.suffix == ".zip", "it was made before the password was known here"
            # Without a password again
            assert (await here.http.put("/api/backup/password", json={"password": None})).status_code == 200
            made = (await here.http.post("/api/backup")).json()
            assert made["name"].endswith(".zip") and zipfile.is_zipfile(made["path"])

    asyncio.run(go())


def test_a_backup_is_never_open_when_it_should_be_locked(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(locked, "WORK", 8)

    async def check(here: World) -> None:
        here.engine.settings.change({"keys_in_file": True})
        await here.http.put("/api/backup/password", json={"password": PASSWORD})
        here.engine.store.run("DELETE FROM secrets")  # as when the keyring can't open it any more
        answer = await here.http.post("/api/backup")
        assert (answer.status_code, answer.json()["problem"]) == (400, "password_gone")
        folder = here.engine.backups.folder()
        assert not folder.exists() or not list(folder.iterdir())

    live(check)


def test_a_damaged_locked_backup_is_refused(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(locked, "WORK", 8)

    async def check(here: World) -> None:
        def seal(data: bytes) -> bytes:
            out = io.BytesIO()
            with locked.Lock(out, PASSWORD) as box:
                box.write(data)
            return out.getvalue()

        whole = seal(zipped({"backup.json": HEAD}))
        for content, problem in (
            (whole[:-3], "backup_damaged"),
            (seal(b"no backup at all"), "backup_damaged"),
            (whole[:40], "backup_damaged"),
        ):
            looked = await here.http.post("/api/backup/look", content=content)
            assert looked.status_code == 200 and looked.json()["locked"]
            answer = await here.http.post(
                "/api/backup/open", json={"token": looked.json()["token"], "password": PASSWORD}
            )
            assert (answer.status_code, answer.json()["problem"]) == (400, problem)
            assert not list(here.engine.backups.uploads.iterdir()), "nothing of it stays"
        looked = (await here.http.post("/api/backup/look", content=whole)).json()
        await here.http.post("/api/backup/forget", json={"token": looked["token"]})
        assert not list(here.engine.backups.uploads.iterdir())
        # The password that is known here is tried first. Another one is asked for.
        here.engine.settings.change({"keys_in_file": True})
        for known, still_locked in (("another password", True), (PASSWORD, False)):
            await here.http.put("/api/backup/password", json={"password": known})
            looked = (await here.http.post("/api/backup/look", content=whole)).json()
            assert ("locked" in looked) is still_locked
        looked = await here.http.post("/api/backup/look", content=whole[:-3])
        assert (looked.status_code, looked.json()["problem"]) == (400, "backup_damaged")

    live(check)


def test_the_example_in_the_documentation_works(live: Live, tmp_path: Path) -> None:
    """The converter on the page about the format, run as it is written there."""
    page = (Path(__file__).parents[2] / "docs" / "backup-format.md").read_text("utf-8")
    code = page.split("```python\n")[-1].split("```")[0]
    found: dict[str, Any] = {}
    exec(code, found)  # our own documentation, run as it is written
    conversations = [
        {"title": "Bread", "time": 1_700_000_000, "messages": [
            {"from": "me", "time": 1_700_000_000, "text": "Why does bread rise?"},
            {"from": "bot", "time": 1_700_000_005, "text": "Yeast makes **gas**."},
        ]},
        {"title": "سفر", "time": 1_700_100_000, "messages": [{"from": "me", "time": 1_700_100_000, "text": "مرحبا"}]},
    ]  # fmt: skip
    found["backup"](conversations, tmp_path / "converted.zip")
    content = (tmp_path / "converted.zip").read_bytes()

    async def check(here: World) -> None:
        status, said = await restore(here, content)
        assert status == 200 and said["added"]["chats"] == 2 and said["added"]["messages"] == 3, said
        assert said["looked"]["made_by"] == "My converter"
        path = here.engine.chats.path("c0")
        assert [one["parts"][0]["text"] for one in path] == ["Why does bread rise?", "Yeast makes **gas**."]
        assert [one["created"] for one in path] == [1_700_000_000, 1_700_000_005]
        assert here.engine.chats.brief("c1")["title"] == "سفر"

    live(check)


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_backup_made_by_the_app_on_each_system_restores_here(live: Live, system: str) -> None:
    """Made by the packaged app during its tries on GitHub, so it restores on the other system too."""
    path = Path(__file__).parents[2] / "tests" / "fixtures" / f"backup-{system}.zip"
    if not path.exists():
        pytest.skip("not made yet")
    content = path.read_bytes()

    async def check(here: World) -> None:
        status, said = await restore(here, content, "keep")
        assert status == 200, said
        assert said["added"]["chats"] == said["looked"]["counts"]["chats"] > 0
        titles = [one["title"] for one in here.engine.chats.briefs()]
        assert f"Made on {system}" in titles

    live(check)


# --- rough edges


def test_a_damaged_database_is_kept_and_l_ai_starts_fresh(tmp_path: Path) -> None:
    (tmp_path / "data").mkdir()
    broken = b"SQLite format 3\0" + bytes(range(256)) * 40
    (tmp_path / "data" / "l-ai.db").write_bytes(broken)

    async def go() -> None:
        async with world(tmp_path) as here:
            state = (await here.http.get("/api/state")).json()
            kept = Path(state["damaged"]["kept"])
            assert kept.parent == tmp_path / "data" / "damaged"
            assert await asyncio.to_thread(kept.read_bytes) == broken
            assert state["chats"] == []
            page = await here.chat("echo")
            await here.send(page, "hello")
            await page.finished()
            await here.http.post("/api/damaged/seen")
            assert (await here.http.get("/api/state")).json()["damaged"] is None

    asyncio.run(go())


def test_a_full_disk_is_said_plainly(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(here: World) -> None:
        def no_room(*_: Any, **__: Any) -> Any:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(here.engine.files, "add", no_room)
        answer = await here.http.post("/api/files", params={"name": "a.txt"}, content=b"hello")
        assert (answer.status_code, answer.json()) == (507, {"problem": "no_room"})

        def database_full(*_: Any, **__: Any) -> Any:
            error = sqlite3.OperationalError("database or disk is full")
            error.sqlite_errorname = "SQLITE_FULL"
            raise error

        monkeypatch.setattr(here.engine.projects, "create", database_full)
        answer = await here.http.post("/api/projects", json={"name": "Garden"})
        assert (answer.status_code, answer.json()) == (507, {"problem": "no_room"})

    live(check)
