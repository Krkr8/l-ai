"""Backups: everything a person made, in one ZIP file that any L-Ai can restore. The format is in docs/backup-format.md.

Keys and sign-ins are never part of it. Restoring only adds: nothing that is here already is changed or taken away, so
a backup can be restored twice, or on a computer that has chats of its own. A setting from a backup counts only where
nobody chose one here.
"""

import contextlib
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import IO, Any

from . import office
from .chats import KEPT
from .dates import MOST_DAYS
from .files import LARGEST, LARGEST_TEXT
from .locked import Lock
from .projects import MOST_FILES
from .prompts import LONGEST as LONGEST_PROMPT
from .prompts import LONGEST_NAME as LONGEST_PROMPT_NAME

FORMAT = "l-ai-backup"
VERSION = 2  # 1 for as long as a backup holds nothing that older versions of L-Ai don't know

ID = re.compile(r"[0-9A-Za-z_-]{1,64}")
HASH = re.compile(r"[0-9a-f]{64}")
DAY = re.compile(r"\d{4}-[01]\d-[0-3]\d")
MINUTE = re.compile(r"\d{4}-[01]\d-[0-3]\dT[0-2]\d:[0-5]\d")
CLOCK = re.compile(r"[0-2]\d:[0-5]\d")
LATEST = 4_102_444_800.0  # 2100-01-01, in seconds

SMALL = 1_000_000  # bytes of backup.json and settings.json
BIG = 1_000_000_000  # bytes of the other JSON files, each
MOST_CHATS = 100_000
MOST_MESSAGES = 100_000  # in one chat
MOST_PARTS = 2_000  # in one message
MOST_TEXT = 4_000_000  # letters in one part
ROOM = 200_000_000  # bytes that stay free on the disk

# Settings that belong to the person, not to the computer. Folders, keys, the shortcut and whether the main file may
# go to clouds stay as they are here.
SETTINGS = ("name", "language", "style", "mode", "notify", "rest_after", "weekly_backups", "welcomed")
FIRST_TYPES = {"image/png": "image", "image/jpeg": "image", "application/pdf": "pdf", "text/plain": "text"}
TYPES = {**FIRST_TYPES, **dict.fromkeys(office.TYPES, "text")}
STEPS = ("summing_up", "fetching_program", "starting_model", "checking")
NOTES = ("main_in_part", "file_in_part", "cant_see", "no_tools", "nothing_changed", "left_out", "too_long_to_finish",
         "switched_off", "out_of_reach", "from_before", "in_circles", "began_again", "waits", "is_off", "not_here",
         "not_looked", "counted", "found_nothing",
         "seen_in_part")  # fmt: skip
ENDED = ("done", "refused", "unsure", "not_sent", "no", "dropped", "stopped")
GROUPS = ("overdue", "today", "next", "undated", "done")


class Damaged(Exception):
    """The file isn't a backup that can be restored. [where] says exactly where, for whoever wrote it."""

    def __init__(self, where: str, what: str) -> None:
        super().__init__(f"{where}: {what}" if where else what)
        self.where = where
        self.what = what


class Foreign(Damaged):
    """It never was a backup of L-Ai, as far as one can see."""


class TooNew(Exception):
    """Made by a newer L-Ai, in a format this one doesn't know yet."""


class NoRoom(Exception):
    """There isn't enough room on the disk."""


# --- reading, and checking everything


