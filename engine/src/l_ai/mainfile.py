"""The main file: one Markdown file that the person writes, and that goes along with every chat.

It belongs to the person. They may change it here or in any other program at any time, so nothing is ever written over
a state that wasn't seen before, and every state it was in can be brought back.
"""

import asyncio
import contextlib
import hashlib
import logging
import os
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, Literal

from . import languages
from .context import tokens
from .hub import Hub
from .store import Store
from .words import plain

log = logging.getLogger(__name__)

By = Literal["start", "page", "outside", "suggestion", "message", "not_saved", "back", "restored", "from_backup"]
UNUSED: tuple[By, ...] = ("not_saved", "from_backup")  # kept, but never what the file was


def outline(say: Callable[[str], str]) -> str:
    """How a new main file begins."""
    heads = "\n\n".join(f"## {say(f'main.{name}')}" for name in ("who", "like", "doing"))
    return f"# {say('main.title')}\n\n{say('main.hint')}\n\n{heads}\n\n"


# Somebody can change the language later. An outline that nobody filled in stays one.
HINTS = languages.TEXTS["main.hint"]
OUTLINES = [outline(partial(languages.text, one)).strip() for one in languages.LANGUAGES]

LARGEST = 2_000_000  # bytes
KEEP = 200  # earlier states
ONE_SITTING = 10 * 60  # seconds in which small changes count as one
LOOK_EVERY = 1.0


class Changed(Exception):
    """Somebody else changed the file in the meantime."""


class CantSave(Exception):
    """The file can't be written or read right now."""


@dataclass(frozen=True)
class Seen:
    """How the file looked the last time."""

    when: int
    size: int


def mark(text: str) -> str:
    """Tells two states of the file apart."""
    return hashlib.sha256(text.encode()).hexdigest()[:24]


