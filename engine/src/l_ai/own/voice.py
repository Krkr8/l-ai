"""Reading aloud: turns the words of a reply into sound, on this computer."""

import asyncio
import contextlib
import io
import json
import logging
import os
import platform
import re
import shutil
import sys
import unicodedata
import wave
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from ..catalog import File
from ..children import dependent, environment
from ..downloads import Download, Downloads
from ..hub import Hub
from .tongue import tongue
from .voicing import FILES, LIBRARY

log = logging.getLogger(__name__)

ID = "voice"
BUILD = "2.0.4"
_RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
_LINUX, _WINDOWS = (
    f"sherpa-onnx-v{BUILD}-linux-x64-shared-lib.tar.bz2", f"sherpa-onnx-v{BUILD}-win-x64-shared-MT-Release-lib.tar.bz2",
)  # fmt: skip
LINUX = File(
    _LINUX, f"{_RELEASE}v{BUILD}/{_LINUX}", 10_803_890,
    "aa6c181dc00285bb56ad0c9d7dcce77e536d44e265f96cb87da29cc8761ab242",
)  # fmt: skip
WINDOWS = File(
    _WINDOWS, f"{_RELEASE}v{BUILD}/{_WINDOWS}", 8_720_908,
    "895a0160132486804490370626028fc97eac9c2fa3fcf6284b838ebbe4d15050",
)  # fmt: skip
_VOICE = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2"
MODEL = File(  # small, quick without a card, and it speaks Arabic and German as well as English
    _VOICE, f"{_RELEASE}tts-models/{_VOICE}", 128_774_318,
    "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427",
)  # fmt: skip
LANGUAGES = (
    "en", "ar", "de", "bg", "cs", "da", "el", "es", "et", "fi", "fr", "hi", "hr", "hu", "id", "it", "ja", "ko", "lt",
    "lv", "nl", "pl", "pt", "ro", "ru", "sk", "sl", "sv", "tr", "uk", "vi",
)  # fmt: skip
LONGEST = 1000  # letters in one piece. The page sends a sentence or a few at a time
AROUND = 3000  # letters of the reply, to find out its language
PATIENCE = 120  # seconds for one piece
RESTS = 90.0  # seconds after the last piece until the memory is free again
LOUDEST = 30_000_000  # bytes that the page may send to the loudspeakers