class Fields:
    """One JSON object, read strictly. Every mistake says where it is."""

    def __init__(self, value: Any, where: str) -> None:
        if not isinstance(value, dict):
            raise Damaged(where, "must be an object")
        self.value = value
        self.where = where

    def at(self, key: str) -> str:
        return f"{self.where}.{key}" if self.where else key

    def has(self, key: str) -> bool:
        return key in self.value

    def raw(self, key: str, default: Any = None) -> Any:
        return self.value.get(key, default)

    def text(self, key: str, most: int, default: str | None = "", need: bool = False) -> str | None:
        value = self.value.get(key)
        if value is None:
            if need:
                raise Damaged(self.at(key), "is missing")
            return default
        return text(value, most, self.at(key))

    def words(self, key: str, most: int) -> str:
        """A text that has to be there and can't be empty."""
        value = self.text(key, most, need=True)
        assert value is not None
        if not value.strip():
            raise Damaged(self.at(key), "can't be empty")
        return value

    def number(self, key: str, default: float, low: float = 0, high: float = LATEST) -> float:
        value = self.value.get(key)
        if value is None:
            return default
        if type(value) not in (int, float) or not low <= value <= high:
            raise Damaged(self.at(key), f"must be a number from {low:g} to {high:g}")
        return float(value)

    def whole(self, key: str, default: int, low: int, high: int) -> int:
        value = self.value.get(key)
        if value is None:
            return default
        if type(value) is not int or not low <= value <= high:
            raise Damaged(self.at(key), f"must be a whole number from {low} to {high}")
        return value

    def flag(self, key: str, default: bool) -> bool:
        value = self.value.get(key)
        if value is None:
            return default
        if not isinstance(value, bool):
            raise Damaged(self.at(key), "must be true or false")
        return value

    def choice(self, key: str, allowed: tuple[str, ...], default: str | None = None) -> str:
        value = self.value.get(key, default)
        if value not in allowed:
            raise Damaged(self.at(key), "must be one of " + ", ".join(allowed))
        return str(value)

    def id(self, key: str, need: bool = True) -> str | None:
        value = self.value.get(key)
        if value is None and not need:
            return None
        return an_id(value, self.at(key))

    def list(self, key: str, most: int, need: bool = False) -> list[Any]:
        value = self.value.get(key)
        if value is None and not need:
            return []
        if not isinstance(value, list):
            raise Damaged(self.at(key), "must be a list")
        if len(value) > most:
            raise Damaged(self.at(key), f"can have at most {most} entries")
        return value

    def object(self, key: str) -> "Fields | None":
        value = self.value.get(key)
        return None if value is None else Fields(value, self.at(key))

    def json(self, key: str, most: int) -> Any:
        """Any JSON value, as long as it isn't too big."""
        value = self.value.get(key)
        try:
            size = len(json.dumps(value, ensure_ascii=False).encode())
        except (UnicodeEncodeError, RecursionError, ValueError) as error:
            raise Damaged(self.at(key), "has broken letters or is nested too deep") from error
        if size > most:
            raise Damaged(self.at(key), f"can be at most {most} bytes")
        return value


def text(value: Any, most: int, where: str) -> str:
    if not isinstance(value, str):
        raise Damaged(where, "must be a text")
    if len(value) > most:
        raise Damaged(where, f"can be at most {most} letters")
    try:
        value.encode()
    except UnicodeEncodeError as error:
        raise Damaged(where, "has broken letters") from error
    return value


def an_id(value: Any, where: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise Damaged(where, "must be an id: 1 to 64 letters A-Z, a-z, digits, - and _")
    return value


@dataclass
class Plan:
    """What a backup holds, checked."""

    made_at: float
    made_by: str
    settings: dict[str, Any]
    main: str | None
    projects: list[dict[str, Any]]
    connectors: list[dict[str, Any]]
    scheduled: list[dict[str, Any]]
    reminders: list[dict[str, Any]]
    prompts: list[dict[str, Any]]
    files: list[dict[str, Any]]
    chats: list[dict[str, Any]]
    contents: dict[str, int] = field(default_factory=dict)  # SHA-256 of each file in it, and its size

    def counts(self) -> dict[str, int]:
        return {
            "chats": len(self.chats),
            "messages": sum(len(chat["messages"]) for chat in self.chats),
            "projects": len(self.projects),
            "connectors": len(self.connectors),
            "scheduled": len(self.scheduled),
            "reminders": len(self.reminders),
            "prompts": len(self.prompts),
            "files": len(self.files),
        }

    def about(self) -> dict[str, Any]:
        """For the person to see before it is restored."""
        return {
            "made_at": self.made_at,
            "made_by": self.made_by,
            "counts": self.counts(),
            "main": self.main is not None,
        }


def read(path: Path, keep: Callable[[str, Any], None] | None = None) -> Plan:
    """Checks everything in the file. [keep] gets every file in it, after its size and SHA-256 were checked."""
    try:
        with zipfile.ZipFile(path) as box:
            return _read(box, keep)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError, ValueError) as error:
        raise Foreign("", "this isn't a ZIP file, or it is broken") from error


