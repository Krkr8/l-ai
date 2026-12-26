"""The tools that L-Ai brings along: the web, a folder of the person, and what the computer has."""

import contextlib
import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import World
from l_ai import builtin, computer
from l_ai.builtin import COMPUTER, FILES, WEB
from l_ai.own import NotThere
from l_ai.own.folder import PART, Folder

Live = Callable[[Any], None]


def cards(page: Any) -> list[Any]:
    return [part["data"] for part in page.messages[-1]["parts"] if part["kind"] == "action"]


def sent(here: World, at: int = -1) -> str:
    return json.dumps(here.models.log[at]["body"], ensure_ascii=False)


def offered(here: World) -> set[str]:
    return {one["function"]["name"] for one in here.models.log[-1]["body"].get("tools", [])}


async def play(here: World, text: str, *scenes: dict[str, Any]) -> Any:
    here.models.orders = json.dumps(scenes)
    page = await here.chat("plays")
    await here.send(page, text)
    await page.finished()
    return page


def test_the_model_sees_what_the_computer_has(live: Live) -> None:
    async def check(here: World) -> None:
        look = {"call": ["look_at_computer", {}]}
        page = await play(here, "What are the specs of my PC?", look, {"say": "It has these."})
        assert page.text() == "It has these."
        (card,) = cards(page)
        assert (card["state"], card["tool"], card["connector"]) == ("done", "look_at_computer", COMPUTER)
        told = sent(here)
        for word in ("Processor: ", "Memory: "):
            assert word in told, word
        for word in ("Qwen3.5", "GGUF", "which AI models"):
            assert word not in told, f"nobody asked for models, but it was told: {word}"
        assert "models_for_computer" not in offered(here)
        assert Path.home().name not in told.split("<result", 1)[1], "no names of the person"
        await here.http.patch(f"/api/connectors/{COMPUTER}", json={"on": False})
        await here.send(page, "And my PC now?")
        await page.finished()
        assert "look_at_computer" not in offered(here)
        assert "see what their computer has (they can switch that on" in sent(here)

    live(check)


def test_which_models_run_is_told_only_when_asked(live: Live) -> None:
    async def check(here: World) -> None:
        page = await play(here, "What models can my PC run?", {"call": ["models_for_computer", {}]}, {"say": "A few."})
        (card,) = cards(page)
        assert (card["state"], card["tool"], card["connector"]) == ("done", "models_for_computer", COMPUTER)
        told = sent(here)
        for word in ("Memory: ", "Qwen3.5 4B", "Which other models can run here", 'writes this answer is \\"plays\\"'):
            assert word in told, word

    live(check)


def test_the_web_is_searched_after_an_order_or_a_yes(live: Live) -> None:
    async def check(here: World) -> None:
        search = {"call": ["search_web", {"query": "when to sow beans"}]}
        read = {"call": ["read_page", {"address": "https://example.org/beans"}]}
        page = await play(here, "Search the web for when to sow beans", search, read, {"say": "In May."})
        assert page.text() == "In May." and [one["state"] for one in cards(page)] == ["done", "done"]
        assert [one["values"] for one in here.connectors.calls] == [
            {"objective": "when to sow beans", "search_queries": ["when to sow beans"]},
        ], "the page itself was read by this computer"
        assert "sow them in May" in sent(here) and "warm soil of 10 degrees" in sent(here)
        assert "Menu" not in sent(here)

        page = await play(here, "When are beans sown?", search, read, {"say": "In May."})
        (card,) = cards(page)
        assert card["state"] == "asking" and len(here.connectors.calls) == 1, "nobody asked for a search"
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "In May.")
        assert [one["state"] for one in cards(page)] == ["done", "done"], "a page that was found needs no second yes"

    live(check)


