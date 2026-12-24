"""Opens a program of the person, and presses the media keys: play, pause, next, louder."""

import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from configparser import ConfigParser, Error
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from ..children import environment
from ..words import plain
from . import NotThere

log = logging.getLogger(__name__)
What = Literal["play", "pause", "next", "previous", "louder", "quieter", "mute", "unmute"]
MEDIA = ("play", "pause", "next", "previous", "louder", "quieter", "mute", "unmute")
FRESH = 120  # seconds
STEP = 10  # percent that the sound changes at once


@dataclass(frozen=True)
class App:
    name: str
    start: str  # the desktop file on Linux, the id of the app on Windows
    also: tuple[str, ...] = ()  # other words for it


_known: tuple[float, tuple[App, ...]] = (0.0, ())


def all() -> tuple[App, ...]:
    global _known
    if not _known[1] or time.monotonic() - _known[0] > FRESH:
        _known = (time.monotonic(), tuple(_windows_apps() if sys.platform == "win32" else _linux_apps()))
    return _known[1]


def find(name: str) -> App:
    """The one that the person means. Complains with the names that come close."""
    wanted = _bare(name)
    if not wanted:
        raise NotThere("Say which program it should be.")
    scored = sorted(((_fits(wanted, app), app) for app in all()), key=lambda one: (-one[0], len(one[1].name)))
    if scored and scored[0][0] >= 0.8:
        return scored[0][1]
    near = [app.name for score, app in scored[:6] if score >= 0.45]
    more = f" These come close: {', '.join(near)}." if near else ""
    raise NotThere(f'There is no program called "{name}" on this computer.{more}')


def _bare(name: str) -> str:
    return (
        " ".join(re.sub(r"\b(?:app|application|program|browser|the)\b", " ", plain(name)).split())
        or plain(name).strip()
    )


def _fits(wanted: str, app: App) -> float:
    best = 0.0
    for place, name in enumerate((app.name, *app.also)):
        said = " ".join(plain(name).split())
        if not said:
            continue
        if said == wanted:
            score = 1.0
        elif set(wanted.split()) <= set(said.split()):
            score = 0.9
        elif set(said.split()) <= set(wanted.split()):
            score = 0.85
        else:
            score = min(0.84, SequenceMatcher(None, wanted, said).ratio() * 0.95)
        best = max(best, score - (0.08 if place else 0))  # its own name says more than the other words
    return best


def open_app(name: str) -> str:
    app = find(name)
    try:
        if sys.platform == "win32":
            _start(["explorer.exe", f"shell:AppsFolder\\{app.start}"])
        else:
            _start(_command(Path(app.start)))
    except (OSError, ValueError) as error:
        raise NotThere(f"{app.name} couldn't be started.") from error
    return f"{app.name} was started."


def _start(command: list[str]) -> None:
    if not command:
        raise ValueError("nothing to start")
    more: dict[str, Any] = {} if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen(  # it lives on after L-Ai
        command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=environment(),
        cwd=Path.home(), close_fds=True, **more,
    )  # fmt: skip


# --- Linux


def _folders() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    others = environment().get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    usual = [*others.split(":"), "/var/lib/flatpak/exports/share", str(home / "flatpak/exports/share"),
             "/var/lib/snapd/desktop"]  # fmt: skip
    return [folder / "applications" for folder in dict.fromkeys([home, *(Path(one) for one in usual if one)])]


def _entry(path: Path) -> Any:
    found = ConfigParser(interpolation=None, delimiters=("=",), comment_prefixes=("#",), strict=False)
    found.optionxform = str  # type: ignore[assignment,method-assign]
    found.read_string(path.read_text("utf-8", "replace"))
    return found["Desktop Entry"]


def _linux_apps() -> list[App]:
    found: dict[str, App | None] = {}
    for folder in _folders():
        for path in sorted(folder.rglob("*.desktop")) if folder.is_dir() else []:
            id = str(path.relative_to(folder)).replace("/", "-")
            if id in found:
                continue  # one that stands further in front hides it
            try:
                entry = _entry(path)
            except (OSError, Error, KeyError):
                continue
            hidden = any(entry.get(name, "").lower() == "true" for name in ("NoDisplay", "Hidden"))
            if hidden or entry.get("Type") != "Application" or not entry.get("Name") or not entry.get("Exec"):
                found[id] = None
                continue
            names = [value for name, value in entry.items() if re.fullmatch(r"Name\[\w+\]", name)]
            also = [
                *names,
                entry.get("GenericName", ""),
                Path(_words(entry["Exec"])[:1][0]).name if _words(entry["Exec"]) else "",
            ]
            found[id] = App(entry["Name"], str(path), tuple(dict.fromkeys(one for one in also if one)))
    return [app for app in found.values() if app]


def _words(line: str) -> list[str]:
    try:
        return shlex.split(line)
    except ValueError:
        return []


def _command(path: Path) -> list[str]:
    entry = _entry(path)
    words = [one.replace("%%", "%") for one in _words(entry["Exec"]) if not re.fullmatch(r"%[a-zA-Z]", one)]
    if entry.get("Terminal", "").lower() == "true":
        terminal = next(
            (one for one in ("xdg-terminal-exec", "ptyxis", "gnome-terminal", "konsole", "xterm") if shutil.which(one)),
            "",
        )
        if not terminal:
            raise ValueError("no terminal")
        words = [
            terminal,
            *({"xdg-terminal-exec": [], "ptyxis": ["--"], "gnome-terminal": ["--"]}.get(terminal, ["-e"])),
            *words,
        ]
    return words