class CantSpeak(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


async def _always() -> bool:
    return True


class Voice:
    def __init__(self, folder: Path, hub: Hub, downloads: Downloads) -> None:
        self.folder = folder / "voice"
        self.home = self.folder / f"sherpa-onnx-{BUILD}"
        self.library = self.home / LIBRARY
        self.model = self.folder / "supertonic-3" / FILES["vocoder"]
        self.hub = hub
        self.downloads = downloads
        self.files = (WINDOWS if sys.platform == "win32" else LINUX, MODEL)
        self.said = 0
        self._turn = asyncio.Lock()
        self._process: asyncio.subprocess.Process | None = None
        self._resting: asyncio.Task[None] | None = None

    def ready(self) -> bool:
        return self.library.is_file() and self.model.is_file()

    def as_data(self) -> dict[str, Any]:
        return {
            "can": platform.machine().lower() in ("x86_64", "amd64"),
            "ready": self.ready(),
            "size": sum(file.size for file in self.files),
        }

    def fetch(self) -> None:
        """After a click."""
        if ID in self.downloads.all:
            self.downloads.resume(ID)
        elif not self.ready():
            self.downloads.add(Download(ID, "Supertonic", self.files, self.folder, self._unpack))

    async def _unpack(self, _: Download) -> None:
        from ..local import unpack

        library, model = (self.folder / file.name for file in self.files)
        await asyncio.to_thread(unpack, [library], self.home, str(LIBRARY))
        await asyncio.to_thread(unpack, [model], self.model.parent, self.model.name)
        self.tell()

    async def remove(self) -> None:
        async with self._turn:
            await self._stop()
            await asyncio.to_thread(shutil.rmtree, self.folder, True)
        self.tell()

    def tell(self) -> None:
        self.hub.tell("voice", voice=self.as_data())

    async def sound(
        self,
        text: str,
        around: str,
        usual: str,
        voice: int,
        small: bool = False,
        wanted: Callable[[], Awaitable[bool]] = _always,
    ) -> bytes:
        """The text as sound, or nothing when there is nothing in it to say. Asks [wanted] when its turn comes, because
        who presses stop doesn't want the rest."""
        if not self.ready():
            raise CantSpeak("voice_missing")
        text = sayable(text)
        if not text:
            return b""
        language = tongue(text, around, usual)
        if language not in LANGUAGES:
            raise CantSpeak("voice_language")
        order = {"text": text, "language": language, "voice": voice, "small": small}
        async with self._turn:
            if not await wanted():
                return b""
            self._rest_later(None)
            try:
                return await asyncio.wait_for(self._say(json.dumps(order).encode() + b"\n"), PATIENCE)
            except (TimeoutError, OSError, asyncio.IncompleteReadError) as error:
                await self._stop()
                raise CantSpeak("voice_failed") from error
            except asyncio.CancelledError:
                await self._stop()  # otherwise the next one would hear the rest of this
                raise
            finally:
                self._rest_later(RESTS)

    async def _say(self, order: bytes) -> bytes:
        if not self._process or self._process.returncode is not None:
            stand_in = os.environ.get("L_AI_VOICE")  # for tests
            parts = [stand_in] if stand_in else [sys.executable, "-I", "-m", "l_ai.own.voicing"]
            self._process = await asyncio.create_subprocess_exec(
                *parts, str(self.home), str(self.model.parent),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                env=environment(), **dependent(),
            )  # fmt: skip
        process = self._process
        assert process.stdin and process.stdout
        process.stdin.write(order)
        await process.stdin.drain()
        length = int.from_bytes(await process.stdout.readexactly(4), "little")
        sound = await process.stdout.readexactly(length)
        self.said += 1
        return sound

    def _rest_later(self, seconds: float | None) -> None:
        if self._resting:
            self._resting.cancel()
        self._resting = asyncio.create_task(self._rest(seconds)) if seconds is not None else None

    async def _rest(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        async with self._turn:
            self._resting = None
            await self._stop()

    async def _stop(self) -> None:
        process, self._process = self._process, None
        if process:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()

    async def end(self) -> None:
        self._rest_later(None)
        await self._stop()


ADDRESS = re.compile(r"\b(?:https?://|www\.)(?:www\.)?([^\s/?#)\]]+)[^\s)\]]*")
ARROW = re.compile(r"\s*[→⇒➜➔➡↦⟶]\s*")
ALLOWED = frozenset("%°§&@+-=/×÷−<>|'\"`´^~€$£¥₹")  # besides letters, digits and punctuation


def sayable(text: str) -> str:
    """Without what a voice stumbles over: pictures, stars, and the tail of an address."""
    text = ADDRESS.sub(lambda found: found[1] + ("." if found[0].endswith(".") else ""), text)
    text = ARROW.sub(", ", text)
    kept = "".join(letter if _can_be_said(letter) else " " for letter in text)
    lines = [" ".join(line.split()) for line in kept.splitlines()]
    text = re.sub(r" ([.,!?;:،؛؟])", r"\1", "\n".join(line for line in lines if line))
    return text if any(map(str.isalnum, text)) else ""


def _can_be_said(letter: str) -> bool:
    kind = unicodedata.category(letter)
    if kind.startswith(("S", "C")):  # signs, and what can't be seen
        return letter in ALLOWED or letter in "\n\u200c\u200d"
    return letter not in "*#_•\u20e3\ufe0f"


class Speaker:
    """The loudspeakers of this computer, for the window on Linux: the web view there often has no way to them."""

    def __init__(self) -> None:
        self._process: asyncio.subprocess.Process | None = None

    def can(self) -> bool:
        return _player(44_100) is not None

    async def play(self, sound: bytes) -> None:
        """Until it is over, or until somebody stops it."""
        await self.stop()
        try:
            with wave.open(io.BytesIO(sound)) as file:
                if (file.getnchannels(), file.getsampwidth()) != (1, 2):
                    raise CantSpeak("not_understood")
                rate, samples = file.getframerate(), file.readframes(file.getnframes())
        except (wave.Error, EOFError) as error:
            raise CantSpeak("not_understood") from error
        parts = _player(rate)
        if not parts:
            raise CantSpeak("no_speaker")
        self._process = process = await asyncio.create_subprocess_exec(
            *parts, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, env=environment(), **dependent(),
        )  # fmt: skip
        try:
            await process.communicate(samples)
        finally:
            stopped = self._process is not process
            if not stopped:
                await self.stop()
        if process.returncode and not stopped:
            raise CantSpeak("no_speaker")

    async def stop(self) -> None:
        process, self._process = self._process, None
        if process:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()


def _player(rate: int) -> list[str] | None:
    """The first of the usual programs that is there. They get plain samples, nothing lands on the disk."""
    if sys.platform == "win32":
        return None
    if stand_in := os.environ.get("L_AI_SPEAKER"):  # tests never make a noise
        return [stand_in, str(rate)] if Path(stand_in).is_file() else None
    for parts in (
        ["pacat", "--playback", "--raw", "--format=s16le", f"--rate={rate}", "--channels=1", "--client-name=L-Ai"],
        ["pw-cat", "--playback", "--raw", "--format=s16", f"--rate={rate}", "--channels=1", "-"],
        ["aplay", "--quiet", "--file-type=raw", "--format=S16_LE", f"--rate={rate}", "--channels=1"],
    ):
        if found := shutil.which(parts[0]):
            return [found, *parts[1:]]
    return None
