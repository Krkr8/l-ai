"""Chats from other assistants: the file that ChatGPT or Claude gives to a person who asks for their data.

Nobody promises what these files look like, and they change. So what isn't understood is left out and counted, and
everything else still comes. Each chat and each message gets an id that is made from the one it had there. That way the
same file can be brought twice, or a newer one later, and only what is new is added.
"""

import asyncio
import codecs
import contextlib
import hashlib
import json
import re
import time
import zipfile
from collections.abc import AsyncIterator, Callable, Generator, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import IO, Any

from . import pictures
from .backup import LATEST, MOST_TEXT, Plan
from .backups import Backups, CantBackUp, Restoring
from .files import LARGEST, CantRead

STEP = 1 << 20  # bytes that are read at once, at least
LONGEST = 400_000_000  # letters of one chat
MOST_NODES = 50_000  # in one chat
OFTEN = 0.2  # seconds between two reports to the pages

LISTS = re.compile(r"conversations(-\d+)?\.json", re.I)
FILE = re.compile(r"file[-_][0-9A-Za-z]+")  # how ChatGPT calls a file, in its name and wherever it is spoken of
# Where ChatGPT put the sources of a sentence. They lead nowhere without its page.
MARKS = re.compile("\ue200[^\ue201]*\ue201|【[^】]{0,80}†[^】]{0,80}】")
SPACE = re.compile(r"[ \t\r\n]*")
END = object()


class Broken(Exception):
    """It ends in the middle, or isn't JSON."""


class Unknown(Broken):
    """It never was such a file, as far as one can see."""


@dataclass
class Along:
    """A file that belongs to a message."""

    name: str
    entry: zipfile.ZipInfo | None = None
    text: str | None = None  # all that is left of it

    @property
    def there(self) -> bool:
        return self.entry is not None or bool(self.text)


@dataclass
class Node:
    """One step of a chat as the other side keeps it. A reply can have many: thoughts, lookups, and what it says."""

    id: str
    parent: str | None
    role: str = ""  # person, assistant, or nothing for what was never shown
    text: str = ""
    files: list[Along] = field(default_factory=list)
    at: float | None = None
    hidden: bool = False  # something was there that can't be shown here

    @property
    def asks(self) -> bool:
        return self.role == "person" and bool(self.text or self.files)


@dataclass
class Talk:
    source: str
    id: str
    title: str
    created: float
    updated: float
    archived: bool
    messages: list[dict[str, Any]]

    def files(self) -> Iterator[Along]:
        return (part["file"] for one in self.messages for part in one["parts"] if part["kind"] == "file")


# --- reading the file


def each(file: IO[bytes]) -> Iterator[Any]:
    """The entries of a JSON list, one after the other: all at once they could take more memory than there is."""
    decoder = json.JSONDecoder()
    decode = codecs.getincrementaldecoder("utf-8-sig")("replace").decode
    text, at, ended = "", 0, False

    def more() -> None:
        nonlocal text, at, ended
        # At least as much again as there is, so that a long chat isn't tried over and over.
        data = file.read(max(STEP, len(text) - at))
        ended = not data
        text, at = text[at:] + decode(data, final=ended), 0
        if len(text) > LONGEST:
            raise Broken("a chat is too long")

    def sign() -> str:
        """The next one that isn't a space."""
        nonlocal at
        while True:
            found = SPACE.match(text, at)
            at = found.end() if found else at
            if at < len(text):
                return text[at]
            if ended:
                raise Broken("it ends in the middle")
            more()

    if sign() != "[":
        raise Unknown("it isn't a list")
    at += 1
    if sign() == "]":
        return
    while True:
        try:
            value, end = decoder.raw_decode(text, at)
        except RecursionError as error:
            raise Broken("it is nested too deep") from error
        except ValueError as error:
            if ended:
                raise Broken(str(error)) from error
            more()
            continue
        if end == len(text) and not ended:
            more()  # a number could go on
            continue
        yield value
        at = end
        if (found := sign()) == "]":
            return
        if found != ",":
            raise Broken("there is no comma between two chats")
        at += 1
        sign()


