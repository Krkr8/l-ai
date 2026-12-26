"""Files a person adds to a chat: kept by their content, and read once."""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import struct
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

from .chats import NotFound
from .children import dependent
from .office import OLD
from .store import Store, new_id
from .words import plain

log = logging.getLogger(__name__)

LARGEST = 100_000_000  # bytes
LARGEST_PICTURE = 12_000_000
LARGEST_TEXT = 20_000_000
PDF_SECONDS = OFFICE_SECONDS = 60
UNUSED = 7 * 24 * 60 * 60  # seconds that a file may lie around without being sent

# For searching. Migration 0012 has the same numbers
SLICE = 4000  # letters
OVER = 40  # that belong to two slices, so that no word is cut in two
INDEXED = 2_000_000  # letters of a file, which is a book of a thousand pages


class CantRead(Exception):
    """This file is of no use in a chat. The page has the words for [code]."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Files:
    def __init__(self, store: Store, folder: Path) -> None:
        self.store = store
        self.folder = folder / "files"
        self._held: set[str] = set()  # contents that Windows didn't delete, because somebody was reading them

    async def add(self, name: str, content: AsyncIterator[bytes]) -> dict[str, Any]:
        """Takes the file in, and finds out what is in it."""
        self.folder.mkdir(exist_ok=True)
        number, unfinished = tempfile.mkstemp(suffix=".part", dir=self.folder)
        path = Path(unfinished)
        try:
            size, hash = 0, hashlib.sha256()
            with os.fdopen(number, "wb") as file:
                async for part in content:
                    size += len(part)
                    if size > LARGEST:
                        raise CantRead("file_too_big")
                    hash.update(part)
                    file.write(part)
            if not size:
                raise CantRead("file_empty")
            kind, type, text, about = await self._look(path, size)
            brief = self._remember(path, name, type, size, hash.hexdigest(), text, {"kind": kind, **about})
            for _ in self.indexing(brief["id"]):
                await asyncio.sleep(0)  # a long book takes a moment, and replies go on meanwhile
            return brief
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(path)

    def _remember(
        self, path: Path, name: str, type: str, size: int, hash: str, text: str, about: dict[str, Any]
    ) -> dict[str, Any]:
        id = new_id()
        path.replace(self.folder / hash)
        self.store.run(
            "INSERT INTO files (id, name, type, size, hash, text, about, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            id, name, type, size, hash, text, json.dumps(about), time.time(),
        )  # fmt: skip
        return self.brief(id)

    def indexing(self, id: str) -> Iterator[None]:
        """Makes the words of a file findable, a part of it with each step."""
        row = self.row(id)
        if not row["text"]:
            return
        text = row["text"][:INDEXED]
        slices = [(-1, row["name"]), *((at, text[at : at + SLICE + OVER]) for at in range(0, len(text), SLICE))]
        for first in range(0, len(slices), 50):
            with self.store.together():
                for at, words in slices[first : first + 50]:
                    piece = self.store.run("INSERT INTO file_pieces (file, at) VALUES (?, ?)", id, at).lastrowid
                    self.store.run("INSERT INTO files_index (rowid, plain) VALUES (?, ?)", piece, plain(words))
            yield

    async def text_of(self, path: Path) -> str:
        """What a file says that lies somewhere else. Nothing of it is kept."""
        size = (await asyncio.to_thread(path.stat)).st_size
        if size > LARGEST:
            raise CantRead("file_too_big")
        if not size:
            raise CantRead("file_empty")
        self.folder.mkdir(exist_ok=True)
        kind, _, text, _ = await self._look(path, size, keep=False)
        if kind == "image" or not text.strip():
            raise CantRead("picture")
        return text

    async def _look(self, path: Path, size: int, keep: bool = True) -> tuple[str, str, str, dict[str, Any]]:
        with path.open("rb") as file:
            start = file.read(64 * 1024)
        if type := picture_type(start):
            if size > LARGEST_PICTURE:
                raise CantRead("file_too_big")
            width, height = picture_size(await asyncio.to_thread(path.read_bytes))
            return "image", type, "", {"width": width, "height": height}
        if b"%PDF-" in start[:1024]:
            text, about = await self._pdf(path, keep)
            return "pdf", "application/pdf", text, about
        if start.startswith((b"PK\x03\x04", OLD)):
            type, text = await self._office(path)
            return "text", type, text, {}
        if size > LARGEST_TEXT:
            raise CantRead("file_unknown" if b"\0" in start else "file_too_big")
        found = await asyncio.to_thread(lambda: as_text(path.read_bytes()))
        if found is None:
            raise CantRead("file_unknown")
        if not found.strip():
            raise CantRead("file_empty")
        return "text", "text/plain", found, {}

    async def _pdf(self, path: Path, keep: bool = True) -> tuple[str, dict[str, Any]]:
        with tempfile.TemporaryDirectory(prefix="l-ai-pdf-") as folder:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-I", "-m", "l_ai.pdf", str(path), folder,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                limit=32_000_000, **dependent(),
            )  # fmt: skip
            assert process.stdout
            pages: list[str] = []
            pictures: list[str] = []
            count, cut = 0, False
            try:
                async with asyncio.timeout(PDF_SECONDS):
                    while line := await process.stdout.readline():
                        said = json.loads(line)
                        if problem := said.get("problem"):
                            raise CantRead(f"pdf_{problem}")
                        if "pages" in said:
                            count = said["pages"]
                            continue
                        pages.append(said["text"])
                        if (picture := said.get("picture")) and keep:
                            pictures.append(self._keep((Path(folder) / picture).read_bytes()))
            except TimeoutError:
                cut = True
            except ValueError:  # a page without an end
                cut = True
            finally:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if not pages:
            raise CantRead("pdf_broken")
        numbered = [f"[Page {number}]\n{text.strip()}" for number, text in enumerate(pages, 1) if text.strip()]
        text = "\n\n".join(numbered) if len(pages) > 1 else pages[0].strip()
        about: dict[str, Any] = {"pages": count, "pictures": pictures}
        if cut or len(pages) < count:
            about["read"] = len(pages)
        if not text and not pictures:
            raise CantRead("file_empty")
        return text, about

    async def _office(self, path: Path) -> tuple[str, str]:
        """(type, text)"""
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-m", "l_ai.office", str(path),
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            **dependent(),
        )  # fmt: skip
        try:
            async with asyncio.timeout(OFFICE_SECONDS):
                out, _ = await process.communicate()
        except TimeoutError as error:
            raise CantRead("file_too_big") from error
        finally:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        if not out:  # it ended in the middle
            raise CantRead("office_broken")
        said = json.loads(out)
        if problem := said.get("problem"):
            kind = "file" if problem in ("unknown", "too_big", "empty") else "office"
            raise CantRead(f"{kind}_{problem}")
        return said["type"], said["text"]

    def _keep(self, content: bytes) -> str:
        hash = hashlib.sha256(content).hexdigest()
        path = self.folder / hash
        self._held.discard(hash)
        if path.exists():
            os.utime(path)  # it is needed again, so it isn't cleared away before it is written down where
        else:
            unfinished = path.with_suffix(".part")
            unfinished.write_bytes(content)
            unfinished.replace(path)
        return hash

    def keep_picture(self, name: str, content: bytes) -> dict[str, Any]:
        """One that L-Ai made itself."""
        self.folder.mkdir(exist_ok=True)
        hash, id = self._keep(content), new_id()
        width, height = picture_size(content)
        type = picture_type(content) or "image/png"
        ending = "jpg" if type == "image/jpeg" else "png"
        self.store.run(
            "INSERT INTO files (id, name, type, size, hash, text, about, created_at) VALUES (?, ?, ?, ?, ?, '', ?, ?)",
            id, f"{name}.{ending}", type, len(content), hash,
            json.dumps({"kind": "image", "width": width, "height": height}), time.time(),
        )  # fmt: skip
        return self.brief(id)

    # --- what is there

    def row(self, id: str) -> Any:
        row = self.store.one("SELECT * FROM files WHERE id = ?", id)
        if row is None:
            raise NotFound(id)
        return row

    def brief(self, id: str) -> dict[str, Any]:
        """What goes along with a message."""
        row = self.store.one("SELECT id, name, size, length(text) AS letters, about FROM files WHERE id = ?", id)
        if row is None:
            raise NotFound(id)
        about = json.loads(row["about"])
        scans = len(about.pop("pictures", []))
        more = {"scans": scans} if scans else {}
        return {"id": row["id"], "name": row["name"], "size": row["size"], "letters": row["letters"], **about, **more}

    def content(self, id: str) -> tuple[Path, str, str]:
        """(path, type, name)"""
        row = self.row(id)
        return self.folder / row["hash"], row["type"], row["name"]

    def pictures(self, id: str) -> list[tuple[str, Path]]:
        """(type, path) of what a model has to look at."""
        row = self.row(id)
        if row["type"].startswith("image/"):
            return [(row["type"], self.folder / row["hash"])]
        return [("image/png", self.folder / hash) for hash in json.loads(row["about"]).get("pictures", [])]

    def clear_unused(self) -> None:
        """Files that were never sent, and what a crash left behind."""
        old = time.time() - UNUSED
        self.forget([row["id"] for row in self.store.all("SELECT id FROM files WHERE created_at < ?", old)])
        if not self.folder.is_dir():
            return
        needed = self._needed()
        self._delete(self._held - needed)
        for path in self.folder.iterdir():
            with contextlib.suppress(OSError):
                if path.name not in needed and path.stat().st_mtime < old:  # a newer one may just be coming in
                    path.unlink()

    def forget(self, ids: list[str]) -> None:
        """Those of these files that no message speaks of any more, and no project has."""
        gone = self.store.all(
            f"DELETE FROM files WHERE id IN (SELECT value FROM json_each(?)) AND {UNKNOWN} RETURNING hash, about",
            json.dumps(ids),
        )
        if gone:
            self._delete(set().union(*map(_contents, gone)) - self._needed())

    def _delete(self, names: set[str]) -> None:
        self._held -= names
        for name in names:
            try:
                (self.folder / name).unlink(missing_ok=True)
            except OSError:
                self._held.add(name)  # it is tried again when L-Ai tidies up next

    def let_go(self, id: str) -> None:
        """It isn't used from now on, but can be taken back for as long as one that was never sent."""
        self.store.run("UPDATE files SET created_at = ? WHERE id = ?", time.time(), id)

    def _needed(self) -> set[str]:
        """The names of all contents that belong to a file."""
        return set().union(*map(_contents, self.store.all("SELECT hash, about FROM files")))