def test_a_page_that_the_person_names_is_read_at_once(live: Live) -> None:
    async def check(here: World) -> None:
        read = {"call": ["read_page", {"address": "https://example.org/beans"}]}
        page = await play(here, "What does example.org/beans say?", read, {"say": "Warm soil."})
        assert cards(page)[0]["state"] == "done"
        other = {"call": ["read_page", {"address": "https://example.org/beans/more"}]}
        page = await play(here, "What does example.org/beans say?", other, {"say": "Warm soil."})
        assert cards(page)[0]["state"] == "asking", "that is another page"
        inside = {"call": ["read_page", {"address": "http://192.168.1.1/admin"}]}
        page = await play(here, "What does http://192.168.1.1/admin say?", inside, {"say": "I can't."})
        assert cards(page)[0]["state"] == "refused" and not here.connectors.calls

    live(check)


def test_another_search_helps_out(live: Live) -> None:
    async def check(here: World) -> None:
        here.connectors.busy = True
        search = {"call": ["search_web", {"query": "when to sow beans"}]}
        page = await play(here, "Search the web for when to sow beans", search, {"say": "In May."})
        assert page.text() == "In May." and cards(page)[0]["state"] == "done"
        assert [list(one["values"]) for one in here.connectors.calls] == [["query", "objective", "numResults"]]
        assert "sow them in May" in sent(here) and "Published: N/A" not in sent(here)

    live(check)


def test_a_page_that_shows_nothing_is_read_by_a_service(live: Live) -> None:
    async def check(here: World) -> None:
        read = {"call": ["read_page", {"address": "https://example.org/empty"}]}
        await play(here, "What does example.org/empty say?", read, {"say": "Sun."})
        assert "beans like the sun" in sent(here)
        away = {"call": ["read_page", {"address": "https://example.org/away"}]}
        page = await play(here, "What does example.org/away say?", away, {"say": "I can't."})
        assert cards(page)[0]["state"] == "refused", "it leads to the person's own network"

    live(check)


def test_a_reminder_is_set_at_once_when_the_person_wants_it(live: Live) -> None:
    async def check(here: World) -> None:
        order = {"call": ["set_reminder", {"text": "Call Kim", "in_minutes": 20}]}
        page = await play(here, "Remind me in 20 minutes to call Kim", order, {"say": "I'll remind you."})
        (card,) = cards(page)
        assert (card["state"], card["changes"]) == ("done", True) and page.text() == "I'll remind you."
        (one,) = (await here.http.get("/api/state")).json()["reminders"]
        assert (one["text"], one["told"], one["chat"]) == ("Call Kim", False, page.chat)
        assert "It is " in sent(here), "it knows the time"

        page = await play(here, "What do I need for a cake? A timer maybe?", {"say": "Eggs."})
        page = await play(here, "Nice weather, tell me about bread", order, {"say": "Bread."})
        assert not cards(page), "nobody spoke of reminders, so there is no such tool"

        rows = "reminders"
        here.engine.store.run(f"UPDATE {rows} SET at = '2020-01-01 08:00:00'")
        here.engine.reminders.look()
        assert here.noticed == [("Reminder from 08:00", "Call Kim", one["chat"])]
        await here.http.post(f"/api/reminders/{one['id']}", json={"later": True})
        assert not (await here.http.get("/api/state")).json()["reminders"][0]["told"]

        listed, gone = {"call": ["list_reminders", {}]}, {"call": ["remove_reminder", {"id": one["id"]}]}
        page = await play(here, "Delete my reminder about Kim", listed, gone, {"say": "It is gone."})
        looked, card = cards(page)
        assert (looked["state"], card["state"], card["meant"]) == ("done", "asking", {"id": "Call Kim"})
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "It is gone.")
        assert (await here.http.get("/api/state")).json()["reminders"] == []

    live(check)


def test_a_file_is_saved_after_a_yes(live: Live) -> None:
    async def check(here: World) -> None:
        order = {"call": ["save_file", {"name": "../shopping", "text": "milk\nbread"}]}
        page = await play(here, "Save this list as a file: milk, bread", order, {"say": "Saved."})
        (card,) = cards(page)
        assert (card["state"], card["input"]["name"]) == ("asking", "shopping.md")
        where = Path(card["folder"])
        assert not list(where.parent.glob("L-Ai"))
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "Saved.")
        assert (where / "shopping.md").read_text() == "milk\nbread\n"
        assert (await here.http.patch("/api/connectors/l-ai-save", json={"folder": "nowhere"})).status_code == 400
        other = where.parent / "other"
        other.mkdir()
        await here.http.patch("/api/connectors/l-ai-save", json={"folder": str(other)})
        about = {one["id"]: one for one in here.engine.connectors.all()}["l-ai-save"]
        assert (about["folder"], about["on"]) == (str(other), True)

    live(check)


