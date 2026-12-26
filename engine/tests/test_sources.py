"""Adding Ollama, LM Studio, other addresses and clouds, and using them."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from files import gguf
from l_ai.catalog import OFFERS
from l_ai.sources import CantAdd, tidy

Live = Callable[[Check], None]
CLOUDS = ("openai", "anthropic", "google", "openrouter", "deepseek")


async def connect(world: World, **values: Any) -> dict[str, Any]:
    await world.http.patch("/api/settings", json={"keys_in_file": True})
    answer = await world.http.post("/api/sources", json=values)
    assert answer.status_code == 201, answer.text
    found: dict[str, Any] = answer.json()
    return found


async def ask(world: World, model: str, text: str = "Hello", **chat: Any) -> dict[str, Any]:
    created = (await world.http.post("/api/chats", json={"model": model})).json()["chat"]["id"]
    if chat:
        await world.http.patch(f"/api/chats/{created}", json=chat)
    page = await world.follow(created)
    await world.send(page, text)
    return await page.finished()


def said(reply: dict[str, Any], kind: str = "text") -> str:
    return "".join(part["text"] for part in reply["parts"] if part["kind"] == kind)


@pytest.mark.parametrize("kind", CLOUDS)
def test_a_cloud_answers_with_the_key_it_was_given(live: Live, kind: str) -> None:
    async def check(world: World) -> None:
        added = await connect(world, kind=kind, key="good-key")
        source = added["source"]
        assert "good-key" not in str(added)
        model = "echo"
        if kind == "openrouter":  # far too many to show all of them
            assert source["models"] == []
            assert len(added["available"]) == 64
            await world.http.patch(f"/api/sources/{source['id']}", json={"models": [model]})
        state = (await world.http.get("/api/state")).text
        assert "good-key" not in state
        reply = await ask(world, f"{source['id']}/{model}")
        assert said(reply) == "You said: Hello"
        assert "good-key" in world.models.log[-1]["key"]

    live(check)


@pytest.mark.parametrize("kind", CLOUDS)
@pytest.mark.parametrize(("key", "problem"), [("wrong-key", "wrong_key"), ("empty-key", "no_credit")])
def test_a_bad_key_is_noticed_at_once(live: Live, kind: str, key: str, problem: str) -> None:
    async def check(world: World) -> None:
        before = world.engine.sources.all()
        answer = await world.http.post("/api/sources", json={"kind": kind, "key": key})
        assert (answer.status_code, answer.json()["problem"]) == (502, problem)
        assert world.engine.sources.all() == before

    live(check)


def test_without_internet_it_says_so(live: Live) -> None:
    async def check(world: World) -> None:
        world.engine.sources.addresses["openai"] = "http://127.0.0.1:9/v1"
        answer = await world.http.post("/api/sources", json={"kind": "openai", "key": "good-key"})
        assert answer.json()["problem"] == "unreachable"

    live(check)


def test_a_key_needs_a_safe_place(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    from l_ai import vault

    def none(*_: object) -> vault.Box:
        raise vault.NoKeyring

    async def check(world: World) -> None:
        monkeypatch.setattr(vault, "_make", none)
        answer = await world.http.post("/api/sources", json={"kind": "openai", "key": "good-key"})
        assert (answer.status_code, answer.json()["problem"]) == (409, "no_keyring")
        assert all(source["kind"] != "openai" or source["id"] == "fake-openai" for source in world.engine.sources.all())

    live(check)


def test_a_changed_key_is_tried_first(live: Live) -> None:
    async def check(world: World) -> None:
        source = (await connect(world, kind="deepseek", key="good-key"))["source"]["id"]
        answer = await world.http.patch(f"/api/sources/{source}", json={"key": "wrong-key"})
        assert answer.json()["problem"] == "wrong_key"
        assert said(await ask(world, f"{source}/echo")) == "You said: Hello"
        assert (await world.http.patch(f"/api/sources/{source}", json={"key": "better-key"})).status_code == 200
        await ask(world, f"{source}/echo")
        assert "better-key" in world.models.log[-1]["key"]

    live(check)


def test_a_removed_source_takes_its_key_along(live: Live) -> None:
    async def check(world: World) -> None:
        source = (await connect(world, kind="deepseek", key="good-key"))["source"]["id"]
        page = await world.chat("echo")
        await world.http.patch(f"/api/chats/{page.chat}", json={"model": f"{source}/echo"})
        await world.http.delete(f"/api/sources/{source}")
        assert world.engine.store.one("SELECT * FROM secrets") is None
        assert (await world.send(page, "Hello")).json() == {"problem": "model_gone"}

    live(check)


def test_ollama_holds_enough_and_thinks_when_asked(live: Live) -> None:
    async def check(world: World) -> None:
        source = (await connect(world, kind="ollama"))["source"]
        about = {one["name"]: one for one in source["models"]}
        assert about["echo:latest"]["label"] == "echo"
        assert (about["echo:latest"]["away"], about["large-cloud"]["away"]) == (False, True)
        quick = await ask(world, f"{source['id']}/thinking:latest")
        assert (said(quick, "thought"), said(quick)) == ("", "The answer is 42.")
        assert world.models.log[-1]["body"]["options"]["num_ctx"] == 16_384
        await world.http.patch("/api/settings", json={"room": 65_536})
        slow = await ask(world, f"{source['id']}/thinking:latest", think=True)
        assert world.models.log[-1]["body"]["options"]["num_ctx"] == 65_536
        assert said(slow, "thought").startswith("Let me think")
        error = await ask(world, f"{source['id']}/error-inside:latest")
        assert (said(error), error["problem"]["kind"]) == ("It starts well but ", "failed")

    live(check)


def test_lm_studio_is_told_to_hold_enough(live: Live) -> None:
    async def check(world: World) -> None:
        source = (await connect(world, kind="lmstudio"))["source"]
        assert [one["name"] for one in source["models"]].count("embed") == 0
        reply = await ask(world, f"{source['id']}/echo")
        assert world.models.loaded == {"echo": 16_384}
        assert said(reply) == "You said: Hello"
        assert [part["data"] for part in reply["parts"] if part["kind"] == "step"] == [
            {"what": "starting_model", "state": "done"}
        ]

    live(check)


def test_lm_studio_with_a_key(live: Live) -> None:
    async def check(world: World) -> None:
        world.models.lmstudio_key = "sk-lm-invented"
        assert "lmstudio" in (await world.http.get("/api/computer")).json()["running"], "it runs, and wants a key"
        refused = await world.http.post("/api/sources", json={"kind": "lmstudio"})
        assert refused.json()["problem"] == "wrong_key"
        source = (await connect(world, kind="lmstudio", key="sk-lm-invented"))["source"]
        reply = await ask(world, f"{source['id']}/echo")
        assert said(reply) == "You said: Hello" and world.models.loaded == {"echo": 16_384}
        await world.http.post("/api/pause", json={"on": True})
        assert world.models.loaded == {}

    live(check)


def test_pausing_frees_other_programs_too_but_not_the_clouds(live: Live) -> None:
    async def check(world: World) -> None:
        ollama = (await connect(world, kind="ollama"))["source"]["id"]
        await ask(world, f"{ollama}/echo:latest")
        assert world.models.loaded
        local = await world.chat("slow")
        await world.http.patch(f"/api/chats/{local.chat}", json={"model": f"{ollama}/slow:latest"})
        await world.send(local, "Hello")
        await local.until(local.text)
        assert (await world.http.post("/api/pause", json={"on": True})).status_code == 200
        stopped = await local.finished()
        assert (stopped["state"], stopped["problem"]["kind"]) == ("failed", "paused")
        assert world.models.loaded == {}
        again = await ask(world, f"{ollama}/echo:latest")
        assert again["problem"]["kind"] == "paused"
        await world.http.post("/api/pause", json={"on": False})
        assert said(await ask(world, f"{ollama}/echo:latest")) == "You said: Hello"

    live(check)


def test_any_address_works_also_without_a_key(live: Live) -> None:
    async def check(world: World) -> None:
        address = world.engine.sources.addresses["openai"].removeprefix("http://").removesuffix("/v1")
        source = (await connect(world, kind="address", address=address, name="My server"))["source"]
        assert (source["name"], source["address"]) == ("My server", f"http://{address}/v1")
        assert said(await ask(world, f"{source['id']}/echo")) == "You said: Hello"
        for bad, problem in (("", "needs_address"), ("http://", "bad_address"), ("ftp://a", "bad_address")):
            answer = await world.http.post("/api/sources", json={"kind": "address", "address": bad})
            assert answer.json()["problem"] == problem

    live(check)


@pytest.mark.parametrize(
    ("typed", "used"),
    [
        ("localhost:8080", "http://localhost:8080/v1"),
        (" https://example.org/v1/ ", "https://example.org/v1"),
        ("https://example.org/api/v1/chat/completions", "https://example.org/api/v1"),
    ],
)
def test_addresses_as_people_type_them(typed: str, used: str) -> None:
    assert tidy(typed) == used


def test_an_address_with_a_password_is_refused() -> None:
    with pytest.raises(CantAdd):
        tidy("https://me:secret@example.org")


def test_a_model_file_stays_where_it_is(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        path = gguf(tmp_path / "another drive" / "Robin-4B.gguf", "Robin 4B")
        added = await world.http.post("/api/model-files", json={"path": str(path)})
        assert added.status_code == 201
        here = (await world.http.get("/api/state")).json()["sources"][0]
        assert (here["id"], here["models"][0]["label"], here["models"][0]["path"]) == ("here", "Robin 4B", str(path))
        assert not here["models"][0]["missing"]
        again = await world.http.post("/api/model-files", json={"path": str(path)})
        assert again.json() == added.json()

        path.unlink()
        assert (await world.http.get("/api/state")).json()["sources"][0]["models"][0]["missing"]
        reply = await ask(world, added.json()["model"])
        assert reply["problem"]["kind"] == "no_file"

        id = added.json()["model"].removeprefix("here/")
        assert (await world.http.delete(f"/api/model-files/{id}?file=delete")).status_code == 200
        assert (await world.http.get("/api/state")).json()["sources"][0]["id"] != "here"

    live(check)


def test_removing_a_model_never_deletes_a_file_of_the_person(live: Live, tmp_path: Path) -> None:
    async def check(world: World) -> None:
        path = gguf(tmp_path / "mine.gguf")
        id = (await world.http.post("/api/model-files", json={"path": str(path)})).json()["model"]
        await world.http.delete(f"/api/model-files/{id.removeprefix('here/')}?file=delete")
        assert path.exists()

    live(check)


@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (lambda folder: folder / "missing.gguf", "cant_read"),
        (lambda folder: gguf(folder / "eyes.gguf", kind="clip"), "only_eyes"),
        (lambda folder: gguf(folder / "a-00002-of-00003.gguf"), "not_the_first_part"),
    ],
)
def test_files_that_cannot_be_used(live: Live, tmp_path: Path, make: Callable[[Path], Path], problem: str) -> None:
    async def check(world: World) -> None:
        answer = await world.http.post("/api/model-files", json={"path": str(make(tmp_path))})
        assert (answer.status_code, answer.json()) == (400, {"problem": problem})

    live(check)


def test_a_download_can_be_paused_and_dropped(live: Live, tmp_path: Path) -> None:
    def parts() -> list[Path]:
        return list(tmp_path.glob("*.part"))

    async def check(world: World) -> None:
        world.engine.settings.change({"models_folder": str(tmp_path)})

        async def downloads() -> dict[str, Any]:
            return {one["id"]: one for one in (await world.http.get("/api/state")).json()["downloads"]}

        assert (await world.http.post("/api/downloads/nothing")).status_code == 400
        page = await world.chat("echo")
        assert (await world.http.post("/api/downloads/qwen3.5-2b")).status_code == 202
        await page.until(lambda: any(one["kind"] == "download" and one["download"]["got"] for one in page.events))
        await world.http.post("/api/downloads/qwen3.5-2b/pause")
        assert (await downloads())["qwen3.5-2b"]["state"] == "paused"
        assert parts()
        await world.http.post("/api/downloads/qwen3.5-2b")
        assert (await downloads())["qwen3.5-2b"]["state"] in ("waiting", "running")
        await world.http.delete("/api/downloads/qwen3.5-2b")
        assert "qwen3.5-2b" not in await downloads()
        assert not parts()

    live(check)


def test_the_computer_is_looked_at(live: Live) -> None:
    async def check(world: World) -> None:
        found = (await world.http.get("/api/computer")).json()
        assert found["memory"] > 0
        assert found["disk_free"] > 0
        assert sorted(found["running"]) == ["lmstudio", "ollama"]
        assert len(found["offers"]) == len(OFFERS)
        assert (await world.http.get("/api/folders")).json()["folders"] is not None
        assert (await world.http.get("/api/folders", params={"path": "relative"})).status_code == 400

    live(check)