def talks(path: Path, unseen: str) -> Generator[Talk | None]:
    """The chats in the file. None stands for each one that is empty or can't be understood. [unseen] is said in place
    of a reply that had no words."""
    try:
        if not zipfile.is_zipfile(path):  # somebody unpacked it
            with path.open("rb") as file:
                yield from (_understood(one, {}, unseen) for one in each(file))
            return
        with zipfile.ZipFile(path) as box:
            lists: list[zipfile.ZipInfo] = []
            files: dict[str, zipfile.ZipInfo] = {}
            for entry in box.infolist():
                name = PurePosixPath(entry.filename).name
                if LISTS.fullmatch(name):
                    lists.append(entry)
                elif found := FILE.match(name):
                    files.setdefault(found[0], entry)
            if not lists:
                raise Unknown("there are no chats in it")
            for entry in sorted(lists, key=lambda one: one.filename):
                with box.open(entry) as file:
                    yield from (_understood(one, files, unseen) for one in each(file))
    except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError, NotImplementedError, RuntimeError) as error:
        raise Broken(str(error)) from error


def _understood(value: Any, files: dict[str, zipfile.ZipInfo], unseen: str) -> Talk | None:
    if not isinstance(value, dict):
        return None
    if isinstance(value.get("mapping"), dict):
        source, id, title = "ChatGPT", value.get("conversation_id") or value.get("id"), value.get("title")
        created, updated = _time(value.get("create_time")), _time(value.get("update_time"))
        nodes, leaf = _of_chatgpt(value, files), value.get("current_node")
    elif isinstance(value.get("chat_messages"), list):
        source, id, title = "Claude", value.get("uuid"), value.get("name")
        created, updated = _time(value.get("created_at")), _time(value.get("updated_at"))
        nodes, leaf = _of_claude(value), value.get("current_leaf_message_uuid")
    else:
        return None
    if not isinstance(id, str) or not id or len(nodes) > MOST_NODES:
        return None
    times = [one.at for one in nodes if one.at is not None]
    created = created or min(times, default=time.time())
    messages = _together(nodes, leaf, created, lambda one: _id(source, id, one), unseen)
    if not messages:
        return None
    return Talk(
        source, _id(source, id), " ".join(_clean(title).split())[:300], created,
        updated or max([created, *times]), value.get("is_archived") is True, messages,
    )  # fmt: skip


def _id(*names: str) -> str:
    return hashlib.sha256("/".join(names).encode(errors="replace")).hexdigest()[:32]


def _time(value: Any) -> float | None:
    if isinstance(value, str):
        with contextlib.suppress(ValueError, OverflowError, OSError):
            value = datetime.fromisoformat(value).timestamp()
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < LATEST:
        return None
    return float(value)


def _clean(text: Any) -> str:
    """Half letters, which some programs write, can't be kept anywhere."""
    if not isinstance(text, str):
        return ""
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace").strip()[:MOST_TEXT]


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _objects(value: Any) -> list[dict[str, Any]]:
    return [one for one in value if isinstance(one, dict)] if isinstance(value, list) else []


# --- ChatGPT


def _of_chatgpt(chat: dict[str, Any], files: dict[str, zipfile.ZipInfo]) -> list[Node]:
    found = []
    for id, entry in chat["mapping"].items():
        node = Node(id, _object(entry).get("parent"))
        found.append(node)
        message = _object(_object(entry).get("message"))
        about, content = _object(message.get("metadata")), _object(message.get("content"))
        node.at = _time(message.get("create_time"))
        if about.get("is_visually_hidden_from_conversation") or message.get("weight") == 0:
            continue
        role, kind = _object(message.get("author")).get("role"), content.get("content_type")
        parts = content.get("parts")
        parts = parts if isinstance(parts, list) else []
        if role == "tool":
            # Among what tools found, only the pictures that were made for the person are part of the answer.
            made = [one for one in _objects(parts) if _object(one.get("metadata")).keys() & {"dalle", "generation"}]
            node.role, node.files = "assistant", _pictures(made, files, {})
            node.hidden = True
        elif kind not in ("text", "multimodal_text"):
            node.role, node.hidden = ("assistant" if role == "assistant" else ""), True
        elif role == "assistant" and (message.get("recipient") or "all") != "all":
            node.role, node.hidden = "assistant", True  # an order to a tool
        elif role in ("user", "assistant"):
            node.role = "person" if role == "user" else "assistant"
            names = {one["id"]: _clean(one.get("name")) for one in _objects(about.get("attachments"))
                     if isinstance(one.get("id"), str)}  # fmt: skip
            node.files = _pictures(_objects(parts), files, names)
            node.files += [Along(name or id, files.get(id)) for id, name in names.items()]
            said = [_clean(_object(one).get("text") if isinstance(one, dict) else one) for one in parts]
            node.text = _without_marks("\n\n".join(one for one in said if one), about)
    return found


