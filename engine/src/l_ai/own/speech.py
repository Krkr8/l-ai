"""Speaking in the place of typing: whisper.cpp turns a recording into words, on this computer."""

import array
import asyncio
import contextlib
import io
import logging
import math
import os
import platform
import re
import shutil
import sys
import time
import wave
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ..catalog import File
from ..children import dependent, environment
from ..downloads import Download, Downloads
from ..hub import Hub

log = logging.getLogger(__name__)

ID = "speech"
BUILD = "b5907"
_RELEASE = f"https://github.com/ggml-org/whisper.cpp/releases/download/{BUILD}/"
WINDOWS = File(
    "whisper-bin-x64.zip", _RELEASE + "whisper-bin-x64.zip", 9_168_428,
    "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
)  # fmt: skip
LINUX = File(
    "whisper-bin-ubuntu-x64.tar.gz", _RELEASE + "whisper-bin-ubuntu-x64.tar.gz", 10_413_708,
    "a6199027fe5b4239c84171d2bca4c0ff44ec86a515494d5a39b237b212d429bd",
)  # fmt: skip
MODEL = File(  # half as large as the full one and twice as fast, and it hears as well
    "ggml-small-q8_0.bin", "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-small-q8_0.bin", 264_464_607,
    "49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f",
)  # fmt: skip
PROGRAM = "whisper-cli.exe" if sys.platform == "win32" else "whisper-cli"
RATE = 16_000  # what the model was made for
LONGEST = 300  # seconds in one recording
LARGEST = LONGEST * RATE * 2 + 100_000  # bytes
PATIENCE = 600  # seconds
PACKED = b"L-AiADP1"  # a recording that `packed` in the page made small for a slow way
FORGOTTEN = 20  # seconds without a page that asks how loud it is
NOTHING = 0.0005  # of the loudest that a recording can hold: less than any voice
QUIET = 0.01  # below this it may be a quiet voice or only the room
RISES = 4  # how much louder than its pauses a voice gets. The hum of a room stays the same
# What it writes for sounds that aren't words, and what it makes up for silence.
SOUNDS = re.compile(r"[\[(*♪][^\])*♪]{0,60}[\])*♪]")