def _read(box: zipfile.ZipFile, keep: Callable[[str, Any], None] | None) -> Plan:
    entries: dict[str, zipfile.ZipInfo] = {}
    for one in box.infolist():
        if one.filename in entries:
            raise Damaged(one.filename, "is in the file twice")
        if one.flag_bits & 0x1:
            raise Damaged(one.filename, "is locked with a password")
        entries[one.filename] = one

    def load(name: str, most: int) -> Any:
        found = entries.get(name)
        if found is None:
            return None
        if found.file_size > most:
            raise Damaged(name, f"can be at most {most} bytes")
        with box.open(found) as file:
            data = file.read(most + 1)
        if len(data) > most:
            raise Damaged(name, f"can be at most {most} bytes")
        try:
            return json.loads(data.decode("utf-8-sig")) if name.endswith(".json") else data.decode("utf-8-sig")
        except (UnicodeDecodeError, RecursionError) as error:
            raise Damaged(name, "isn't UTF-8 text, or is nested too deep") from error
        except ValueError as error:
            raise Damaged(name, f"isn't valid JSON: {error}") from error

    head = load("backup.json", SMALL)
    if head is None:
        raise Foreign("backup.json", "is missing: this isn't an L-Ai backup")
    top = Fields(head, "backup.json")
    if top.raw("format") != FORMAT:
        raise Foreign("backup.json.format", f'must be "{FORMAT}"')
    version = top.raw("version")
    if type(version) is not int or version < 1:
        raise Damaged("backup.json.version", "must be a whole number")
    if version > VERSION:
        raise TooNew(version)
    made_at = top.number("made_at", 0)
    made_by = top.text("made_by", 100) or ""

    settings = _settings(load("settings.json", SMALL))
    main = load("main.md", 2_000_000)
    if main is not None:
        main = text(main, 2_000_000, "main.md")
    projects = [
        _project(one, f"projects.json[{n}]") for n, one in enumerate(_list(load("projects.json", BIG), "projects.json"))
    ]
    connectors = [
        _connector(one, f"connectors.json[{n}]")
        for n, one in enumerate(_list(load("connectors.json", BIG), "connectors.json"))
    ]
    scheduled = [
        _scheduled(one, f"scheduled.json[{n}]")
        for n, one in enumerate(_list(load("scheduled.json", BIG), "scheduled.json"))
    ]
    reminders = [
        _reminder(one, f"reminders.json[{n}]")
        for n, one in enumerate(_list(load("reminders.json", BIG), "reminders.json"))
    ]
    prompts = [
        _prompt(one, f"prompts.json[{n}]") for n, one in enumerate(_list(load("prompts.json", BIG), "prompts.json"))
    ]
    files = [_file(one, f"files.json[{n}]") for n, one in enumerate(_list(load("files.json", BIG), "files.json"))]
    names = sorted(name for name in entries if name.startswith("chats/") and name.endswith(".json"))
    if len(names) > MOST_CHATS:
        raise Damaged("chats", f"can have at most {MOST_CHATS} chats")
    chats = [_chat(load(name, BIG), name) for name in names]

    for kind, found in (("projects.json", projects), ("connectors.json", connectors), ("scheduled.json", scheduled),
                        ("files.json", files), ("chats", chats)):  # fmt: skip
        _unique([one["id"] for one in found], kind)
    _unique([message["id"] for chat in chats for message in chat["messages"]], "chats (message ids)")
    known_files = {one["id"]: one for one in files}
    for project in projects:
        _unique(project["files"], f"{project['where']}.files")
        for n, id in enumerate(project["files"]):
            if id not in known_files:
                raise Damaged(f"{project['where']}.files[{n}]", f'names the file "{id}", which isn\'t in files.json')
            if not known_files[id]["text"].strip():
                raise Damaged(f"{project['where']}.files[{n}]", f'names the file "{id}", which has no text')
    for chat in chats:
        for message in chat["messages"]:
            for part in message["parts"]:
                if part["kind"] == "file" and part["file"] not in known_files:
                    raise Damaged(part["where"], f'names the file "{part["file"]}", which isn\'t in files.json')

    contents: dict[str, int] = {}
    for item in files:
        for hash, size in [
            (item["sha256"], item["size"]),
            *((picture, None) for picture in item["about"].get("pictures", [])),
        ]:
            entry = entries.get(f"files/{hash}")
            if entry is None:
                raise Damaged(f"files/{hash}", f"is missing, but {item['where']} needs it")
            if size is not None and entry.file_size != size:
                raise Damaged(f"files/{hash}", f"has {entry.file_size} bytes, but {item['where']} says {size}")
            if entry.file_size > LARGEST:
                raise Damaged(f"files/{hash}", f"can be at most {LARGEST} bytes")
            contents[hash] = entry.file_size
    if keep:
        for hash, size in contents.items():
            with box.open(entries[f"files/{hash}"]) as file:
                keep(hash, _Checked(file, hash, size))
    return Plan(
        made_at, made_by, settings, main, projects, connectors, scheduled, reminders, prompts, files, chats, contents
    )  # fmt: skip


class _Checked:
    """Reads a file from the backup, and complains at the end when it isn't what it should be."""

    def __init__(self, file: IO[bytes], hash: str, size: int) -> None:
        self.file, self.hash, self.size = file, hash, size
        self.sum = hashlib.sha256()
        self.count = 0

    def read(self, most: int = -1) -> bytes:
        data = self.file.read(min(most, self.size + 1 - self.count) if most >= 0 else self.size + 1 - self.count)
        self.count += len(data)
        self.sum.update(data)
        if self.count > self.size:
            raise Damaged(f"files/{self.hash}", "is bigger than it says")
        if not data and self.sum.hexdigest() != self.hash:
            raise Damaged(f"files/{self.hash}", "doesn't have the content that its name says (SHA-256)")
        return data


def _unique(ids: list[str], where: str) -> None:
    seen: set[str] = set()
    for one in ids:
        if one in seen:
            raise Damaged(where, f'has the id "{one}" twice')
        seen.add(one)


def _list(value: Any, where: str) -> list[Any]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise Damaged(where, "must be a list")
    return value