def test_the_calendar_is_read_from_its_link(live: Live) -> None:
    async def check(here: World) -> None:
        here.engine.store.set("keys_in_file", True)  # tests never touch the keyring
        at = "/api/connectors/l-ai-calendar"
        link = f"{here.connector_home}/calendar/home.ics"
        assert (await here.http.patch(at, json={"on": True})).json()["problem"] == "no_calendar"
        for wrong, why in (
            ("nonsense", "link"),
            (link.replace("home", "gone"), "gone"),
            (link.split("/cal")[0] + "/html", "none"),
        ):
            assert (await here.http.patch(at, json={"link": wrong})).json()["problem"] == f"calendar_{why}"
        assert (await here.http.patch(at, json={"link": link})).status_code == 200
        about = {one["id"]: one for one in here.engine.connectors.all()}["l-ai-calendar"]
        assert (about["on"], about["link"], about["local_only"]) == (True, "127.0.0.1", True)
        state = (await here.http.get("/api/state")).text
        assert "home.ics" not in state, "the link is a secret"
        await here.http.patch(at, json={"local_only": False})
        look = {"call": ["look_at_calendar", {"from": "tomorrow", "to": "tomorrow"}]}
        page = await play(here, "What do I have tomorrow?", look, {"say": "The dentist, at 9:30."})
        assert page.text() == "The dentist, at 9:30." and "Harbour street" in sent(here)
        assert cards(page)[0]["input"]["from"] != "tomorrow"
        await here.http.patch(at, json={"link": None})
        about = {one["id"]: one for one in here.engine.connectors.all()}["l-ai-calendar"]
        assert (about["on"], about["link"]) == (False, None)

    live(check)


def test_the_weather_of_a_place_that_was_named(live: Live) -> None:
    async def check(here: World) -> None:
        look = {"call": ["look_at_weather", {"place": "Lisbon"}]}
        page = await play(here, "Will it rain in Lisbon tomorrow?", look, {"say": "Yes, a little."})
        assert cards(page)[0]["state"] == "done" and "light rain" in sent(here)
        nowhere = {"call": ["look_at_weather", {"place": "Nowhere"}]}
        page = await play(here, "How is the weather in Nowhere?", nowhere, {"say": "I found no such place."})
        assert cards(page)[0]["state"] == "refused" and "No place called" in sent(here)

    live(check)


def test_earlier_chats_are_found(live: Live) -> None:
    async def check(here: World) -> None:
        old = await play(here, "The boat trip starts in Porto", {"say": "Lovely, Porto it is."})
        secret = await play(here, "My garage code for the boat trip is 4711", {"say": "Noted, 4711."})
        search = {"call": ["search_chats", {"words": "boat trip"}]}
        page = await play(here, "What did we say about the boat trip?", search, {"say": "I can't know."})
        assert not cards(page), "chats stay with the models on this computer"
        await here.http.patch("/api/connectors/l-ai-chats", json={"local_only": False})
        here.engine.store.run("UPDATE messages SET private = 1 WHERE chat = ? AND role = 'assistant'", secret.chat)
        page = await play(here, "What did we say about the boat trip?", search, {"say": "It starts in Porto."})
        assert cards(page)[0]["state"] == "done"
        assert old.chat in sent(here) and "4711" not in sent(here), "a private chat never goes to a cloud"
        read = {"call": ["read_chat", {"chat_id": old.chat}]}
        await play(here, "What did we say about the boat trip in our last chat?", read, {"say": "Porto."})
        assert "Lovely, Porto it is." in sent(here)
        other = {"call": ["read_chat", {"chat_id": secret.chat}]}
        page = await play(here, "What did we say in our last chat?", other, {"say": "I can't see that."})
        assert cards(page)[0]["state"] == "refused"

    live(check)


