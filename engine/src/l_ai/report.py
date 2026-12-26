"""What helps to find a mistake, for a person to copy into a report: the version, the computer and the last errors.

Everybody can read such a report. So an error is noted with its kind and its place in the program, and never with what
came with it: a name, a path or an address could stand there.
"""

import asyncio
import json
import logging
import os
import platform
import re
import sys
import time
import traceback
from collections import Counter
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from . import __version__, computer
from .store import Store

MOST = 12  # of the last errors
HELD = re.compile(r"%(?:\.\d+)?[a-z]")  # the place of something that came with it
NAME = "problems.log"


class _Bare(logging.Formatter):
    """One line for each error, without a word that isn't from a program."""

    def format(self, record: logging.LogRecord) -> str:
        name = record.name.removeprefix("l_ai.")
        said = f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(record.created))} {record.levelname} {name}"
        if record.name.startswith("l_ai"):  # others put names into their texts themselves
            said += f": {HELD.sub('…', str(record.msg))}"
        if record.exc_info and record.exc_info[1]:
            said += f" ({_kind(record.exc_info[1])}, at {_place(record.exc_info[1])})"
        return " ".join(said.split())


def _kind(error: BaseException) -> str:
    before = error.__cause__ or error.__context__
    return type(error).__name__ + (f" after {type(before).__name__}" if before else "")


def _place(error: BaseException) -> str:
    """The last steps before it. When all of them are in what L-Ai uses, also the last one in L-Ai itself."""
    steps = traceback.extract_tb(error.__traceback__)
    ours = [one for one in steps if "l_ai" in Path(one.filename).parts]
    chosen = steps[-4:]
    if ours and ours[-1] not in chosen:
        chosen = [ours[-1], *chosen[1:]]
    return " > ".join(f"{Path(one.filename).name}:{one.lineno}" for one in chosen) or "?"


def noting(folder: Path) -> logging.Handler:
    """Writes errors down in a small file beside the log."""
    handler = RotatingFileHandler(folder / NAME, maxBytes=100_000, backupCount=1, encoding="utf-8", delay=True)
    handler.setLevel(logging.WARNING)
    handler.setFormatter(_Bare())
    return handler


def last(folder: Path) -> list[str]:
    found: list[str] = []
    for name in (f"{NAME}.1", NAME):
        try:
            found += (folder / name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
    return found[-MOST:]


class Report:
    def __init__(self, store: Store, sources: Any, connectors: Any, settings: Any, desktop: Any) -> None:
        self.store = store
        self.sources = sources
        self.connectors = connectors
        self.settings = settings
        self.desktop = desktop

    async def text(self) -> str:
        """In English, because it is for whoever looks for the mistake."""
        found, processor = await asyncio.gather(asyncio.to_thread(computer.look), asyncio.to_thread(computer.processor))
        cards = ", ".join(
            f"{one.name} ({_gigabytes(one.memory)})" if one.memory else f"{one.name} (shares the memory)"
            for one in found.cards
        )
        lines = [
            f"L-Ai {__version__}, {'desktop app' if self.desktop.as_data()['here'] else 'without the desktop app'}",
            f"System: {computer.system()}, {platform.machine()}{_surface()}",
            f"Processor: {processor}",
            f"Memory: {_gigabytes(found.memory)}",
            f"Graphics: {cards or 'none found'}",
            f"Language: {self.settings['language']}",
            f"Models: {self._models()}",
            f"Connectors: {self._connectors()}",
            f"Chats: {self._count('chats')}, with {self._count('messages')} messages",
        ]
        lines += _listed("Replies that failed", self._failed())
        lines += _listed("Errors", await asyncio.to_thread(last, self.store.folder / "logs"))
        return "\n".join(lines)

    def _count(self, table: str) -> int:
        row = self.store.one(f"SELECT count(*) AS count FROM {table}")
        return int(row["count"]) if row else 0

    def _models(self) -> str:
        """How many of each kind, and what the program for model files does. Their names can be anything."""
        said = {"file": "files", "address": "an address"}
        kinds = (
            ", ".join(f"{len(one['models'])} from {said.get(one['kind'], one['kind'])}" for one in self.sources.all())
            or "none"
        )
        server = self.sources.server.as_data()
        if server["state"] == "off":
            return kinds
        where = "the graphics card" if server["on_card"] else "the processor"
        return f"{kinds}; one runs on {where}, state {server['state']}, room {server['limit']}"

    def _connectors(self) -> str:
        all = self.connectors.all()
        own = [one for one in all if not one["built_in"]]
        states = Counter(one["state"] if one["on"] else "off" for one in own)
        said = f"{len(own)} of the person's own" + (
            f" ({', '.join(f'{count} {state}' for state, count in states.items())})" if own else ""
        )
        on = [one["built_in"] for one in all if one["on"] and one["built_in"]]
        return f"{said}; on of L-Ai's: {', '.join(on) or 'none'}"

    def _failed(self) -> list[str]:
        kinds = {one["id"]: one["kind"] for one in self.sources.all()}
        rows = self.store.all(
            "SELECT model, problem, created_at FROM messages WHERE state = 'failed' ORDER BY created_at DESC LIMIT 5"
        )
        return [
            f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(row['created_at']))} "
            f"{json.loads(row['problem'] or '{}').get('kind', '?')}, "
            f"{kinds.get(str(row['model']).partition('/')[0], 'a model that is gone')}"
            for row in reversed(rows)
        ]


def _listed(title: str, found: list[str]) -> list[str]:
    return ["", f"{title}:", *(f"- {one}" for one in found)] if found else ["", f"{title}: none"]


def _gigabytes(size: int) -> str:
    return f"{size / computer.GB:.0f} GB"


def _surface() -> str:
    """What draws the desktop on Linux. Many mistakes there depend on it."""
    if sys.platform == "win32":
        return f", build {platform.version()}"
    parts = [os.environ.get(name, "") for name in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE")]
    return "".join(f", {one}" for one in parts if re.fullmatch(r"[\w:.-]{1,40}", one))