class CantHear(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Speech:
    def __init__(self, folder: Path, hub: Hub, downloads: Downloads) -> None:
        self.folder = folder / "speech"
        self.home = self.folder / f"whisper-{BUILD}"
        self.hub = hub
        self.downloads = downloads
        self.files = (WINDOWS if sys.platform == "win32" else LINUX, MODEL)
        self._turn = asyncio.Lock()

    def ready(self) -> bool:
        return (self.home / PROGRAM).is_file() and (self.folder / MODEL.name).is_file()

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
            self.downloads.add(Download(ID, "Whisper", self.files, self.folder, self._unpack))

    async def _unpack(self, _: Download) -> None:
        from ..local import unpack

        await asyncio.to_thread(unpack, [self.folder / self.files[0].name], self.home, PROGRAM)
        self.tell()

    async def remove(self) -> None:
        async with self._turn:
            await asyncio.to_thread(shutil.rmtree, self.folder, True)
        self.tell()

    def tell(self) -> None:
        self.hub.tell("speech", speech=self.as_data())

    async def words(self, recording: bytes, language: str = "auto") -> str:
        """What was said, in the language it was said in. To find out which one that is takes as long again."""
        if not self.ready():
            raise CantHear("speech_missing")
        if recording.startswith(PACKED):
            recording = await asyncio.to_thread(unpacked, recording)
        await asyncio.to_thread(check, recording)
        seconds = len(recording) / 2 / RATE
        threads = min(4, max(2, (os.cpu_count() or 4) // 2))  # with more, a laptop only gets slower
        # Seen from where it runs: on Windows it can't open a path with letters that the system isn't set up for, and
        # the name of the person's account can have some.
        model = os.path.join("..", MODEL.name)
        parts = [
            str(self.home / PROGRAM), "--model", model, "--file", "-", "--language", language,
            "--output-txt", "--no-timestamps", "--no-prints", "--suppress-nst", "--threads", str(threads),
            "--beam-size", "1", "--best-of", "1",
        ]  # fmt: skip
        if seconds < 26:  # it would listen to half a minute, whatever there is
            parts += ["--audio-ctx", str(max(512, (int(seconds * 50) + 192) // 64 * 64))]
        async with self._turn:
            process = await asyncio.create_subprocess_exec(
                *parts, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, cwd=self.home, env=environment(), **dependent(),
            )  # fmt: skip
            try:
                out, _ = await asyncio.wait_for(process.communicate(recording), PATIENCE)
            except TimeoutError as error:
                raise CantHear("speech_failed") from error
            finally:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        if process.returncode:
            log.info("whisper ended with %s", process.returncode)
            raise CantHear("speech_failed")
        if text := tidy(out.decode("utf-8", "replace")):
            return text
        raise CantHear("speech_silent")


def tidy(text: str) -> str:
    return " ".join(SOUNDS.sub(" ", text).split())


def check(recording: bytes) -> None:
    """Only what the program understands, and only when somebody can be heard in it: it makes words up for silence."""
    try:
        with wave.open(io.BytesIO(recording)) as file:
            if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (RATE, 1, 2):
                raise CantHear("not_understood")
            frames = file.readframes(LONGEST * RATE + RATE)
    except (wave.Error, EOFError) as error:
        raise CantHear("not_understood") from error
    samples = memoryview(frames[: len(frames) // 2 * 2]).cast("h")
    step = RATE // 10
    levels = sorted(loud(samples[at : at + step]) for at in range(0, len(samples) - step // 2, step)) or [0.0]
    loudest, pauses = levels[-1], levels[len(levels) // 10]
    if loudest < NOTHING or (loudest < QUIET and loudest < pauses * RISES):
        raise CantHear("speech_silent")


def loud(samples: Sequence[int]) -> float:
    """Between 0 and 1."""
    some = samples[::4]
    return math.sqrt(sum(one * one for one in some) / max(len(some), 1)) / 32768


def _steps() -> list[int]:
    steps = [7]
    while len(steps) < 89:
        steps.append(min(32767, steps[-1] * 11 // 10 + 1))
    return steps


def unpacked(recording: bytes) -> bytes:
    """Each half byte says how far the next sample is away, in steps that grow and shrink with the sound (ADPCM)."""
    steps, turns = _steps(), (-1, -1, -1, -1, 2, 4, 6, 8)
    samples = array.array("h")
    last = at = 0
    for two in recording[len(PACKED) : len(PACKED) + LONGEST * RATE // 2]:
        for four in (two & 15, two >> 4):
            moved = (2 * (four & 7) + 1) * steps[at] // 8
            last = max(-32768, last - moved) if four & 8 else min(32767, last + moved)
            at = min(88, max(0, at + turns[four & 7]))
            samples.append(last)
    return as_wave(samples.tobytes())


def as_wave(samples: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(samples[: len(samples) // 2 * 2])
    return out.getvalue()


class Microphone:
    """The microphone of this computer, for the window on Linux: the web view there has none."""

    def __init__(self) -> None:
        self._process: asyncio.subprocess.Process | None = None
        self._reading: asyncio.Task[None] | None = None
        self._found = bytearray()
        self._asked = 0.0

    def can(self) -> bool:
        return _recorder() is not None

    async def start(self) -> None:
        await self.stop()
        parts = _recorder()
        if not parts:
            raise CantHear("no_microphone")
        self._process = await asyncio.create_subprocess_exec(
            *parts, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env=environment(), **dependent(),
        )  # fmt: skip
        self._found, self._asked = bytearray(), time.monotonic()
        self._reading = asyncio.create_task(self._read(self._process, self._found))
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(asyncio.shield(self._process.wait()), 0.3)
            await self.stop()  # it ended at once: there is no microphone, or no sound at all
            raise CantHear("no_microphone")

    def level(self) -> float:
        """How loud it is right now. The page asks for it all the time, which also says that it is still there."""
        self._asked = time.monotonic()
        last = bytes(self._found[-(RATE // 10) * 2 :])
        return loud(memoryview(last[: len(last) // 2 * 2]).cast("h"))

    async def _read(self, process: asyncio.subprocess.Process, found: bytearray) -> None:
        """It ends by itself after the longest time, and when the page is gone: no microphone stays open unseen."""
        assert process.stdout
        began = time.monotonic()
        while time.monotonic() - began < LONGEST and time.monotonic() - self._asked < FORGOTTEN:
            with contextlib.suppress(TimeoutError):
                if not (part := await asyncio.wait_for(process.stdout.read(65536), 1)):
                    break
                found += part
        with contextlib.suppress(ProcessLookupError):
            process.kill()

    async def stop(self) -> bytes:
        """What was recorded, as a file."""
        process, self._process = self._process, None
        reading, self._reading = self._reading, None
        if not process or not reading:
            return as_wave(b"")
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(reading, 3)
        found, self._found = bytes(self._found), bytearray()
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        return as_wave(found)


def _recorder() -> list[str] | None:
    """The first of the usual programs that is there. They write plain samples, nothing lands on the disk."""
    if sys.platform == "win32":
        return None
    if stand_in := os.environ.get("L_AI_MICROPHONE"):  # tests never listen to whoever runs them
        return [stand_in] if Path(stand_in).is_file() else None
    rate = str(RATE)
    for parts in (
        ["parecord", "--raw", "--format=s16le", f"--rate={rate}", "--channels=1", "--client-name=L-Ai",
         "--latency-msec=50"],
        ["pw-record", "--raw", "--format=s16", f"--rate={rate}", "--channels=1", "-"],
        ["arecord", "--quiet", "--file-type=raw", "--format=S16_LE", f"--rate={rate}", "--channels=1"],
    ):  # fmt: skip
        if found := shutil.which(parts[0]):
            return [found, *parts[1:]]
    return None