def _settings(value: Any) -> dict[str, Any]:
    from .settings import CHOICES

    if value is None:
        return {}
    found = Fields(value, "settings.json")
    taken = {}
    for name in SETTINGS:
        if found.has(name):
            if not CHOICES[name][1](found.raw(name)):
                raise Damaged(found.at(name), "isn't a value that L-Ai knows")
            taken[name] = found.raw(name)
    return taken


def _model(found: Fields, key: str = "model") -> str | None:
    return found.text(key, 300, None) or None


def _project(value: Any, where: str) -> dict[str, Any]:
    found = Fields(value, where)
    connectors = found.raw("connectors")
    if connectors is not None:
        connectors = [
            an_id(one, f"{found.at('connectors')}[{n}]") for n, one in enumerate(found.list("connectors", 1000))
        ]
    created = found.number("created", time.time())
    return {
        "where": where, "id": found.id("id"), "name": " ".join(found.words("name", 80).split()),
        "instructions": found.text("instructions", 1_000_000), "model": _model(found), "connectors": connectors,
        "files": [an_id(one, f"{found.at('files')}[{n}]") for n, one in enumerate(found.list("files", MOST_FILES))],
        "created": created, "updated": found.number("updated", created),
    }  # fmt: skip


def _connector(value: Any, where: str) -> dict[str, Any]:
    from .connectors import CantConnect, tidy

    found = Fields(value, where)
    try:
        address = tidy(found.words("address", 2000))
    except CantConnect as error:
        raise Damaged(found.at("address"), "must be an https address, or http on this computer") from error
    return {
        "where": where, "id": found.id("id"), "name": " ".join(found.words("name", 40).split()), "address": address,
        "enabled": found.flag("enabled", True), "local_only": found.flag("local_only", False),
        "only_asked": found.flag("only_asked", False), "client_id": found.text("client_id", 500, None) or None,
        "created": found.number("created", time.time()),
    }  # fmt: skip


def _scheduled(value: Any, where: str) -> dict[str, Any]:
    from .scheduled import AHEAD, LONGEST, USEFUL

    found = Fields(value, where)
    days = found.list("days", 7, need=True)
    if not days or any(type(day) is not int or not 0 <= day <= 6 for day in days):
        raise Damaged(found.at("days"), "must be a list of whole numbers from 0 (Monday) to 6 (Sunday)")
    clock = found.words("time", 5)
    if not CLOCK.fullmatch(clock) or int(clock[:2]) > 23:
        raise Damaged(found.at("time"), "must be a time like 07:30")
    lookups = []
    for n, one in enumerate(found.list("lookups", 10)):
        about = Fields(one, f"{found.at('lookups')}[{n}]")
        tool = about.text("tool", 200, None)
        values = about.json("values", 4000) if tool else None
        if tool and not isinstance(values, dict):
            raise Damaged(about.at("values"), "must be an object when there is a tool")
        lookups.append({"connector": about.id("connector"), "name": about.text("name", 80), "tool": tool or None,
                        "values": values})  # fmt: skip
    ahead, useful = found.whole("ahead", 0, 0, 7), found.whole("useful", 6, 1, 72)
    if ahead not in AHEAD or useful not in USEFUL:
        raise Damaged(found.at("ahead" if ahead not in AHEAD else "useful"), "isn't a value that L-Ai knows")
    return {
        "where": where, "id": found.id("id"), "name": " ".join(found.words("name", 60).split()),
        "days": sorted(set(days)), "time": clock, "wish": found.text("wish", LONGEST), "lookups": lookups,
        "ahead": ahead, "useful": useful, "model": _model(found), "enabled": found.flag("enabled", True),
        "example": found.text("example", 40, None) or None, "created": found.number("created", time.time()),
    }  # fmt: skip


def _reminder(value: Any, where: str) -> dict[str, Any]:
    from .own.reminders import AGAIN, LONGEST

    found = Fields(value, where)
    at = found.words("at", 16)
    try:
        if not MINUTE.fullmatch(at):
            raise ValueError
        datetime.fromisoformat(at)
    except ValueError as error:
        raise Damaged(found.at("at"), "must be a time like 2026-03-29T07:30") from error
    return {
        "where": where, "text": " ".join(found.words("text", LONGEST).split()), "at": at,
        "again": found.choice("again", ("", *AGAIN), ""), "chat": found.id("chat", need=False),
        "created": found.number("created", time.time()),
    }  # fmt: skip


def _prompt(value: Any, where: str) -> dict[str, Any]:
    found = Fields(value, where)
    return {
        "where": where, "name": " ".join(found.words("name", LONGEST_PROMPT_NAME).split()),
        "text": found.words("text", LONGEST_PROMPT), "created": found.number("created", time.time()),
    }  # fmt: skip


