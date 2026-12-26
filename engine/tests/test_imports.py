"""Chats from the files that ChatGPT and Claude give to a person who asks for their data."""

import asyncio
import io
import json
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from l_ai import imports

Live = Callable[[Check], None]
PICTURE = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (30).to_bytes(4) + (20).to_bytes(4) + bytes(9)
START = 1_700_000_000.0


def zipped(entries: dict[str, Any]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as box:
        for name, value in entries.items():
            box.writestr(name, value if isinstance(value, (str, bytes)) else json.dumps(value))
    return data.getvalue()


def node(id: str, parent: str | None, role: str = "", parts: Any = None, **more: Any) -> dict[str, Any]:
    """One entry of a `mapping`, as ChatGPT writes it."""
    message = None
    if role:
        kind = more.pop("content_type", "text")
        message = {
            "id": id, "author": {"role": role, "name": None, "metadata": {}}, "create_time": START + len(id),
            "content": {"content_type": kind, "parts": parts if isinstance(parts, list) else [parts]},
            "status": "finished_successfully", "weight": 1.0, "metadata": {}, "recipient": "all", **more,
        }  # fmt: skip
    return {"id": id, "message": message, "parent": parent, "children": []}


def gpt(id: str, nodes: list[dict[str, Any]], current: str, title: str | None = "Bread", **more: Any) -> dict[str, Any]:
    for one in nodes:
        one["children"] = [other["id"] for other in nodes if other["parent"] == one["id"]]
    return {
        "id": id, "conversation_id": id, "title": title, "create_time": START, "update_time": START + 60,
        "mapping": {one["id"]: one for one in nodes}, "current_node": current, "is_archived": False, **more,
    }  # fmt: skip


def bread(**more: Any) -> dict[str, Any]:
    """With an answer that was asked for twice, and a question that was changed."""
    return gpt("c-bread", [
        node("root", None),
        node("system", "root", "system", "", weight=0.0, metadata={"is_visually_hidden_from_conversation": True}),
        node("about", "system", "user", "", content_type="user_editable_context"),
        node("q1", "about", "user", "How long does bread rise?"),
        node("a1-old", "q1", "assistant", "An hour."),
        node("a1-think", "q1", "assistant", "", content_type="thoughts"),
        node("a1", "a1-think", "assistant", "Two hours, until it has \ue200cite\ue202turn0search0\ue201doubled."),
        node("q2-old", "a1", "user", "And in a cold kitchen?"),
        node("a2-old", "q2-old", "assistant", "Four."),
        node("q2", "a1", "user", "And in the fridge?"),
        node("a2-call", "q2", "assistant", "search(...)", recipient="web", content_type="code"),
        node("a2-found", "a2-call", "tool", "a page"),
        node("a2-first", "a2-found", "assistant", "Overnight."),
        node("a2", "a2-first", "assistant", "It tastes better, too."),
    ], "a2", **more)  # fmt: skip


async def bring(here: World, content: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    looked = (await here.http.post("/api/import/look", content=content)).raise_for_status().json()
    return looked, (await here.http.post("/api/import", json={"token": looked["token"]})).raise_for_status().json()


async def chats(here: World) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = (await here.http.get("/api/state")).raise_for_status().json()["chats"]
    return found


async def read(here: World, chat: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = (await here.http.get(f"/api/chats/{chat}")).raise_for_status().json()["messages"]
    return found


def said(messages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [
        (one["role"], "|".join(part["text"] for part in one["parts"] if part["kind"] == "text")) for one in messages
    ]


def test_chats_of_chatgpt(live: Live) -> None:
    async def check(here: World) -> None:
        content = zipped({"conversations.json": [bread()], "user.json": {"email": "kim@example.org"}, "chat.html": "x"})
        looked, done = await bring(here, content)
        assert {key: looked[key] for key in ("source", "chats", "messages", "files", "here", "left")} == {
            "source": "ChatGPT", "chats": 1, "messages": 7, "files": 0, "here": 0, "left": 0,
        }  # fmt: skip
        assert looked["first"] == START and looked["last"] == START + 60
        assert done == {"chats": 1, "messages": 7, "files": 0, "missing": 0, "stopped": False}
        [chat] = await chats(here)
        assert chat["title"] == "Bread" and chat["updated"] == START + 60 and not chat["archived"]
        shown = await read(here, chat["id"])
        assert said(shown) == [
            ("person", "How long does bread rise?"),
            ("assistant", "Two hours, until it has doubled."),
            ("person", "And in the fridge?"),
            ("assistant", "Overnight.\n\nIt tastes better, too."),
        ]
        assert [len(one["versions"]) for one in shown] == [1, 2, 2, 1]
        # What was said in another version is there too, and can be found.
        [other] = set(shown[2]["versions"]) - {shown[2]["id"]}
        (await here.http.post(f"/api/messages/{other}/show")).raise_for_status()
        assert said(await read(here, chat["id"]))[2:] == [("person", "And in a cold kitchen?"), ("assistant", "Four.")]
        found = (await here.http.get("/api/search", params={"q": "overnight"})).json()
        assert [one["chat"] for one in found["messages"]] == [chat["id"]]

    live(check)


def test_twice_adds_nothing_twice_and_later_only_what_is_new(live: Live) -> None:
    async def check(here: World) -> None:
        await bring(here, zipped({"conversations.json": [bread()]}))
        [chat] = await chats(here)
        await here.http.patch(f"/api/chats/{chat['id']}", json={"title": "My bread"})
        looked, done = await bring(here, zipped({"conversations.json": [bread()]}))
        assert looked["here"] == 1 and done["chats"] == done["messages"] == 0
        later = bread()
        later["mapping"]["q3"] = node("q3", "a2", "user", "And with rye?")
        later["mapping"]["a3"] = node("a3", "q3", "assistant", "Longer.")
        later["current_node"] = "a3"
        more = gpt("c-rye", [node("r", None), node("q", "r", "user", "What is rye?")], "q", title="Rye")
        # A large export comes in several files.
        looked, done = await bring(here, zipped({"conversations-000.json": [later], "conversations-001.json": [more]}))
        assert (looked["chats"], looked["here"]) == (2, 1)
        assert done == {"chats": 1, "messages": 3, "files": 0, "missing": 0, "stopped": False}
        assert {one["title"] for one in await chats(here)} == {"My bread", "Rye"}
        assert said(await read(here, chat["id"]))[-1] == ("assistant", "Longer.")

    live(check)


def test_pictures_and_files_come_along(live: Live) -> None:
    async def check(here: World) -> None:
        pointer = {"content_type": "image_asset_pointer", "asset_pointer": "file-service://file-Cat1", "width": 30}
        drawn = {**pointer, "asset_pointer": "sediment://file_00ab", "metadata": {"dalle": {"prompt": "a dog"}}}
        looked_at = {**pointer, "asset_pointer": "sediment://file_00ff"}  # a page of a file that it searched
        attached = [
            {"id": "file-Cat1", "name": "cat.png", "mime_type": "image/png"},
            {"id": "file-List2", "name": "list.txt", "mime_type": "text/plain"},
            {"id": "file-Gone3", "name": "gone.pdf"},
        ]
        chat = gpt("c", [
            node("r", None),
            node("q", "r", "user", [pointer, "Draw a dog for it."], content_type="multimodal_text",
                 metadata={"attachments": attached}),
            node("t", "q", "tool", [drawn], content_type="multimodal_text"),
            node("t2", "t", "tool", [looked_at], content_type="multimodal_text"),
            node("a", "t2", "assistant", "Here it is."),
        ], "a")  # fmt: skip
        content = zipped({
            "conversations.json": [chat], "file-Cat1-cat.png": PICTURE, "file-List2-list.txt": "Milk, bread",
            "dalle-generations/file_00ab-dog.webp": b"RIFF\x04\0\0\0WEBPnothing",
            "c/image/file_00ff-page.png": PICTURE,
        })  # fmt: skip
        looked, done = await bring(here, content)
        assert looked["files"] == 3
        assert (done["files"], done["missing"]) == (2, 2)  # the picture of the dog is broken
        [found] = await chats(here)
        question, answer = await read(here, found["id"])
        assert [(one["kind"], one["text"]) for one in question["parts"]] == [
            ("file", "cat.png"), ("file", "list.txt"), ("text", "Draw a dog for it.\n\n[File: gone.pdf]"),
        ]  # fmt: skip
        assert said([answer]) == [("assistant", "Here it is.\n\n[File: dog.webp]")]
        file = question["parts"][0]["data"]["id"]
        assert (await here.http.get(f"/api/files/{file}")).content == PICTURE
        await bring(here, content)
        assert here.engine.store.one("SELECT count(*) AS count FROM files")["count"] == 2  # type: ignore[index]

    live(check)


def test_a_picture_that_was_made_stands_in_the_reply(live: Live) -> None:
    async def check(here: World) -> None:
        drawn = {"content_type": "image_asset_pointer", "asset_pointer": "sediment://file_00ab",
                 "metadata": {"generation": {"gen_id": "x"}}}  # fmt: skip
        nodes = [
            node("q", None, "user", "Draw a dog."),
            node("t", "q", "tool", [drawn], content_type="multimodal_text"),
        ]
        await bring(here, zipped({"conversations.json": [gpt("c", nodes, "t")], "file_00ab-dog.png": PICTURE}))
        [chat] = await chats(here)
        [part] = (await read(here, chat["id"]))[1]["parts"]
        assert (part["kind"], part["text"], part["data"]["kind"]) == ("file", "dog.png", "image")
        # Such a chat can go on, be saved as text, and be put into a backup and back.
        page = await here.follow(chat["id"])
        await here.http.patch(f"/api/chats/{chat['id']}", json={"model": "fake-openai/echo"})
        await here.send(page, "Thank you")
        await page.finished()
        assert "dog.png" in (await here.http.get(f"/api/chats/{chat['id']}/markdown")).text
        made = (await here.http.post("/api/backup")).raise_for_status().json()
        content = await asyncio.to_thread(Path(made["path"]).read_bytes)
        await here.http.delete(f"/api/chats/{chat['id']}")
        (await here.http.delete("/api/deleted")).raise_for_status()
        with zipfile.ZipFile(io.BytesIO(content)) as box:
            assert json.loads(box.read("backup.json"))["version"] == 2, "older versions of L-Ai refuse it"
        looked = (await here.http.post("/api/backup/look", content=content)).raise_for_status().json()
        answer = await here.http.post("/api/backup/restore", json={"token": looked["token"], "main": None})
        answer.raise_for_status()
        assert (await read(here, chat["id"]))[1]["parts"][0]["kind"] == "file"

    live(check)


def claude(**more: Any) -> dict[str, Any]:
    def one(id: str, sender: str, text: str, parent: str | None = None, **more: Any) -> dict[str, Any]:
        found = {"uuid": id, "sender": sender, "text": text, "created_at": "2025-03-04T10:00:00.000000Z",
                 "content": [{"type": "text", "text": text}], "attachments": [], "files": [], **more}  # fmt: skip
        return found | ({"parent_message_uuid": parent} if parent else {})

    start = "00000000-0000-4000-8000-000000000000"
    return {
        "uuid": "k-tea", "name": "Tea", "summary": "", "account": {"uuid": "x"},
        "created_at": "2025-03-04T10:00:00Z", "updated_at": "2025-03-05T10:00:00.5+00:00",
        "chat_messages": [
            one("m1", "human", "What does this say?", start, files=[{"file_uuid": "f", "file_name": "photo.jpg"}],
                attachments=[{"file_name": "tea.docx", "file_type": "docx", "extracted_content": "Green tea: 80 °C"}]),
            one("m2", "assistant", "This block is not supported", "m1", content=[
                {"type": "thinking", "thinking": "Hm."}, {"type": "text", "text": "Green tea needs"},
                {"type": "tool_use", "name": "search", "input": {}}, {"type": "tool_result", "content": []},
                {"type": "text", "text": "80 °C."}]),
            one("m3", "human", "And black tea?", "m2"),
            one("m4", "assistant", "95 °C.", "m3"),
            one("m5", "assistant", "Boiling water.", "m3"),
        ],
        **more,
    }  # fmt: skip


def test_chats_of_claude(live: Live) -> None:
    async def check(here: World) -> None:
        empty = {**claude(), "uuid": "k-empty", "name": "", "chat_messages": []}
        looked, done = await bring(here, zipped({"data/conversations.json": [claude(), empty], "projects.json": []}))
        assert (looked["source"], looked["chats"], looked["files"]) == ("Claude", 1, 1)
        assert done == {"chats": 1, "messages": 5, "files": 1, "missing": 1, "stopped": False}
        [chat] = await chats(here)
        assert chat["title"] == "Tea"
        shown = await read(here, chat["id"])
        assert said(shown) == [
            ("person", "What does this say?\n\n[File: photo.jpg]"),
            ("assistant", "Green tea needs\n\n80 °C."),
            ("person", "And black tea?"),
            ("assistant", "Boiling water."),
        ]
        assert shown[0]["parts"][0]["text"] == "tea.docx.txt" and len(shown[3]["versions"]) == 2
        # Older exports say nothing about what follows what.
        old = claude(uuid="k-old")
        for one in old["chat_messages"]:
            del one["parent_message_uuid"], one["content"]
        await bring(here, json.dumps([old]).encode())  # and somebody may have unpacked the file
        [other] = [one for one in await chats(here) if one["id"] != chat["id"]]
        assert said(await read(here, other["id"]))[-1] == ("assistant", "95 °C.\n\nBoiling water.")

    live(check)


def test_what_cant_be_understood(live: Live) -> None:
    async def check(here: World) -> None:
        for content, code in (
            (b"nothing of the kind", "import_unknown"),
            (zipped({"notes.txt": "Hello"}), "import_unknown"),
            (zipped({"conversations.json": {"a": 1}}), "import_unknown"),
            (zipped({"conversations.json": [{"what": "ever"}]}), "import_unknown"),
            (zipped({"conversations.json": '[{"mapping": {}}, {"map'}), "import_damaged"),
            (zipped({"conversations.json": '[{"mapping": ' + "[" * 200_000}), "import_damaged"),
        ):
            answer = await here.http.post("/api/import/look", content=content)
            assert (answer.status_code, answer.json()["problem"]) == (400, code), content[:40]
        assert (await here.http.post("/api/import", json={"token": "a" * 24})).status_code == 404
        assert not list((here.engine.store.folder / "restoring").iterdir())

    live(check)


def test_odd_chats_dont_stop_the_others(live: Live) -> None:
    async def check(here: World) -> None:
        circle = gpt("c-circle", [node("a", "b", "user", "x"), node("b", "a", "user", "y")], "a")
        odd = gpt("c-odd", [
            node("q", None, "user", ["Broken \ud83d letter", None, {"text": "and a voice"}, 7]),
            node("q2", "q", "user", "No answer came."),
            node("call", "q2", "assistant", "{}", recipient="canmore.create_textdoc"),
            node("q3", "call", "user", "Thanks"),
        ], "nowhere", title=None, create_time="soon", update_time=None)  # fmt: skip
        entries = [circle, odd, {"mapping": 5}, "what", {"other": 1}]
        looked, done = await bring(here, zipped({"conversations.json": entries}))
        assert (looked["chats"], looked["left"], done["chats"]) == (1, 4, 1)
        [chat] = await chats(here)
        shown = await read(here, chat["id"])
        assert [one["role"] for one in shown] == ["person", "assistant", "person", "assistant", "person"]
        assert "and a voice" in said(shown)[0][1] and shown[1]["state"] == "stopped"
        assert said(shown)[3][1].startswith("[") and said(shown)[4] == ("person", "Thanks")

    live(check)


def test_it_can_be_stopped_and_goes_on_later(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    add = imports.Imports._add

    async def slowly(self: imports.Imports, *values: Any) -> None:
        await asyncio.sleep(0.01)
        await add(self, *values)

    async def check(here: World) -> None:
        many = [
            gpt(f"c-{n}", [node("q", None, "user", f"Question {n}"), node("a", "q", "assistant", "Yes.")], "a")
            for n in range(300)
        ]
        content = zipped({"conversations.json": many})
        looked = (await here.http.post("/api/import/look", content=content)).json()
        monkeypatch.setattr(imports.Imports, "_add", slowly)
        going = asyncio.create_task(here.http.post("/api/import", json={"token": looked["token"]}))
        while not (state := (await here.http.get("/api/state")).json()["importing"]) or not state["done"]:
            await asyncio.sleep(0.005)
        assert state["of"] == 300
        assert (await here.http.post("/api/import", json={"token": looked["token"]})).status_code == 409
        (await here.http.post("/api/import/stop")).raise_for_status()
        done = (await going).raise_for_status().json()
        assert done["stopped"] and 0 < done["chats"] < 300
        monkeypatch.setattr(imports.Imports, "_add", add)
        assert (await here.http.get("/api/state")).json()["importing"] is None
        _, rest = await bring(here, content)
        assert rest["chats"] == 300 - done["chats"] and len(await chats(here)) == 300

    live(check)


@pytest.mark.parametrize("step", [1, 7, 64, 1 << 20])
def test_one_chat_after_the_other(step: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A list can be larger than the memory, so it is never read as a whole."""
    monkeypatch.setattr(imports, "STEP", step)
    wanted = [{"a": 'ü " ] }'}, {"b": [1, {"c": "}{"}]}, {}, {"d": "🙂" * 40}]
    text = json.dumps(wanted, ensure_ascii=False, indent=1)
    assert list(imports.each(io.BytesIO(b"\xef\xbb\xbf" + text.encode()))) == wanted
    assert list(imports.each(io.BytesIO(b" [ ] "))) == []
    for broken in ("", "[", '[{"a": 1}', '[{"a": 1} {"b": 2}]', '[{"a": 1},]', "[1", text[:-20]):
        with pytest.raises(imports.Broken):
            list(imports.each(io.BytesIO(broken.encode())))
