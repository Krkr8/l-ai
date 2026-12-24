"""Looks into the one folder that the person chose for the model. It only reads, and it never leaves the folder."""

import os
import re
import stat
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .words import plain

if TYPE_CHECKING:
    from .files import Files

MOST_LISTED = 200
MOST_LOOKED_AT = 20_000  # files in one search
MOST_FOUND = 12
PATIENCE = 8.0  # seconds for one search
SEARCHED = 2_000_000  # bytes. Larger files are found only by their name
PART = 12_000  # letters
HIDDEN = 0x2  # what Windows calls hidden
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000  # OneDrive and the like: reading such a file would fetch it first


class NotThere(Exception):
    """What the model hears when something can't be read."""


class Folder:
    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        if not self.path.is_dir():
            raise NotThere("The folder that the person chose isn't there now. They can choose another in the settings.")

    def _inside(self, name: str) -> Path:
        """The place with this name. A link that leads out of the folder is no way out of it."""
        name = name.strip().strip("\"'").replace("\\", "/") if os.sep == "/" else name.strip().strip("\"'")
        if name.startswith(f"{self.path.name}/") and not (self.path / name).exists():
            name = name[len(self.path.name) + 1 :]
        if "\0" in name:
            raise NotThere("There is no such file in the folder.")
        try:
            found = (self.path / (name or ".")).resolve()
        except (OSError, ValueError, RuntimeError) as error:
            raise NotThere("There is no such file in the folder.") from error
        if not found.is_relative_to(self.path):
            raise NotThere("That is outside of the folder that the person chose, so it can't be read.")
        parts = found.relative_to(self.path).parts
        if os.sep == "\\" and any(":" in one for one in parts):  # something hidden behind a file
            raise NotThere("There is no such file in the folder.")
        if any(one.startswith(".") for one in parts) or any(
            _is_hidden(place) for place in (found, *found.parents)[: len(parts)]
        ):
            raise NotThere("Hidden files aren't read.")
        return found

    def _name(self, path: Path) -> str:
        return path.relative_to(self.path).as_posix()

    def listed(self, name: str = "") -> str:
        folder = self._inside(name)
        if folder.is_file():
            raise NotThere("That is a file. Read it with read_file.")
        if not folder.is_dir():
            raise NotThere(f"There is no folder with this name.{self._alike(name)}")
        folders, files = [], []
        with os.scandir(folder) as entries:
            for one in entries:
                if one.name.startswith(".") or one.is_symlink():
                    continue
                try:
                    about = one.stat(follow_symlinks=False)
                except OSError:
                    continue
                if _marked(about):
                    continue
                if stat.S_ISDIR(about.st_mode):
                    folders.append(f"{one.name}/")
                elif stat.S_ISREG(about.st_mode):
                    changed = datetime.fromtimestamp(about.st_mtime).date()
                    files.append((about.st_mtime, f"{one.name} ({_size(about.st_size)}, changed {changed})"))
        lines = [*sorted(folders, key=str.casefold), *(line for _, line in sorted(files, reverse=True))]
        where = self._name(folder) if folder != self.path else self.path.name
        if not lines:
            return f"The folder {where} is empty."
        left = len(lines) - MOST_LISTED
        more = [f"… and {left} more. Use search_files to find one of them."] if left > 0 else []
        prefix = "" if folder == self.path else f"{self._name(folder)}/"
        shown = [prefix + line for line in lines[:MOST_LISTED]]
        return "\n".join([f"In {where}, folders first, then files, the newest first:", *shown, *more])

    def _walk(self) -> Iterator[tuple[Path, os.stat_result]]:
        seen = 0
        for place, folders, files in os.walk(self.path, followlinks=False):
            folders[:] = sorted(one for one in folders if not one.startswith(".") and one != "node_modules")
            if os.sep == "\\":
                folders[:] = [one for one in folders if not _is_hidden(Path(place) / one)]
            for name in sorted(files):
                if name.startswith("."):
                    continue
                path = Path(place) / name
                try:
                    about = path.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(about.st_mode) and not _marked(about):
                    seen += 1
                    if seen > MOST_LOOKED_AT:
                        return
                    yield path, about

    def search(self, words: str) -> str:
        from .files import as_text

        wanted = [one for one in plain(words).split() if one]
        if not wanted:
            raise NotThere("There are no words to look for.")
        until = time.monotonic() + PATIENCE
        found: list[tuple[int, float, str]] = []
        all_seen = True
        for path, about in self._walk():
            if time.monotonic() > until:
                all_seen = False
                break
            name = self._name(path)
            in_name = plain(name)
            missing = [one for one in wanted if one not in in_name]
            if not missing:
                found.append((0, -about.st_mtime, f"- {name}"))
                continue
            if about.st_size > SEARCHED or getattr(about, "st_file_attributes", 0) & CLOUD_ONLY:
                continue
            try:
                text = as_text(path.read_bytes())
            except OSError:
                continue
            if not text:
                continue
            said = plain(text)
            if all(one in said for one in missing):
                found.append((1, -about.st_mtime, f"- {name}: {_around(text, missing)}"))
        rest = "" if all_seen else "\nThe folder is large, so only a part of it was searched."
        if not found:
            return f"Nothing found.{rest}"
        found.sort()
        more = f"\n… and {len(found) - MOST_FOUND} more files." if len(found) > MOST_FOUND else ""
        return "\n".join(line for _, _, line in found[:MOST_FOUND]) + more + rest

    async def read(self, files: "Files", name: str, part: int = 1) -> str:
        from .files import CantRead

        path = self._inside(name)
        if path.is_dir():
            raise NotThere("That is a folder. Look into it with list_files.")
        if not path.is_file():
            raise NotThere(f"There is no file with this name.{self._alike(name)}")
        try:
            text = await files.text_of(path)
        except CantRead as problem:
            why = {
                "file_empty": "The file is empty.",
                "file_too_big": "The file is too large to read.",
                "picture": "This is a picture. The person can add it to the chat, and ask about it there.",
            }.get(problem.code, "This kind of file can't be read as text.")
            raise NotThere(why) from problem
        parts = _parts(text)
        if not 1 <= part <= len(parts):
            raise NotThere(f"The file has only {len(parts)} parts.")
        head = f"{self._name(path)}"
        if len(parts) > 1:
            head += f", part {part} of {len(parts)}"
        return f"{head}:\n\n{parts[part - 1]}"

    def _alike(self, name: str) -> str:
        """The files that the model may have meant: small models get a name nearly right."""
        last = plain(Path(name.replace("\\", "/")).stem)
        if len(last) < 3:
            return ""
        until = time.monotonic() + 1
        alike: list[str] = []
        for path, _ in self._walk():
            if time.monotonic() > until or len(alike) >= 5:
                break
            if last in plain(path.stem) or plain(path.stem) in last:
                alike.append(self._name(path))
        return f" There is: {', '.join(alike)}" if alike else ""