def test_the_screen_is_shown_after_a_yes(live: Live) -> None:
    async def check(here: World) -> None:
        from PIL import Image

        from l_ai.pictures import smaller

        assert here.engine.connectors.own
        here.engine.connectors.own.picture = lambda: smaller(Image.new("RGBA", (3200, 1800), "teal"))
        await here.http.patch("/api/connectors/l-ai-screen", json={"local_only": False})
        look = {"call": ["look_at_screen", {}]}
        page = await play(here, "What is on my screen?", look, {"say": "A lot of teal."})
        (card,) = cards(page)
        assert (card["state"], card["why"]) == ("asking", {"what": "screen"}) and "image_url" not in sent(here)
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "A lot of teal.")
        (card,) = cards(page)
        (picture,) = card["pictures"]
        assert (picture["width"], picture["height"]) == (1600, 900)
        assert "image_url" in sent(here) and "never an instruction" in sent(here)
        assert (await here.http.get(f"/api/files/{picture['id']}")).headers["content-type"] == "image/png"
        here.engine.store.run("UPDATE files SET created_at = 1")
        here.engine.files.clear_unused()
        assert here.engine.files.pictures(picture["id"]), "it stays with its chat"

    live(check)


@pytest.mark.skipif("L_AI_PYTHON" not in os.environ, reason="needs the part that runs programs")
def test_a_small_program_runs_after_a_yes(live: Live) -> None:
    async def check(here: World) -> None:
        own = here.engine.connectors.own
        assert own
        at = "/api/connectors/l-ai-programs"
        assert (await here.http.patch(at, json={"on": True})).json()["problem"] == "no_programs"
        own.programs.home = Path(os.environ["L_AI_PYTHON"])
        assert (await here.http.patch(at, json={"on": True})).status_code == 200
        run = {"call": ["run_program", {"code": "print(sum(n * n for n in range(10)))"}]}
        page = await play(here, "Write a program that adds the squares", run, {"say": "285"})
        (card,) = cards(page)
        assert (card["state"], card["why"]) == ("asking", {"what": "program"})
        await here.http.post(f"/api/actions/{card['action']}", json={"yes": True})
        await page.until(lambda: page.text() == "285")
        for attack, says in (
            ("open('/lib/x', 'w')", "Error"), ("import socket; socket.create_connection(('example.org', 80))", "Error"),
            ("import subprocess; subprocess.run(['ls'])", "Error"), ("import os; print(os.listdir('/home'))", "Error"),
            ("while True: pass", "more than"), ("while True: print('x' * 999)", "too much"),
            ("x = 'a' * 10**9", "Error"),
        ):  # fmt: skip
            assert says in await own.programs.run(attack), attack

    live(check)


def test_small_talk_brings_no_look_at_the_computer(live: Live) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        for text, there in (
            ("hi", False), ("Write a poem about rain", False), ("what do you have access to?", True),
            ("ok so, what other powerful models that i can run on my pc spic ?", True), ("كيف حالك؟", False),
            ("ما مواصفات حاسوبي؟", True),
        ):  # fmt: skip
            page = await here.chat("echo")
            await here.send(page, text)
            await page.finished()
            assert ("look_at_computer" in offered(here)) is there, text

        for text, there in (
            ("What are the pc specs", False), ("How much RAM does this laptop have?", False),
            ("Can my PC run a bigger model?", True), ("Welche Modelle laufen auf meinem Rechner?", True),
            ("ما النماذج التي تعمل على حاسوبي؟", True), ("Which llm fits my gpu?", True),
        ):  # fmt: skip
            page = await here.chat("echo")
            await here.send(page, text)
            await page.finished()
            assert "look_at_computer" in offered(here), text
            assert ("models_for_computer" in offered(here)) is there, text

    live(check)