def _pictures(parts: list[dict[str, Any]], files: dict[str, zipfile.ZipInfo], names: dict[str, str]) -> list[Along]:
    """Those among the parts of a message. Their names are taken out of [names]: the others are files."""
    found = []
    for part in parts:
        if part.get("content_type") != "image_asset_pointer":
            continue
        named = FILE.match(str(part.get("asset_pointer")).rpartition("//")[2])
        id = named[0] if named else ""
        entry = files.get(id)
        own = PurePosixPath(entry.filename).name.removeprefix(id).lstrip("-") if entry else ""
        found.append(Along(names.pop(id, "") or _clean(own) or "picture", entry))
    return found


def _without_marks(text: str, about: dict[str, Any]) -> str:
    for one in _objects(about.get("content_references")):
        mark, instead = one.get("matched_text"), one.get("alt")
        if isinstance(mark, str) and mark.strip() and isinstance(instead, str):
            text = text.replace(mark, instead)  # such as a link to the source
    return MARKS.sub("", text).strip()[:MOST_TEXT]


# --- Claude


def _of_claude(chat: dict[str, Any]) -> list[Node]:
    found: list[Node] = []
    entries = _objects(chat["chat_messages"])
    ids = [str(one.get("uuid") or number) for number, one in enumerate(entries)]
    # Older files don't say what follows what: then it is the order they stand in.
    tree = any(one.get("parent_message_uuid") in ids for one in entries)
    for id, entry in zip(ids, entries, strict=True):
        parent = entry.get("parent_message_uuid") if tree else found[-1].id if found else None
        blocks = _objects(entry.get("content"))
        said = [text for one in blocks if one.get("type") == "text" and (text := _clean(one.get("text")))]
        role = {"human": "person", "assistant": "assistant"}.get(str(entry.get("sender")), "")
        # The other field holds excuses for whatever isn't text, so it only counts when there is nothing better.
        text = "\n\n".join(said) if blocks else _clean(entry.get("text"))
        node = Node(id, parent, role, text[:MOST_TEXT], at=_time(entry.get("created_at")), hidden=bool(blocks))
        for one in _objects(entry.get("attachments")):
            name = _clean(one.get("file_name")) or "text"
            content = _clean(one.get("extracted_content"))
            node.files.append(Along(name if name.lower().endswith((".txt", ".md")) else f"{name}.txt", text=content)
                              if content else Along(name))  # fmt: skip
        node.files += [Along(_clean(one.get("file_name")) or "file") for one in _objects(entry.get("files"))]
        found.append(node)
    return found


# --- from many small steps to questions and replies

Run = tuple["Run | None", Node]