def _file(value: Any, where: str) -> dict[str, Any]:
    found = Fields(value, where)
    hash = found.words("sha256", 64)
    if not HASH.fullmatch(hash):
        raise Damaged(found.at("sha256"), "must be 64 letters 0-9 and a-f")
    type = found.choice("type", tuple(TYPES))
    about_found = found.object("about") or Fields({}, found.at("about"))
    about: dict[str, Any] = {"kind": TYPES[type]}
    if about["kind"] == "image":
        about["width"] = about_found.whole("width", 0, 0, 100_000)
        about["height"] = about_found.whole("height", 0, 0, 100_000)
    if about["kind"] == "pdf":
        about["pages"] = about_found.whole("pages", 0, 0, 1_000_000)
        pictures = about_found.list("pictures", 10_000)
        for n, one in enumerate(pictures):
            if not isinstance(one, str) or not HASH.fullmatch(one):
                raise Damaged(f"{about_found.at('pictures')}[{n}]", "must be the SHA-256 of a picture in files/")
        about["pictures"] = pictures
        if about_found.has("read"):
            about["read"] = about_found.whole("read", 0, 0, 1_000_000)
    return {
        "where": where, "id": found.id("id"), "name": " ".join(found.words("name", 200).split()), "type": type,
        "size": found.whole("size", 0, 1, LARGEST), "sha256": hash, "text": found.text("text", LARGEST_TEXT),
        "about": about, "created": found.number("created", time.time()),
    }  # fmt: skip


def _chat(value: Any, where: str) -> dict[str, Any]:
    found = Fields(value, where)
    created = found.number("created", time.time())
    messages: list[dict[str, Any]] = []
    previous: str | None = None
    at = created
    ids: set[str] = set()
    shown: dict[str | None, int] = {}
    for n, one in enumerate(found.list("messages", MOST_MESSAGES, need=True)):
        message = _message(one, f"{where}.messages[{n}]", previous, at)
        if message["parent"] is not None and message["parent"] not in ids:
            message["outside"] = True  # it may be here already; that is found out when it is restored
        ids.add(message["id"])
        if message["shown"]:
            shown[message["parent"]] = shown.get(message["parent"], 0) + 1
            if shown[message["parent"]] > 1:
                raise Damaged(message["where"], "is shown, but another version of it is shown too")
        messages.append(message)
        previous, at = message["id"], message["created"]
    return {
        "where": where, "id": found.id("id"), "title": " ".join((found.text("title", 300) or "").split()),
        "project": found.id("project", need=False), "model": _model(found),
        "think": None if found.raw("think") is None else found.flag("think", False),
        "pinned": found.flag("pinned", False), "archived": found.flag("archived", False),
        "today": found.flag("today", False), "created": created,
        "updated": found.number("updated", at), "messages": messages,
    }  # fmt: skip


def _message(value: Any, where: str, previous: str | None, before: float) -> dict[str, Any]:
    found = Fields(value, where)
    role = found.choice("role", ("person", "assistant"))
    created = found.number("created", before + 0.001)
    parent = found.id("parent", need=False) if found.has("parent") else previous
    problem: dict[str, Any] | None = None
    if (said := found.object("problem")) is not None:
        problem = {"kind": said.words("kind", 100)}
        if said.has("detail"):
            problem["detail"] = said.text("detail", 2000)
    parts = [
        _part(one, f"{where}.parts[{n}]", role, n) for n, one in enumerate(found.list("parts", MOST_PARTS, need=True))
    ]
    first = parts[0]["kind"] if parts else None
    for part in parts:
        if part["kind"] == "facts" and first != "scheduled":
            raise Damaged(part["where"], 'can only be in a message that begins with a "scheduled" part')
    return {
        "where": where, "id": found.id("id"), "parent": parent, "shown": found.flag("shown", True), "role": role,
        "state": found.choice("state", ("done", "stopped", "failed", "interrupted", "writing", "waiting"), "done"),
        "problem": problem, "model": _model(found), "private": role == "assistant" and found.flag("private", False),
        "created": created, "finished": found.number("finished", created), "parts": parts,
        "usage": _usage(found) if role == "assistant" else None,
    }  # fmt: skip


def _usage(found: Fields) -> dict[str, float] | None:
    if (said := found.object("usage")) is None:
        return None
    whole = {name: said.whole(name, 0, 0, 10**12) for name in ("read", "written") if said.has(name)}
    return whole | {name: said.number(name, 0) for name in ("seconds", "cost") if said.has(name)}


