"""What the engine and the desktop app tell each other."""

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World, world
from l_ai import desktop
from l_ai.settings import NotAChoice

Live = Callable[[Check], None]


async def state(here: World) -> dict[str, Any]:
    found: dict[str, Any] = (await here.http.get("/api/state")).json()["desktop"]
    return found


def chosen(here: World) -> dict[str, Any]:
    """What the desktop app knows by now."""
    found: dict[str, Any] = [said["desktop"] for said in here.shell if "desktop" in said][-1]
    return found


def test_it_hears_what_is_chosen_once(live: Live) -> None:
    async def check(here: World) -> None:
        here.engine.desktop.tell()
        assert (chosen(here)["keys"], chosen(here)["keep"], chosen(here)["start"]) == ("Ctrl+Alt+Space", True, False)
        assert chosen(here)["mode"] == "system"
        many = len(here.shell)
        (await here.http.patch("/api/settings", json={"style": "onyx"})).raise_for_status()
        assert len(here.shell) == many  # that is nothing for the desktop
        (await here.http.patch("/api/settings", json={"shortcut": None, "start_with_system": True})).raise_for_status()
        assert len(here.shell) == many + 1
        assert (chosen(here)["keys"], chosen(here)["start"]) == (None, True)

    live(check)


@pytest.mark.parametrize(
    "keys", ["A", "Shift+A", "Ctrl+", "Ctrl+Alt+Space; rm", "Space+Ctrl", "", 5, "ctrl+a", "Ctrl+F13"]
)
def test_not_every_key_can_be_taken(live: Live, keys: Any) -> None:
    async def check(here: World) -> None:
        with pytest.raises(NotAChoice):
            here.engine.settings.change({"shortcut": keys})

    live(check)


def test_everything_in_the_window_can_be_larger(live: Live) -> None:
    async def check(here: World) -> None:
        here.engine.desktop.tell()
        assert chosen(here)["zoom"] == 100
        (await here.http.patch("/api/settings", json={"zoom": 150})).raise_for_status()
        assert chosen(here)["zoom"] == 150
        for odd in (155, 1000, "150", True, 125.0):
            assert (await here.http.patch("/api/settings", json={"zoom": odd})).status_code == 400
        assert chosen(here)["zoom"] == 150

    live(check)


def test_pausing_beside_the_clock(live: Live) -> None:
    async def check(here: World) -> None:
        here.engine.desktop.tell()
        here.engine.desktop.hear({"pause": True})
        for _ in range(50):
            await asyncio.sleep(0.02)
            if here.engine.server.paused:
                break
        assert chosen(here)["paused"] is True
        here.engine.desktop.hear({"pause": True})
        assert (here.engine.server.paused, chosen(here)["paused"]) == (False, False)

    live(check)


def test_the_window_comes_back_where_it_was(live: Live) -> None:
    async def check(here: World) -> None:
        place = {"x": 10, "y": 20, "width": 900, "height": 700, "full": False}
        here.engine.desktop.hear({"shell": {"place": place, "told": True}})
        here.engine.desktop.tell()
        assert (chosen(here)["place"], chosen(here)["told"]) == (place, True)

    live(check)


def test_the_quick_box_on_wayland_is_ready_from_the_first_time_on(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-9")

    async def check(here: World) -> None:
        here.engine.desktop.tell()
        assert chosen(here)["prepare"] is False
        here.engine.desktop.hear({"want": "ticket", "for": "quick"})
        (await here.http.patch("/api/settings", json={"keep_running": False})).raise_for_status()
        assert chosen(here)["prepare"] is True

    live(check)


def test_what_the_page_may_ask_for(live: Live) -> None:
    async def check(here: World) -> None:
        for wanted in ({"do": "hide"}, {"do": "quit"}, {"do": "size", "height": 300}, {"do": "open", "to": "#/chat/a"}):
            (await here.http.post("/api/desktop", json=wanted)).raise_for_status()
            assert here.shell[-1] == wanted
        for wrong in ({}, {"do": "dance"}, {"do": "size", "height": "9"}, {"do": "open", "to": "https://example.org"}):
            assert (await here.http.post("/api/desktop", json=wrong)).status_code == 400

    live(check)


def test_the_command_for_the_desktop(live: Live) -> None:
    async def check(here: World) -> None:
        for program, command in (
            ("/usr/bin/l-ai", "l-ai --quick"),
            ("/home/kim/My Apps/L-Ai.AppImage", "'/home/kim/My Apps/L-Ai.AppImage' --quick"),
        ):
            here.engine.desktop.hear({"shell": {"program": program, "tray": "what?"}})
            assert ((await state(here))["command"], (await state(here))["tray"]) == (command, True)

    live(check)


def test_a_newer_version(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(desktop, "FIRST_LOOK", 0)

    async def check(here: World) -> None:
        for _ in range(100):
            if {"do": "look"} in here.shell:
                break
            await asyncio.sleep(0.02)
        assert here.shell.count({"do": "look"}) == 1
        (await here.http.post("/api/desktop", json={"do": "look"})).raise_for_status()
        assert here.shell.count({"do": "look"}) == 1  # it is looking already
        here.engine.desktop.hear({"shell": {"update": {"state": "found", "version": "9.0.0", "notes": "More calm."}}})
        assert (await state(here))["update"]["version"] == "9.0.0"
        (await here.http.post("/api/desktop", json={"do": "install"})).raise_for_status()
        assert (await state(here))["update"] == {
            "state": "fetching", "version": "9.0.0", "notes": "More calm.", "part": 0,
        }  # fmt: skip

    live(check)


def test_after_an_update_it_says_so_once(tmp_path: Path) -> None:
    async def go() -> None:
        async with world(tmp_path) as here:
            assert (await state(here))["updated"] is False
            here.engine.store.set("version", "0.0.1")
        async with world(tmp_path) as here:
            assert (await state(here))["updated"] is True
            (await here.http.post("/api/desktop", json={"do": "seen"})).raise_for_status()
            assert (await state(here))["updated"] is False

    asyncio.run(go())