# --- Windows


def _windows_apps() -> list[App]:
    say = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"
    try:
        done = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", say],  # noqa: S607
            capture_output=True, timeout=30,
            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False,
        )  # fmt: skip
        found = json.loads(done.stdout.decode("utf-8", "replace") or "[]")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        log.warning("the programs of this computer can't be listed")
        return []
    entries = found if isinstance(found, list) else [found]
    return [
        App(str(one["Name"]), str(one["AppID"])) for one in entries
        if one.get("Name") and one.get("AppID") and not re.match(r"https?:", str(one["AppID"]))
    ]  # fmt: skip


# --- what plays


def media(what: str) -> str:
    if what not in MEDIA:
        raise NotThere(f"what must be one of: {', '.join(MEDIA)}.")
    return _keys(what) if sys.platform == "win32" else _players(what)


def _keys(what: str) -> str:
    """Windows: the keys that many keyboards have. Which program hears them is up to Windows."""
    if sys.platform != "win32":
        raise AssertionError
    import ctypes

    code = {"mute": 0xAD, "unmute": 0xAD, "quieter": 0xAE, "louder": 0xAF, "next": 0xB0, "previous": 0xB1,
            "play": 0xB3, "pause": 0xB3}[what]  # fmt: skip
    for _ in range(STEP // 2 if what in ("louder", "quieter") else 1):  # each press is two percent
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
    if what in ("louder", "quieter"):
        return f"The sound is {what} now."
    key = {"play": "play/pause", "pause": "play/pause", "unmute": "mute"}.get(what, what)
    return f'The "{key}" key was pressed.' + (
        " It switches between the two, so the person will hear whether it did what they want." if key != what else ""
    )


def _players(what: str) -> str:
    """Linux: every player tells the desktop about itself (MPRIS)."""
    if what in ("louder", "quieter", "mute", "unmute"):
        return _sound(what)
    from jeepney import DBusAddress, DBusErrorResponse, message_bus, new_method_call  # type: ignore[import-untyped]
    from jeepney.io.blocking import open_dbus_connection  # type: ignore[import-untyped]

    def ask(message: Any) -> Any:
        reply = bus.send_and_get_reply(message, timeout=3)
        if reply.header.message_type.name == "error":
            raise DBusErrorResponse(reply)
        return reply.body

    try:
        with open_dbus_connection() as bus:
            players = []
            for name in ask(message_bus.ListNames())[0]:
                if not name.startswith("org.mpris.MediaPlayer2."):
                    continue
                at = "/org/mpris/MediaPlayer2"
                properties = DBusAddress(at, name, "org.freedesktop.DBus.Properties")
                try:
                    ((_, state),) = ask(
                        new_method_call(properties, "Get", "ss", ("org.mpris.MediaPlayer2.Player", "PlaybackStatus"))
                    )
                    ((_, title),) = ask(
                        new_method_call(properties, "Get", "ss", ("org.mpris.MediaPlayer2", "Identity"))
                    )
                except (DBusErrorResponse, TimeoutError, ValueError):
                    continue
                players.append(
                    (
                        {"Playing": 0, "Paused": 1}.get(state, 2),
                        title,
                        DBusAddress(at, name, "org.mpris.MediaPlayer2.Player"),
                    )
                )
            if not players:
                raise NotThere("Nothing is open that plays music or videos.")
            state, title, player = min(players, key=lambda one: one[0])
            if what == "pause" and state != 0:
                return "Nothing is playing right now."
            if what == "play" and state == 0:
                return f"{title} is playing already."
            ask(
                new_method_call(
                    player, {"play": "Play", "pause": "Pause", "next": "Next", "previous": "Previous"}[what]
                )
            )
            done = {
                "play": "plays now",
                "pause": "is paused",
                "next": "went on to the next one",
                "previous": "went back to the one before",
            }
            return f"{title} {done[what]}."
    except (OSError, KeyError, DBusErrorResponse) as error:
        raise NotThere("The player didn't answer.") from error


def _sound(what: str) -> str:
    ways = {
        "wpctl": {
            "louder": ["set-volume", "-l", "1.0", "@DEFAULT_AUDIO_SINK@", f"{STEP}%+"],
            "quieter": ["set-volume", "@DEFAULT_AUDIO_SINK@", f"{STEP}%-"],
            "mute": ["set-mute", "@DEFAULT_AUDIO_SINK@", "1"], "unmute": ["set-mute", "@DEFAULT_AUDIO_SINK@", "0"],
        },
        "pactl": {
            "louder": ["set-sink-volume", "@DEFAULT_SINK@", f"+{STEP}%"],
            "quieter": ["set-sink-volume", "@DEFAULT_SINK@", f"-{STEP}%"],
            "mute": ["set-sink-mute", "@DEFAULT_SINK@", "1"], "unmute": ["set-sink-mute", "@DEFAULT_SINK@", "0"],
        },
    }  # fmt: skip
    for program, orders in ways.items():
        try:
            done = subprocess.run(
                [program, *orders[what]], capture_output=True, timeout=5, env=environment(), check=False
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.returncode == 0:
            return {"mute": "The sound is off now.", "unmute": "The sound is on again."}.get(
                what, f"The sound is {what} now."
            )
    raise NotThere("The sound of this computer couldn't be changed.")