def _marked(about: os.stat_result) -> bool:
    """Hidden the way Windows does it. Elsewhere there is no such mark, only a dot in front of the name."""
    return bool(getattr(about, "st_file_attributes", 0) & HIDDEN)


def _is_hidden(path: Path) -> bool:
    try:
        return _marked(path.lstat())
    except OSError:
        return False


def _size(size: int) -> str:
    return f"{size} bytes" if size < 1000 else f"{size / 1000:.0f} KB" if size < 1e6 else f"{size / 1e6:.1f} MB"


def _around(text: str, words: list[str]) -> str:
    """The line in which most of the words stand."""
    best, most = "", 0
    for line in text.splitlines()[:20_000]:
        said = plain(line)
        count = sum(one in said for one in words)
        if count > most:
            best, most = line, count
            if most == len(words):
                break
    best = " ".join(best.split())
    if len(best) <= 220:
        return best
    at = max(0, min((plain(best).find(one) for one in words if one in plain(best)), default=0) - 80)
    return f"…{best[at : at + 220]}…"


def _parts(text: str) -> list[str]:
    """In pieces that a small model can take, cut at the end of a line where there is one."""
    parts = []
    while len(text) > PART * 5 // 4:
        cut = text.rfind("\n", PART // 2, PART)
        cut = cut if cut > 0 else PART
        parts.append(text[:cut])
        text = re.sub(r"^\n+", "", text[cut:])
    return [*parts, text]