def _together(
    nodes: list[Node], leaf: Any, start: float, id: Callable[[str], str], unseen: str
) -> list[dict[str, Any]]:
    """The messages as L-Ai keeps them, each after the one it follows. Whatever lies between two questions is one
    reply. Where the other side has two ways to go on, they become versions."""
    by = {one.id: one for one in nodes}
    below: dict[str | None, list[Node]] = {}
    for one in nodes:
        below.setdefault(one.parent if one.parent in by else None, []).append(one)
    shown: set[str] = set()
    way = leaf if isinstance(leaf, str) and leaf in by else nodes[-1].id if nodes else None
    while way in by and way not in shown:
        shown.add(way)
        way = by[way].parent
    found: list[dict[str, Any]] = []
    made: set[str] = set()

    def add(node: Node, name: str, role: str, above: str | None, text: str, files: list[Along], **more: Any) -> str:
        parts = [_part("file", "", file) for file in files] + ([_part("text", text)] if text else [])
        at = node.at or (found[-1]["created"] if found else start)
        found.append({
            "where": "", "id": id(name), "parent": above, "shown": node.id in shown, "role": role, "state": "done",
            "problem": None, "model": None, "private": False, "created": at, "finished": at, "parts": parts,
            "usage": None, **more,
        })  # fmt: skip
        return id(name)

    def reply(run: Run | None, above: tuple[str, str] | None) -> tuple[str, str] | None:
        steps = []
        while run:
            run, one = run
            if one.role == "assistant" and (one.text or one.files or one.hidden):
                steps.append(one)
        if not steps:
            return above
        last = steps[0]
        if last.id not in made:
            made.add(last.id)
            steps.reverse()
            text = "\n\n".join(one.text for one in steps if one.text)[:MOST_TEXT]
            files = [file for one in steps for file in one.files]
            if not text and not files:
                text = f"[{unseen}]"
            add(last, last.id, "assistant", above[0] if above else None, text, files)
        return id(last.id), "assistant"

    waiting: list[tuple[Node, tuple[str, str] | None, Run | None]] = [
        (one, None, None) for one in reversed(below.get(None, []))
    ]
    while waiting:
        one, above, run = waiting.pop()
        next = below.get(one.id, [])
        if one.asks:
            if above and above[1] == "person":  # no reply came, or it was stopped before its first word
                above = add(one, f"{one.id} before", "assistant", above[0], "", [], state="stopped"), "assistant"
            above = add(one, one.id, "person", above[0] if above else None, one.text, one.files), "person"
            waiting += [(other, above, None) for other in reversed(next)]
            continue
        run = (run, one)
        after = reply(run, above) if not next or any(other.asks for other in next) else None
        waiting += [(other, after, None) if other.asks else (other, above, run) for other in reversed(next)]
    return found


def _part(kind: str, text: str, file: Along | None = None) -> dict[str, Any]:
    return {"where": "", "kind": kind, "text": text, "data": None, "file": file}


# --- bringing them here