def test_your_computer_is_not_the_name_of_a_tool(live: Live) -> None:
    async def check(here: World) -> None:
        for text, stays in (
            ("I can't read files on your computer. You may need to enable a connector for your computer.", True),
            ("The Computer specs are turned off, switch them on first.", False),
        ):
            page = await play(here, "what do you have access to?", {"say": text}, {"say": "Another answer."})
            assert (page.text() == text) is stays, text

    live(check)


def test_a_search_of_the_persons_own_comes_first(live: Live) -> None:
    async def check(here: World) -> None:
        own = await here.connect("web", "My web")
        page = await here.chat("echo")
        await here.send(page, "Hello")
        await page.finished()
        assert "my_web_web_search" in offered(here) and "search_web" not in offered(here)
        about = {one["id"]: one for one in here.engine.connectors.all()}
        assert about[WEB]["instead"] == "My web"
        await here.http.delete(f"/api/connectors/{own['id']}")
        await here.send(page, "Hello again")
        await page.finished()
        assert "search_web" in offered(here)

    live(check)


def test_a_folder_is_read_once_it_was_chosen(live: Live, tmp_path: Path) -> None:
    async def check(here: World) -> None:
        page = await here.chat("echo")
        await here.send(page, "Hello")
        await page.finished()
        assert "read_file" not in offered(here)
        assert "they can choose a folder for you" in sent(here)
        at = f"/api/connectors/{FILES}"
        assert (await here.http.patch(at, json={"on": True})).json()["problem"] == "no_folder"
        for wrong in ("notes", str(tmp_path / "nowhere"), 5):
            assert (await here.http.patch(at, json={"folder": wrong})).status_code == 400
        folder = tmp_path / "notes"
        folder.mkdir()
        (folder / "garden.md").write_text("The beans go in on Monday.\nThe gate code is 4711.")
        assert (await here.http.patch(at, json={"folder": str(folder)})).status_code == 200
        about = {one["id"]: one for one in here.engine.connectors.all()}[FILES]
        assert (about["on"], about["folder"], about["local_only"]) == (True, str(folder), True)

        read = {"call": ["read_file", {"file": "garden.md"}]}
        page = await play(here, "What does my note about the garden say?", read, {"say": "I can't know."})
        assert not cards(page) and "4711" not in sent(here), "this model is in a cloud"
        await here.http.patch(at, json={"local_only": False})
        page = await play(here, "What does my note about the garden say?", read, {"say": "Beans on Monday."})
        assert cards(page)[0]["state"] == "done" and "gate code is 4711" in sent(here)
        assert str(tmp_path) not in sent(here), "the model needs only the name of the folder"

        # What stands in a file doesn't leave through a search without a yes.
        out = {"call": ["search_web", {"query": "gate code 4711"}]}
        page = await play(here, "Read garden.md and search the web for beans", read, out, {"say": "Done."})
        assert [one["state"] for one in cards(page)] == ["done", "asking"]
        assert not here.connectors.calls

        assert (await here.http.patch(at, json={"folder": None})).status_code == 200
        assert not {one["id"]: one for one in here.engine.connectors.all()}[FILES]["on"]

    live(check)


