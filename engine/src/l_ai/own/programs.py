"""Runs small Python programs that a model wrote. What does the work is in `box`; here it is fetched and started."""

import asyncio
import contextlib
import json
import shutil
import sys
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..catalog import File
from ..children import dependent
from ..downloads import Download, Downloads, Problem
from . import NotThere

ID = "python"
PYTHON = File(
    "python-3.14.11-wasi_sdk-24.zip",
    "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.14.11/python-3.14.11-wasi_sdk-24.zip",
    14_414_668,
    "b14b2a33a64ab8b48cc21ab0fcc87d6164de8b60edb174d75a031ccea5112a81",
)
SECONDS = 10  # for the program itself
PATIENCE = 90  # with getting it ready for the first time
LARGEST = 200_000_000  # bytes, unpacked


class Programs:
    def __init__(self, folder: Path, downloads: Downloads, python: File = PYTHON) -> None:
        self.folder = folder / "programs"
        self.home = self.folder / python.name.removesuffix(".zip")
        self.downloads = downloads
        self.python = python

    def ready(self) -> bool:
        return (self.home / "python.wasm").is_file()

    def fetch(self, then: Callable[[], None]) -> None:
        """After a click. [then] runs when it is there."""

        async def unpack(_: Download) -> None:
            await asyncio.to_thread(self._unpack)
            then()

        if known := self.downloads.all.get(ID):
            self.downloads.resume(known.id)
        else:
            self.downloads.add(Download(ID, "Python", (self.python,), self.folder, unpack))

    def _unpack(self) -> None:
        source, fresh = self.folder / self.python.name, self.folder / "unpacking"
        shutil.rmtree(fresh, ignore_errors=True)
        try:
            with zipfile.ZipFile(source) as box:
                entries = box.infolist()
                if sum(one.file_size for one in entries) > LARGEST or any(
                    ".." in Path(one.filename).parts for one in entries
                ):
                    raise Problem("damaged")
                box.extractall(fresh)
            shutil.rmtree(self.home, ignore_errors=True)
            fresh.replace(self.home)
        except zipfile.BadZipFile as error:
            raise Problem("damaged") from error
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
            source.unlink(missing_ok=True)

    async def run(self, program: str) -> str:
        if not self.ready():
            raise NotThere("The part that runs programs isn't there. The person can fetch it in the settings.")
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-m", "l_ai.own.box", str(self.home), str(SECONDS),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            **dependent(),
        )  # fmt: skip
        try:
            out, _ = await asyncio.wait_for(process.communicate(program.encode()), PATIENCE)
            found: dict[str, Any] = json.loads(out)
        except (TimeoutError, ValueError) as error:
            raise NotThere("The program couldn't be run.") from error
        finally:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
        text = str(found["text"]).strip()
        ended = {
            "too_long": f"It was stopped, because it ran for more than {SECONDS} seconds.",
            "too_much": "It was stopped, because it printed too much.",
            "ended": "It broke off, maybe because it needed too much memory.",
        }.get(str(found["why"]), "It ended with an error." if found["code"] else "")
        if not text and not ended:
            return "The program ran, but it printed nothing. Only what it prints with print() comes back."
        return "\n\n".join(one for one in (text, ended) if one)