class Imports:
    def __init__(self, backups: Backups) -> None:
        self.backups = backups
        self.store = backups.store
        self.files = backups.files
        self.hub = backups.hub
        self.say = backups.settings.say
        self.going: dict[str, int] | None = None  # how many chats are done, and of how many
        self._looked: dict[str, int] = {}  # upload: how many chats are in it
        self._stop = False
        self._told = 0.0

    async def look(self, content: AsyncIterator[bytes]) -> dict[str, Any]:
        """Takes in the file and says what is in it. Nothing is added yet."""
        token = await self.backups.receive(content)
        try:
            about, ids = await asyncio.to_thread(self._look, self.backups.upload(token), self.say("import.not_shown"))
        except BaseException as error:
            self.backups.forget(token)
            if isinstance(error, Broken):
                code = "import_unknown" if isinstance(error, Unknown) else "import_damaged"
                raise CantBackUp(code) from error
            raise
        here = self.store.one(
            "SELECT count(*) AS count FROM chats WHERE deleted_at IS NULL AND id IN (SELECT value FROM json_each(?))",
            json.dumps(ids),
        )
        self._looked[token] = about["chats"] + about["left"]
        return {"token": token, "here": here["count"] if here else 0, **about}

    def _look(self, path: Path, unseen: str) -> tuple[dict[str, Any], list[str]]:
        sources, ids, first, last = set(), [], LATEST, 0.0
        messages = files = left = 0
        for talk in talks(path, unseen):
            if talk is None:
                left += 1
                continue
            sources.add(talk.source)
            ids.append(talk.id)
            messages += len(talk.messages)
            files += sum(one.there for one in talk.files())
            first, last = min(first, talk.created), max(last, talk.updated)
        if left and not ids:
            raise Unknown("none of its chats can be understood")
        about = {
            "source": " + ".join(sorted(sources)), "chats": len(ids), "messages": messages, "files": files,
            "first": first if ids else None, "last": last if ids else None, "left": left,
        }  # fmt: skip
        return about, ids

    async def bring(self, token: str) -> dict[str, Any]:
        """Adds what isn't here yet, one chat after the other. When it ends in between, those that came stay."""
        if self.going:
            raise CantBackUp("import_busy")
        path, of = self.backups.upload(token), self._looked.pop(token, None)
        if of is None or not path.is_file():
            raise CantBackUp("gone")
        self.going, self._stop = {"done": 0, "of": of}, False
        adding = Restoring(self.backups, Plan(0, "", {}, None, [], [], [], [], [], [], []))
        added = {"files": 0, "missing": 0}
        reading = talks(path, self.say("import.not_shown"))
        try:
            with zipfile.ZipFile(path) if zipfile.is_zipfile(path) else contextlib.nullcontext() as box:
                while not self._stop and (talk := await asyncio.to_thread(next, reading, END)) is not END:
                    if isinstance(talk, Talk):
                        await self._add(talk, adding, added, box)
                    self.going["done"] += 1
                    self._tell(OFTEN)
        except Broken as error:  # it was read once already, so somebody changed it
            raise CantBackUp("import_damaged") from error
        finally:
            await asyncio.to_thread(reading.close)
            self.backups.forget(token)
            self.going = None
            self._tell()
            self.hub.tell("anew")  # every page loads everything again
        return {
            "chats": adding.added["chats"], "messages": adding.added["messages"], **added, "stopped": self._stop,
        }  # fmt: skip

    def stop(self) -> None:
        self._stop = True

    def _tell(self, every: float = 0) -> None:
        if time.monotonic() - self._told >= every:
            self._told = time.monotonic()
            self.hub.tell("importing", importing=self.going)

    async def _add(self, talk: Talk, adding: Restoring, added: dict[str, int], box: zipfile.ZipFile | None) -> None:
        ids = json.dumps([one["id"] for one in talk.messages])
        rows = self.store.all("SELECT id FROM messages WHERE id IN (SELECT value FROM json_each(?))", ids)
        known = {row["id"] for row in rows}
        for message in talk.messages:
            if message["id"] not in known and any(part["kind"] == "file" for part in message["parts"]):
                message["parts"] = await self._with_files(message["parts"], added, box)
        with self.store.together():
            adding.chat({
                "id": talk.id, "title": talk.title, "project": None, "model": None, "think": None, "pinned": False,
                "archived": talk.archived, "today": False, "created": talk.created, "updated": talk.updated,
                "messages": talk.messages,
            })  # fmt: skip

    async def _with_files(
        self, parts: list[dict[str, Any]], added: dict[str, int], box: zipfile.ZipFile | None
    ) -> list[dict[str, Any]]:
        """The parts of a message with its files. Of those that can't be taken, at least the name stays."""
        found, gone = [], []
        for part in parts:
            file = part["file"]
            if file is None:
                found.append(part)
            elif id := await self._take(file, box):
                found.append({**part, "file": id})
                added["files"] += 1
            else:
                gone.append(f"[{self.say('export.file', name=file.name)}]")
                added["missing"] += 1
        if gone:
            text = "\n\n".join([*(one["text"] for one in found if one["kind"] == "text"), "\n".join(gone)])
            found = [*(one for one in found if one["kind"] != "text"), _part("text", text)]
        return found

    async def _take(self, file: Along, box: zipfile.ZipFile | None) -> str | None:
        name, content = file.name, (file.text or "").encode()
        if box and file.entry:
            if file.entry.file_size > LARGEST:
                return None
            try:
                content = await asyncio.to_thread(_content, box, file.entry)
            except (zipfile.BadZipFile, EOFError, NotImplementedError, RuntimeError):
                return None
            if content.startswith((b"RIFF", b"GIF8", b"BM")) and (picture := await pictures.safe(content)):
                content, name = picture, f"{PurePosixPath(name).stem}{'.png' if picture[:1] == b'\x89' else '.jpg'}"
        if not content:
            return None

        async def all() -> AsyncIterator[bytes]:
            yield content

        try:
            return str((await self.files.add(name, all()))["id"])
        except CantRead:
            return None


def _content(box: zipfile.ZipFile, entry: zipfile.ZipInfo) -> bytes:
    with box.open(entry) as file:
        return file.read(LARGEST + 1)