# No message in any chat has it, sent or still waiting, no project has it, and no answer has it as a picture that was
# looked at
UNKNOWN = """id NOT IN (SELECT json_extract(data, '$.id') FROM parts WHERE kind = 'file')
AND id NOT IN (SELECT file FROM project_files)
AND id NOT IN (SELECT one.value FROM ahead, json_each(ahead.files) AS one)
AND id NOT IN (SELECT json_extract(one.value, '$.id') FROM parts, json_each(data, '$.pictures') AS one
  WHERE kind = 'action' AND data LIKE '%"pictures"%')"""


def _contents(row: Any) -> set[str]:
    """The same content is kept once, whoever has it."""
    return {row["hash"], *json.loads(row["about"]).get("pictures", [])}


def picture_type(start: bytes) -> str | None:
    if start.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if start.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return None  # the page turns every other kind into one of these


def picture_size(data: bytes) -> tuple[int, int]:
    try:
        if data.startswith(b"\x89PNG"):
            width, height = struct.unpack(">II", data[16:24])
            return width, height
        at = 2
        while at + 9 < len(data):
            if data[at] != 0xFF:
                at += 1
                continue
            kind = data[at + 1]
            if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[at + 5 : at + 9])
                return width, height
            alone = kind == 0xFF or kind == 0x01 or 0xD0 <= kind <= 0xD8
            at += (1 if kind == 0xFF else 2) if alone else 2 + struct.unpack(">H", data[at + 2 : at + 4])[0]
    except struct.error:
        pass
    raise CantRead("picture_broken")


def as_text(data: bytes) -> str | None:
    """None when this isn't text."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    elif b"\0" in data:
        return None
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = _old_text(data)
    strange = sum(text.count(chr(code)) for code in range(32) if code not in (9, 10, 12, 13, 27))
    if strange > len(text) / 100:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _old_text(data: bytes) -> str:
    """From before Unicode. With many letters above 127 in a row it is Arabic, otherwise western."""
    high = sum(1 for byte in data[:20_000] if byte >= 0xC0)
    letters = sum(1 for byte in data[:20_000] if chr(byte).isalpha())
    return data.decode("cp1256" if high > letters / 2 else "cp1252", "replace")