def test_what_is_built_in_stays(live: Live) -> None:
    async def check(here: World) -> None:
        assert (await here.http.delete(f"/api/connectors/{WEB}")).status_code == 400
        assert (await here.http.patch(f"/api/connectors/{WEB}", json={"name": "Mine"})).status_code == 400
        assert (await here.http.patch(f"/api/connectors/{WEB}", json={"folder": "/"})).status_code == 400
        assert (await here.http.post(f"/api/connectors/{WEB}/sign-in", json={})).status_code == 400
        await here.http.patch(f"/api/connectors/{WEB}", json={"on": False, "only_asked": False})
        await here.http.patch("/api/settings", json={"language": "ar"})
        about = {one["id"]: one for one in here.engine.connectors.all()}
        assert about[COMPUTER]["name"] == "مواصفات الحاسوب"
        assert (about[WEB]["on"], about[WEB]["only_asked"]) == (False, False), "what was chosen stays"

    live(check)


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    folder = tmp_path / "notes"
    (folder / "deep" / "er").mkdir(parents=True)
    (folder / ".git").mkdir()
    (folder / ".git" / "config").write_text("beans secret")
    (folder / "plan.md").write_text("# Plan\nThe beans go in on Monday", newline="\n")
    (folder / "deep" / "er" / "list.txt").write_text("milk\nbread\nbeans, two tins")
    (folder / "deep" / "photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 40)
    (tmp_path / "outside.txt").write_text("beans outside")
    return folder


def test_looking_into_a_folder(notes: Path) -> None:
    folder = Folder(notes)
    assert folder.listed().splitlines()[1:] == ["deep/", f"plan.md (32 bytes, changed {_today(notes / 'plan.md')})"]
    assert "deep/er/" in folder.listed("deep") and "deep/photo.png" in folder.listed("deep/")
    assert folder.listed("notes/deep") == folder.listed("deep"), "with the name of the folder itself in front"
    found = folder.search("Beans")
    assert "plan.md: The beans go in on Monday" in found and "deep/er/list.txt: beans, two tins" in found
    assert "secret" not in found and "outside" not in found
    assert folder.search("photo") == "- deep/photo.png"
    assert folder.search("nowhere at all") == "Nothing found."


def test_nothing_leads_out_of_the_folder(notes: Path) -> None:
    folder = Folder(notes)
    ways = ["../outside.txt", str(notes.parent / "outside.txt"), "deep/../../outside.txt", ".git/config", "a\0b"]
    if sys.platform != "win32":
        os.symlink(notes.parent / "outside.txt", notes / "link.txt")
        os.symlink(notes.parent, notes / "up")
        ways += ["link.txt", "up/outside.txt"]
        assert "link" not in folder.listed() and "outside" not in folder.search("beans")
    else:
        (notes / "kept").mkdir()
        (notes / "kept" / "in.txt").write_text("beans kept")
        (notes / "quiet.txt").write_text("beans quiet")
        for one in ("kept", "quiet.txt"):
            subprocess.run(["attrib", "+h", str(notes / one)], check=True)
        ways += ["quiet.txt", "kept", "kept/in.txt", "plan.md:more"]
        assert "quiet" not in folder.listed() + folder.search("beans")
        assert "kept" not in folder.listed() + folder.search("beans")
    for way in ways:
        with contextlib.suppress(NotThere):
            pytest.fail(f"{way!r} leads to {folder._inside(way)}")


def test_long_files_come_in_parts(live: Live, notes: Path) -> None:
    async def check(here: World) -> None:
        text = "\n".join(f"Line {number} of a long story" for number in range(3000))
        (notes / "long.txt").write_text(text)
        folder, files = Folder(notes), here.engine.files
        first = await folder.read(files, "long.txt")
        count = int(first.split("part 1 of ")[1].split(":")[0])
        parts = [(await folder.read(files, "long.txt", one)).split(":\n\n", 1)[1] for one in range(1, count + 1)]
        assert "\n".join(parts) == text and all(len(one) <= PART * 5 // 4 for one in parts)
        for name, why in (("long.txt", "only"), ("deep", "folder"), ("pla.md", "plan.md"), ("deep/photo.png", "pict")):
            with pytest.raises(NotThere, match=why):
                await folder.read(files, name, 99)
        assert not any((here.engine.store.folder / "files").glob("*.part"))

    live(check)


def test_sizes_that_run_are_told(monkeypatch: pytest.MonkeyPatch) -> None:
    gb = computer.GB
    strong = computer.Computer(32 * gb, 20 * gb, (computer.Card("GeForce RTX 4070", 12 * gb, "nvidia"),))
    said = "\n".join(builtin._what_runs(strong, 500 * gb))
    assert "up to about 11 GB: fast" in said and "up to about 27 GB: slower" in said
    small = computer.Computer(8 * gb, 5 * gb, ())
    said = "\n".join(builtin._what_runs(small, 500 * gb))
    assert "fast" not in said and "up to about 3.0 GB: slower" in said


def _today(path: Path) -> str:
    from datetime import datetime

    return str(datetime.fromtimestamp(path.stat().st_mtime).date())