class MainFile:
    def __init__(self, store: Store, hub: Hub, folder: Path, say: Callable[[str], str]) -> None:
        self.say = say
        self.store = store
        self.hub = hub
        self.path = folder / "main.md"
        self.text = ""
        self.problem: str | None = None
        self._seen: Seen | None = None
        self._returns = False  # whether the file has the line endings of Windows
        self._gone = 0
        last = self._last()
        if last is None and not self.path.exists():
            self._begin()
        else:
            self.text = last["text"] if last else ""
            self.look()
        hub.heard.append(self._heard)

    def _begin(self) -> None:
        text = outline(self.say)
        self._write(text)
        self._keep(text, "start")
        self.text = text

    def _heard(self, kind: str) -> None:
        """An outline that nobody filled in follows the language."""
        if kind != "settings" or self.text.strip() not in OUTLINES or self.text == outline(self.say):
            return
        self.look()
        if self.text.strip() in OUTLINES:
            with contextlib.suppress(CantSave):
                self._begin()
            self.tell()

    @property
    def base(self) -> str:
        return mark(self.text)

    def as_data(self) -> dict[str, Any]:
        said = self.for_models()
        return {
            "text": self.text,
            "base": self.base,
            "path": str(self.path),
            "problem": self.problem,
            "tokens": tokens(said) if said else 0,
        }

    def for_models(self) -> str:
        """What goes along with a chat. An outline that nobody filled in says nothing."""
        if self.text.strip() in OUTLINES:
            return ""
        text = self.text
        for hint in HINTS:
            text = text.replace(hint, "")
        return text.strip()

    # --- the file itself

    async def watch(self) -> None:
        while True:
            await asyncio.sleep(LOOK_EVERY)
            try:
                self.look(patient=True)
            except Exception:
                log.exception("looking at the main file failed")

    def look(self, patient: bool = False) -> None:
        """Takes over what another program wrote. [patient] waits until it has finished writing."""
        try:
            found = self.path.stat()
        except FileNotFoundError:
            # Many programs save by putting a new file in the place of the old one. It is gone for a moment then.
            self._gone += 1
            if self.text and (not patient or self._gone > 2):
                self._take("")
            return
        except OSError:
            self._trouble("unreadable")
            return
        self._gone = 0
        now = Seen(found.st_mtime_ns, found.st_size)
        if now == self._seen:
            return
        if patient and 0 <= time.time() - found.st_mtime < 0.4:
            return
        if found.st_size > LARGEST:
            self._trouble("too_big")
            return
        try:
            text = self._read()
        except OSError:
            self._trouble("unreadable")
            return
        self._seen = now
        self._trouble(None)
        if text != self.text:
            self._take(text)

    def _take(self, text: str) -> None:
        self.text = text
        self._keep(text, "outside")
        self.tell()

    def _trouble(self, problem: str | None) -> None:
        if problem != self.problem:
            self.problem = problem
            self.tell()

    def tell(self) -> None:
        self.hub.tell("main", main=self.as_data())

    def _read(self) -> str:
        data = self.path.read_bytes()
        text = decode(data)
        self._returns = "\r\n" in text
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _write(self, text: str) -> None:
        """Either the whole new file is there, or the old one."""
        path = self.path.resolve()  # it may be a link to a file that the person keeps somewhere else
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (text.replace("\n", "\r\n") if self._returns else text).encode()
        number, name = tempfile.mkstemp(prefix=".main-", suffix=".part", dir=path.parent)
        try:
            with os.fdopen(number, "wb") as file:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            if path.exists():
                with contextlib.suppress(OSError):
                    os.chmod(name, path.stat().st_mode)
            os.replace(name, path)
        except OSError as error:
            with contextlib.suppress(OSError):
                os.unlink(name)
            raise CantSave(str(error)) from error
        found = path.stat()
        self._seen = Seen(found.st_mtime_ns, found.st_size)

    # --- changes

    def save(self, text: str, base: str, by: By = "page") -> str:
        """Writes the whole file. [base] is the state that the change was made from."""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if len(text.encode()) > LARGEST:
            raise CantSave("too big")
        self.look()
        if self.problem:
            raise CantSave(self.problem)
        if base != self.base and text != self.text:
            # Both stay: the other one is the file, and this one can be found under the earlier states.
            self._keep(text, "not_saved")
            raise Changed
        if text != self.text:
            self._write(text)
            self.text = text
            self._keep(text, by)
            self.tell()
        return self.base

    def add(self, text: str, heading: str | None, by: By) -> dict[str, Any]:
        """Puts something below a heading, or at the end. Says how to undo it."""
        self.look()
        before = self._last()
        self.save(added(self.text, text, heading), self.base, by)
        return {"base": self.base, "before": before["id"] if before else None}

    @property
    def unfilled(self) -> bool:
        """Nothing of the person in it yet."""
        return not self.text.strip() or self.text.strip() in OUTLINES

    def from_backup(self, text: str, use: bool) -> None:
        """[use]: it becomes the file. Otherwise it is only kept among the earlier states, to be brought back."""
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        if use:
            self.save(text, self.base, "restored")
        elif text.strip() != self.text.strip():
            self._keep(text, "from_backup")

    def headings(self) -> list[str]:
        return [name for _, name in headings(self.text)]

    def heading(self, wished: str | None) -> str | None:
        """The heading in the file that is meant, if there is one."""
        wish = " ".join(plain(wished).split())
        return next((name for name in self.headings() if wish and " ".join(plain(name).split()) == wish), None)

    def has(self, text: str) -> bool:
        return " ".join(plain(text).split()) in " ".join(plain(self.text).split())

    # --- earlier states

    def _last(self) -> Any:
        return self.store.one(
            "SELECT * FROM main_versions WHERE made_by NOT IN ('not_saved', 'from_backup') ORDER BY id DESC LIMIT 1"
        )

    def _keep(self, text: str, by: By) -> None:
        last, now = self._last(), time.time()
        newest = self.store.one("SELECT id, text, made_by FROM main_versions ORDER BY id DESC LIMIT 1")
        if by in UNUSED or last is None or last["text"] != text:
            same_sitting = (
                by == "page"
                and last is not None
                and last["made_by"] == "page"
                and newest is not None
                and newest["id"] == last["id"]
                and now - last["created_at"] < ONE_SITTING
                and len(text) > len(last["text"]) * 0.8  # whoever deletes a lot may want it back
            )
            if by == "not_saved" and newest and newest["made_by"] == by and text.startswith(newest["text"]):
                self.store.run("UPDATE main_versions SET text = ? WHERE id = ?", text, newest["id"])
            elif same_sitting:
                self.store.run("UPDATE main_versions SET text = ? WHERE id = ?", text, last["id"])
            else:
                self.store.run("INSERT INTO main_versions (text, made_by, created_at) VALUES (?, ?, ?)", text, by, now)
                self.store.run(
                    "DELETE FROM main_versions WHERE id NOT IN (SELECT id FROM main_versions ORDER BY id DESC LIMIT ?)",
                    KEEP,
                )

    def versions(self) -> list[dict[str, Any]]:
        rows = self.store.all(
            "SELECT id, made_by, created_at, length(text) AS size FROM main_versions ORDER BY id DESC"
        )
        return [{"id": row["id"], "by": row["made_by"], "when": row["created_at"], "size": row["size"]} for row in rows]

    def version(self, id: int) -> str | None:
        row = self.store.one("SELECT text FROM main_versions WHERE id = ?", id)
        return row["text"] if row else None


def decode(data: bytes) -> str:
    """A text file as it was meant, whatever wrote it."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def headings(text: str) -> list[tuple[int, str]]:
    """(line, name) of every heading. What looks like one inside code isn't one."""
    found, fence = [], ""
    for number, line in enumerate(text.split("\n")):
        start = line.strip()
        if fence:
            if start.startswith(fence) and not start.strip("`~"):
                fence = ""
        elif start.startswith(("```", "~~~")):
            fence = start[: len(start) - len(start.lstrip(start[0]))]
        elif (match := re.match(r" {0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)) and match[1]:
            found.append((number, match[1]))
    return found


def added(text: str, new: str, heading: str | None) -> str:
    """[text] with [new] at the end of the part below [heading], or at the very end."""
    new = new.strip("\n").rstrip()
    lines = text.rstrip().split("\n") if text.strip() else []
    end = len(lines)
    if heading is not None:
        places = headings(text)
        for index, (_, name) in enumerate(places):
            if name == heading:
                end = places[index + 1][0] if index + 1 < len(places) else len(lines)
                break
    before, after = lines[:end], lines[end:]
    while before and not before[-1].strip():
        before.pop()
    item = re.compile(r"\s*([-*+]|\d+[.)])\s")
    if "\n" not in new and not item.match(new) and not new.startswith(("#", ">", "```")):
        new = f"- {new}"
    joins = bool(before) and bool(item.match(before[-1])) and bool(item.match(new))
    middle = [*([] if joins or not before else [""]), *new.split("\n"), *([""] if after else [])]
    return "\n".join([*before, *middle, *after]) + "\n"