def _part(value: Any, where: str, role: str, number: int) -> dict[str, Any]:
    found = Fields(value, where)
    of_reply = ("text", "file", "thought", "step", "note", "suggestion", "action", "scheduled", "facts")
    allowed = ("quote", "text", "file") if role == "person" else of_reply
    kind = found.choice("kind", allowed)
    words = found.text("text", MOST_TEXT) or ""
    part: dict[str, Any] = {"where": where, "kind": kind, "text": words, "data": None}
    data = found.object("data") or Fields({}, found.at("data"))
    match kind:
        case "file":
            part["file"] = data.id("id")
        case "quote":
            if not words.strip():
                raise Damaged(found.at("text"), "must be the words that are quoted")
            part["data"] = {"message": data.id("message")}
        case "step":
            part["data"] = {"what": data.choice("what", STEPS), "state": "done"}
        case "note":
            part["data"] = {"what": data.choice("what", NOTES)}
            if data.has("name"):
                part["data"]["name"] = data.text("name", 200)
            if data.has("percent"):
                part["data"]["percent"] = data.number("percent", 0, 0, 100)
            if data.has("count"):
                part["data"]["count"] = data.number("count", 0)
            if data.has("since"):
                part["data"]["since"] = data.number("since", 0)
            if data.has("problem"):
                part["data"]["problem"] = data.text("problem", 40)
        case "suggestion":
            if not words.strip() or len(words) > 2000:
                raise Damaged(found.at("text"), "must be a line of at most 2000 letters")
            part["data"] = {"heading": data.text("heading", 200, None) or None,
                            "state": data.choice("state", ("open", "added", "declined"), "open")}  # fmt: skip
            if data.has("from"):
                part["data"]["from"] = data.text("from", 80)
        case "action":
            part["data"] = _action(data)
        case "scheduled":
            if number:
                raise Damaged(where, 'a "scheduled" part can only be the first one')
            slot = data.text("slot", 16, None)
            if slot is not None and not MINUTE.fullmatch(slot):
                raise Damaged(data.at("slot"), "must be a time like 2026-03-29T07:30, or null")
            day = data.words("day", 10)
            if not DAY.fullmatch(day):
                raise Damaged(data.at("day"), "must be a day like 2026-03-29")
            part["data"] = {"scheduled": data.id("scheduled"), "name": data.text("name", 80), "slot": slot, "day": day}
        case "facts":
            part["data"] = _facts(data)
    return part


def _action(data: Fields) -> dict[str, Any]:
    state = data.choice("state", (*ENDED, "asking", "running"))
    found: dict[str, Any] = {
        "action": "", "connector": data.id("connector"), "where": data.text("where", 80),
        "tool": data.words("tool", 200),
        "title": data.text("title", 300), "changes": data.flag("changes", False),
        "input": data.json("input", 1_000_000),
        "state": "dropped" if state in ("asking", "running") else state,
    }  # fmt: skip
    if not isinstance(found["input"], dict):
        raise Damaged(data.at("input"), "must be an object")
    if (meant := data.object("meant")) is not None:
        found["meant"] = {text(key, 100, meant.at("")): text(value, 300, meant.at(key)) for key, value in
                          list(meant.value.items())[:100]}  # fmt: skip
    if data.has("problem"):
        found["problem"] = data.text("problem", 40)
    return found


def _facts(data: Fields) -> dict[str, Any]:
    groups = []
    for n, one in enumerate(data.list("groups", 5)):
        group = Fields(one, f"{data.at('groups')}[{n}]")
        entries = []
        for m, item in enumerate(group.list("entries", 500)):
            entry = Fields(item, f"{group.at('entries')}[{m}]")
            day = entry.text("day", 10, None)
            if day is not None and not DAY.fullmatch(day):
                raise Damaged(entry.at("day"), "must be a day like 2026-03-29, or null")
            entries.append({"title": entry.text("title", 500), "from": entry.text("from", 80),
                            "time": entry.text("time", 20, None), "day": day})  # fmt: skip
        groups.append({"what": group.choice("what", GROUPS), "count": group.whole("count", len(entries), 0, 100_000),
                       "entries": entries})  # fmt: skip
    pairs = []
    for key, inner in (("texts", "text"), ("trouble", "problem")):
        found = []
        for n, one in enumerate(data.list(key, 50)):
            item = Fields(one, f"{data.at(key)}[{n}]")
            found.append({"from": item.text("from", 80), inner: item.text(inner, 1500 if inner == "text" else 40)})
        pairs.append(found)
    return {
        "groups": groups, "ahead": data.whole("ahead", 0, 0, MOST_DAYS), "why": data.text("why", 40),
        "looked": data.flag("looked", bool(groups)), "texts": pairs[0], "trouble": pairs[1],
    }  # fmt: skip


# --- writing


def write(
    folder: Path, target: Path, main: str, settings: dict[str, Any], made_by: str, password: str | None = None
) -> dict[str, int]:
    """Puts everything into [target], next to which nothing half done stays. Runs beside the engine: it reads the
    database on its own, all of it from one moment. With a [password], it is locked while it is written: not even for
    a moment does it lie there open."""
    db = sqlite3.connect(f"{(folder / 'l-ai.db').as_uri()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    unfinished = target.with_name(target.name + ".part")
    try:
        db.execute("BEGIN")
        with (
            unfinished.open("wb") as file,
            Lock(file, password) if password else contextlib.nullcontext(file) as out,
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as box,
        ):
            counts, version = _write(db, folder / "files", box, main, settings)
            head = {"format": FORMAT, "version": version, "made_at": time.time(), "made_by": made_by, "counts": counts}
            box.writestr("backup.json", _json(head))
        unfinished.replace(target)
        return counts
    except BaseException:
        unfinished.unlink(missing_ok=True)
        raise
    finally:
        db.close()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _write(
    db: sqlite3.Connection, files: Path, box: zipfile.ZipFile, main: str, settings: dict[str, Any]
) -> tuple[dict[str, int], int]:
    """How many of each kind, and the version of the format that this takes."""
    box.writestr("settings.json", _json(settings))
    box.writestr("main.md", main)
    rows = db.execute("SELECT * FROM connectors WHERE address NOT LIKE 'l-ai:%' ORDER BY created_at").fetchall()
    connectors = len(rows)
    box.writestr("connectors.json", _json([{
        "id": row["id"], "name": row["name"], "address": row["address"], "enabled": bool(row["enabled"]),
        "local_only": bool(row["local_only"]), "only_asked": bool(row["only_asked"]), "client_id": row["client_id"],
        "created": row["created_at"],
    } for row in rows]))  # fmt: skip
    rows = db.execute("SELECT * FROM scheduled ORDER BY created_at").fetchall()
    box.writestr("scheduled.json", _json([{
        "id": row["id"], "name": row["name"], "days": json.loads(row["days"]), "time": row["time"], "wish": row["wish"],
        "lookups": json.loads(row["lookups"]), "ahead": row["ahead"], "useful": row["useful"], "model": row["model"],
        "enabled": bool(row["enabled"]), "example": row["example"], "created": row["created_at"],
    } for row in rows]))  # fmt: skip
    # Those that lie ahead. What was said already is over.
    rows = db.execute("SELECT * FROM reminders WHERE told IS NULL ORDER BY at, id").fetchall()
    reminders = len(rows)
    box.writestr("reminders.json", _json([{
        "text": row["text"], "at": row["at"][:16].replace(" ", "T"), "again": row["again"], "chat": row["chat"],
        "created": row["created_at"],
    } for row in rows]))  # fmt: skip

    prompts = db.execute("SELECT * FROM prompts ORDER BY created_at, rowid").fetchall()
    box.writestr("prompts.json", _json([
        {"name": row["name"], "text": row["text"], "created": row["created_at"]} for row in prompts
    ]))  # fmt: skip

    # The files that are still there. A part whose file is gone is left out.
    kept: dict[str, dict[str, Any]] = {}
    for row in db.execute("SELECT * FROM files ORDER BY created_at"):
        about = json.loads(row["about"])
        if not (files / row["hash"]).is_file():
            continue
        about["pictures"] = [one for one in about.get("pictures", []) if (files / one).is_file()]
        if about["kind"] != "pdf":
            del about["pictures"]
        kept[row["id"]] = {
            "id": row["id"], "name": row["name"], "type": row["type"], "size": row["size"], "sha256": row["hash"],
            "text": row["text"], "about": about, "created": row["created_at"],
        }  # fmt: skip

    used: set[str] = set()
    of_projects: dict[str, list[str]] = {}
    for row in db.execute("SELECT project, file FROM project_files ORDER BY added_at, rowid"):
        if row["file"] in kept:
            of_projects.setdefault(row["project"], []).append(row["file"])
    rows = db.execute("SELECT * FROM projects WHERE deleted_at IS NULL ORDER BY created_at").fetchall()
    projects = {row["id"] for row in rows}
    box.writestr("projects.json", _json([{
        "id": row["id"], "name": row["name"], "instructions": row["instructions"], "model": row["model"],
        "connectors": json.loads(row["connectors"]) if row["connectors"] else None,
        "files": of_projects.get(row["id"], []), "created": row["created_at"], "updated": row["updated_at"],
    } for row in rows]))  # fmt: skip
    used.update(*(of_projects.get(id, []) for id in projects))

    private = _private(db)
    chats = messages = 0
    newer = False  # whether there is something in it that version 1 doesn't know
    for chat in db.execute(f"SELECT * FROM chats WHERE {KEPT} ORDER BY created_at").fetchall():
        found = _chat_out(db, chat, private, kept, used)
        found["project"] = chat["project"] if chat["project"] in projects else None
        box.writestr(f"chats/{chat['id']}.json", _json(found))
        chats += 1
        messages += len(found["messages"])
        replies = (one for one in found["messages"] if one["role"] == "assistant")
        newer = newer or any(part["kind"] == "file" for one in replies for part in one["parts"])
    listed = [kept[id] for id in kept if id in used]
    box.writestr("files.json", _json(listed))
    written: set[str] = set()
    for one in listed:
        for hash in (one["sha256"], *one["about"].get("pictures", [])):
            if hash not in written:
                squeezed = one["type"] == "text/plain"  # all others are packed already
                box.write(files / hash, f"files/{hash}", zipfile.ZIP_DEFLATED if squeezed else zipfile.ZIP_STORED)
                written.add(hash)
    counts = {
        "chats": chats, "messages": messages, "projects": len(projects), "connectors": connectors, "files": len(listed),
        "scheduled": db.execute("SELECT count(*) FROM scheduled").fetchone()[0], "reminders": reminders,
        "prompts": len(prompts),
    }  # fmt: skip
    newer = newer or any(one["type"] not in FIRST_TYPES for one in listed)
    return counts, VERSION if newer else 1


def _private(db: sqlite3.Connection) -> set[str]:
    """The messages that read something that must stay on this computer."""
    rows = db.execute(
        "SELECT message FROM turns WHERE private OR connector IN (SELECT id FROM connectors WHERE local_only) "
        "UNION SELECT message FROM actions WHERE message IS NOT NULL AND "
        "(private OR connector IN (SELECT id FROM connectors WHERE local_only)) "
        "UNION SELECT id FROM messages WHERE private"
    )
    return {row[0] for row in rows}


def _chat_out(
    db: sqlite3.Connection, chat: sqlite3.Row, private: set[str], kept: dict[str, Any], used: set[str]
) -> dict[str, Any]:
    rows = db.execute("SELECT * FROM messages WHERE chat = ? ORDER BY created_at, rowid", (chat["id"],)).fetchall()
    parts: dict[str, list[sqlite3.Row]] = {}
    for part in db.execute(
        "SELECT parts.* FROM parts JOIN messages ON messages.id = parts.message WHERE chat = ? ORDER BY position",
        (chat["id"],),
    ):
        parts.setdefault(part["message"], []).append(part)
    children: dict[str | None, list[sqlite3.Row]] = {}
    for row in rows:
        children.setdefault(row["parent"], []).append(row)
    ordered: list[dict[str, Any]] = []
    secret: dict[str, bool] = {}  # whether a message knew something private, or came after one that did

    def walk(parent: str | None) -> Iterator[sqlite3.Row]:
        for row in children.get(parent, []):
            yield row
            yield from walk(row["id"])

    for row in walk(None):
        secret[row["id"]] = row["id"] in private or secret.get(row["parent"] or "", False)
        state = {"writing": "interrupted", "waiting": "done"}.get(row["state"], row["state"])
        ordered.append({
            "id": row["id"], "parent": row["parent"], "shown": bool(row["shown"]), "role": row["role"],
            "state": state, "problem": json.loads(row["problem"]) if row["problem"] else None, "model": row["model"],
            "private": row["role"] == "assistant" and secret[row["id"]], "created": row["created_at"],
            "finished": row["finished_at"] or row["created_at"],
            **({"usage": json.loads(row["usage"])} if row["usage"] else {}),
            "parts": [one for part in parts.get(row["id"], []) if (one := _part_out(part, kept, used))],
        })  # fmt: skip
    return {
        "id": chat["id"], "title": chat["title"], "model": chat["model"],
        "think": None if chat["think"] is None else bool(chat["think"]), "pinned": chat["pinned_at"] is not None,
        "archived": chat["archived_at"] is not None, "today": chat["kind"] == "today", "created": chat["created_at"],
        "updated": chat["updated_at"],
        "messages": ordered,
    }  # fmt: skip


def _part_out(row: sqlite3.Row, kept: dict[str, Any], used: set[str]) -> dict[str, Any] | None:
    data = json.loads(row["data"]) if row["data"] else None
    kind = row["kind"]
    if kind == "file":
        if not data or data.get("id") not in kept:
            return None
        used.add(data["id"])
        data = {"id": data["id"]}
    elif kind == "step":
        if not data or data.get("what") not in STEPS:
            return None  # what was only meant for the moment
        data = {"what": data["what"], "state": "done"}
    elif kind == "action" and data:
        data = {
            key: value for key, value in data.items() if key not in ("action", "why", "again", "pictures", "folder")
        }
    elif kind == "note" and (not data or data.get("what") not in NOTES):
        return None
    return {"kind": kind, "text": row["text"], "data": data}


# --- room on the disk


def check_room(folder: Path, needed: int) -> None:
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        return
    if free < needed + ROOM:
        raise NoRoom


def copy_into(folder: Path) -> Callable[[str, Any], None]:
    """Keeps a file from a backup among the files, named by its content, unless it is there already."""

    def keep(hash: str, source: IO[bytes]) -> None:
        path = folder / hash
        if path.is_file():
            while source.read(1 << 20):  # still checked, so that a damaged backup is found out
                pass
            return
        folder.mkdir(parents=True, exist_ok=True)
        number, unfinished = tempfile.mkstemp(suffix=".part", dir=folder)
        try:
            with open(number, "wb") as file:
                while data := source.read(1 << 20):
                    file.write(data)
            Path(unfinished).replace(path)
        except BaseException:
            Path(unfinished).unlink(missing_ok=True)
            raise

    return keep
