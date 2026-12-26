"""Runs a model file on this computer with llama-server: starts it when it is needed and ends it when it isn't."""

import asyncio
import contextlib
import logging
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import zipfile
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable, Callable, Coroutine
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2

from . import catalog, computer, gguf
from .children import dependent, environment
from .computer import GB
from .downloads import Download, Downloads, Problem
from .hub import Hub
from .models import ModelProblem, Piece, Request
from .models.openai import OpenAI
from .settings import Settings

log = logging.getLogger(__name__)

PROGRAM = "llama-server.exe" if sys.platform == "win32" else "llama-server"
PATIENCE = 300  # seconds for a large model on a slow disk
CHANGE_OF_MIND = 0.7  # seconds in which someone who looks through the models chooses another one
Step = Callable[[str], Awaitable[None]]
ASKING: ContextVar[str | None] = ContextVar("asking", default=None)  # the message that work is done for


@dataclass(frozen=True)
class ModelFile:
    id: str
    name: str
    path: Path
    eyes: Path | None
    limit: int  # what it was made for
    tools: bool = False  # whether it knows how to ask for tools


def parts_of(path: Path) -> list[Path]:
    """The files of a model that came in several, of which [path] is the first."""
    if "-00001-of-" not in path.stem:
        return [path]
    before, _, after = path.name.partition("-00001-of-")
    return sorted(path.parent.glob(f"{before}-*-of-{after}"))


class LocalServer:
    """One model at a time. Asking for another one ends the first, once nobody uses it any more."""

    def __init__(self, hub: Hub, settings: Settings, downloads: Downloads, folder: Path) -> None:
        self.hub = hub
        self.settings = settings
        self.downloads = downloads
        self.programs = folder / "programs"
        self.log_path = folder / "logs" / "model.log"
        self.state = "off"  # off, starting, ready
        self.file: ModelFile | None = None
        self.limit = 0
        self.on_card = ""  # all, part or none of it lies on the graphics card
        self.process: asyncio.subprocess.Process | None = None
        self.port = 0
        self.key = ""
        self.users = 0
        self.paused = False
        self.answering: str | None = None  # the message it writes now, or nothing for other work such as a title
        self.moved: Callable[[], None] = lambda: None  # told when a file is gone, or back
        self._holders: list[str | None] = []  # the messages that keep the model until they are written
        self._turn = asyncio.Lock()
        self._change = asyncio.Condition()
        self._sleep: asyncio.TimerHandle | None = None
        self._background: set[asyncio.Task[None]] = set()
        self._ahead: asyncio.Task[None] | None = None  # starts a model before anyone asks it something
        self._ahead_of: ModelFile | None = None
        self._outdated = False  # it was started before the person chose something else for it
        self._full = 0  # with so much taken of the card, its eyes have to leave it. 0 when they aren't there

    def as_data(self) -> dict[str, Any]:
        return {
            "state": self.state, "model": self.file.id if self.file else None, "paused": self.paused,
            "on_card": self.on_card, "limit": self.limit,
            "answering": self.answering or next(iter(self._holders), None),
        }  # fmt: skip

    def _tell(self) -> None:
        self.hub.tell("local", local=self.as_data())

    # --- use

    @contextlib.asynccontextmanager
    async def using(self, file: ModelFile, step: Step | None = None) -> AsyncIterator[OpenAI]:
        """The model, running. It isn't ended while someone is in here, except by [pause]."""
        if self._ahead and self._ahead_of != file:
            self._ahead.cancel()
        async with self._change:
            if self.paused:
                raise ModelProblem("paused")
            await self._change.wait_for(lambda: self.file in (None, file) or not self.users or self.paused)
            if self.paused:
                raise ModelProblem("paused")
            running = self.file == file and self.process is not None and self.process.returncode is None
            if not running or (self._outdated and not self.users) or await self._crowded():
                await self._end_process()
                await self._start(file, step)
            self.users += 1
            self._stay_awake()
        try:
            yield OpenAI(
                f"http://127.0.0.1:{self.port}/v1", file.id, self.limit, self.key,
                quick={"chat_template_kwargs": {"enable_thinking": False}},
                careful={"temperature": 0.2},
            )  # fmt: skip
        except ModelProblem as problem:
            if self.paused:
                raise ModelProblem("paused") from problem
            if problem.kind in ("cut_off", "unreachable") and await self._has_ended():
                raise ModelProblem("model_ended", self._last_words()) from problem
            raise
        finally:
            self.users -= 1
            self.rest_later()
            self._later(self._wake_waiting())

    def soon(self, file: ModelFile) -> None:
        """Someone chose this model. It starts while they write, so that they wait less for the answer."""
        if self._ahead:
            self._ahead.cancel()
        self._ahead_of = file
        self._ahead = self._later(self._start_ahead(file))

    async def _start_ahead(self, file: ModelFile) -> None:
        await asyncio.sleep(CHANGE_OF_MIND)
        if (self._folder(await self.variant()) / PROGRAM).is_file():  # nothing is fetched before it is needed
            with contextlib.suppress(ModelProblem):  # it is told when someone asks
                async with self.using(file):
                    pass

    async def _crowded(self) -> bool:
        """Whether another program took so much of the card since the start that every word would become slow. Then the
        eyes go, and the words have room again."""
        return bool(self._full) and not self.users and await asyncio.to_thread(computer.card_taken) > self._full

    @contextlib.asynccontextmanager
    async def held(self) -> AsyncIterator[None]:
        """Inside [using], for a whole reply with all its tools. Two chats with different models would otherwise throw
        each other out of the memory after every step."""
        message = ASKING.get()
        self._holders.append(message)
        self._tell()
        try:
            yield
        finally:
            self._holders.remove(message)
            self._tell()

    @contextlib.asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        """One answer after the other. llama-server would do the same, but nobody could say who waits for whom."""
        async with self._turn:
            self.answering = ASKING.get()
            self._tell()
            try:
                yield
            finally:
                self.answering = None
                self._tell()

    async def _has_ended(self) -> bool:
        """The connection breaks a moment before the end of the program is known."""
        if self.process is None:
            return True
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self.process.wait(), 1)
        return self.process.returncode is not None

    async def _wake_waiting(self) -> None:
        async with self._change:
            self._change.notify_all()

    async def pause(self) -> None:
        """Frees the graphics card at once, also in the middle of a reply."""
        self.paused = True
        if process := self.process:
            if process.returncode is None:
                process.kill()
            await process.wait()
        # Whoever is using or starting it finds out by itself. This must not wait for them.
        self._later(self._clear())
        self._tell()

    async def _clear(self) -> None:
        async with self._change:
            if self.paused:
                await self._end_process()
            self._change.notify_all()
        self._tell()

    def _later(self, work: Coroutine[Any, Any, None]) -> asyncio.Task[None]:
        task = asyncio.get_running_loop().create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task

    def resume(self) -> None:
        self.paused = False
        self._tell()

    async def rest(self) -> None:
        """Ends the model when nobody uses it."""
        async with self._change:
            if not self.users:
                await self._end_process()
                self._tell()

    async def start_again(self) -> None:
        """What the person chose counts from the next answer on. The one that is being written goes on as it is."""
        self._outdated = True
        await self.rest()

    async def end(self) -> None:
        if self._sleep:
            self._sleep.cancel()
        if self._ahead:
            self._ahead.cancel()
        await self._end_process()

    def _stay_awake(self) -> None:
        if self._sleep:
            self._sleep.cancel()
            self._sleep = None

    def rest_later(self) -> None:
        """Ends the model some minutes from now, as the person chose."""
        self._stay_awake()
        minutes = self.settings["rest_after"]
        if minutes and not self.users:
            loop = asyncio.get_running_loop()
            self._sleep = loop.call_later(minutes * 60, lambda: self._later(self.rest()))

    # --- the program

    async def variant(self) -> str:
        chosen: str = self.settings["graphics"]
        if chosen != "auto":
            return chosen
        found = await asyncio.to_thread(computer.look)
        return "vulkan" if found.cards else "cpu"

    async def program(self, step: Step | None = None) -> Path:
        """Where llama-server is. Fetches it the first time."""
        variant = await self.variant()
        folder = self._folder(variant)
        if not (folder / PROGRAM).is_file():
            files = catalog.programs(variant)
            if not files:
                raise ModelProblem("no_program")
            if step:
                await step("fetching_program")
            self.downloads.add(
                Download("llama.cpp", "llama.cpp", files, self.programs, lambda done: self._unpack(done, folder))
            )
            self.downloads.resume("llama.cpp")
            try:
                await self.downloads.finished("llama.cpp")
            except Problem as problem:
                raise ModelProblem("no_program", problem.kind) from problem
        return folder / PROGRAM

    def _folder(self, variant: str) -> Path:
        return self.programs / f"llama-{catalog.BUILD}-{variant}"

    async def _unpack(self, download: Download, folder: Path) -> None:
        archives = [download.folder / file.name for file in download.files]
        await asyncio.to_thread(unpack, archives, folder)
        for old in self.programs.iterdir():
            # Other things live here too, such as what small programs run in.
            if old.is_dir() and old.name.startswith("llama-") and not old.name.startswith(f"llama-{catalog.BUILD}-"):
                await asyncio.to_thread(shutil.rmtree, old, True)

    async def _start(self, file: ModelFile, step: Step | None) -> None:
        self.moved()
        if not file.path.is_file():
            raise ModelProblem("no_file", str(file.path))
        program = await self.program(step)
        if step:
            await step("starting_model")
        self.state, self.file = "starting", file
        self._tell()
        try:
            for attempt in (1, 2):
                try:
                    await self._launch(program, file, self.settings["room"] if attempt == 1 else 0)
                    break
                except ModelProblem:
                    if attempt == 2 or self.paused:
                        raise
                    await self._end_process()
                    self.state, self.file = "starting", file
        except BaseException:
            await self._end_process()
            self._tell()
            raise
        self.state = "ready"
        self._tell()

    async def _launch(self, program: Path, file: ModelFile, chosen: int) -> None:
        """[chosen]: how much of a chat it shall hold, or 0 for as much as fits well."""
        self.port, self.key = _free_port(), secrets.token_urlsafe(24)
        here = await asyncio.to_thread(computer.look)
        taken = await asyncio.to_thread(computer.card_taken)
        card = here.best_card if here.best_card and here.best_card.memory else None
        spare, note = await asyncio.to_thread(_left_on, card, file, taken) if card else (0, 0)
        usual = 8192 if here.memory < 12 * GB else USUAL_ROOM
        if await self.variant() != "cpu":
            usual = max(usual, _fitting(file, spare, note))
        room = min(file.limit, chosen or usual)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        # With more pieces a picture takes twice as long, and small models see things in it that aren't there.
        eyes = ["--mmproj", str(file.eyes), "--image-max-tokens", "1024"] if file.eyes else []
        on_card = _for_the_card(file, taken, spare - max(0, room - USUAL_ROOM) * note) if card else []
        self._full = card.memory - FULL if card and file.eyes and "--no-mmproj-offload" not in on_card else 0
        parts = [
            str(program), "--model", str(file.path), *eyes,
            "--host", "127.0.0.1", "--port", str(self.port), "--ctx-size", str(room), "--parallel", "1",
            "--cache-ram", "1024", "--no-ui", "--offline", "--jinja",
            *on_card,
            "--verbosity", "4",  # says where the model was put; never what is written to it
        ]  # fmt: skip
        with self.log_path.open("wb") as out:
            self.process = await asyncio.create_subprocess_exec(
                *parts,
                stdin=subprocess.DEVNULL, stdout=out, stderr=out, cwd=program.parent,
                env={**_plain_environment(), "LLAMA_API_KEY": self.key},  # others on this computer can't use it
                **dependent(),
            )  # fmt: skip
        if sys.platform == "win32":
            from .windows import end_with_us

            end_with_us(self.process.pid)
        address = f"http://127.0.0.1:{self.port}"
        headers = {"Authorization": f"Bearer {self.key}"}
        deadline = time.monotonic() + PATIENCE
        async with httpx2.AsyncClient(base_url=address, headers=headers, trust_env=False, timeout=5) as http:
            while True:
                if self.paused:
                    raise ModelProblem("paused")
                if self.process.returncode is not None:
                    raise ModelProblem("model_ended", self._last_words())
                if time.monotonic() > deadline:
                    raise ModelProblem("silent")
                with contextlib.suppress(httpx2.HTTPError):
                    if (await http.get("/health")).status_code == 200:
                        break
                await asyncio.sleep(0.1)
            about = (await http.get("/props")).json()
        self.limit = int(about["default_generation_settings"]["n_ctx"])
        self.on_card = _on_card(self.log_path)

    async def _end_process(self) -> None:
        process, self.process = self.process, None
        if process and process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        if process:
            await process.wait()
        self.state, self.file, self.on_card, self.limit, self._outdated = "off", None, "", 0, False

    def _last_words(self) -> str:
        """The reason why it ended, as far as it said one."""
        try:
            lines = self.log_path.read_text("utf-8", "replace").splitlines()
        except OSError:
            return ""
        telling = [line for line in lines if re.search(r"error|failed|unable|not enough|unknown", line, re.I)]
        return " ".join((telling or lines)[-1:])[-300:]


class LocalModel:
    """A model file, as a chat sees it."""

    def __init__(self, server: LocalServer, file: ModelFile) -> None:
        self.server = server
        self.file = file
        self.name = file.id
        self.sees = file.eyes is not None
        self.tools = file.tools
        self.limit = server.limit if server.file == file and server.limit else min(file.limit, 8192)

    async def prepare(self, step: Step) -> None:
        async with self.server.using(self.file, step) as model:
            self.limit = model.limit

    @contextlib.asynccontextmanager
    async def held(self, step: Step) -> AsyncIterator[None]:
        async with self.server.using(self.file, step) as model, self.server.held():
            self.limit = model.limit
            yield

    async def answer(self, request: Request) -> AsyncGenerator[Piece]:
        async with (
            self.server.using(self.file) as model,
            self.server.turn(),
            contextlib.aclosing(model.answer(request)) as pieces,
        ):
            async for piece in pieces:
                yield piece


def unpack(archives: list[Path], folder: Path, program: str = PROGRAM) -> None:
    """Puts what is in the archives into [folder], without the folder they have inside."""
    unfinished = folder.with_name(folder.name + ".part")
    shutil.rmtree(unfinished, ignore_errors=True)
    unfinished.mkdir(parents=True)
    for archive in archives:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as file:
                file.extractall(unfinished)  # noqa: S202 - it keeps every name inside the folder
        else:
            with tarfile.open(archive) as file:
                file.extractall(unfinished, filter="data")
    inside = [one for one in unfinished.iterdir() if one.is_dir()]
    for one in inside:
        for part in one.iterdir():
            if not (unfinished / part.name).exists():
                part.rename(unfinished / part.name)
        shutil.rmtree(one, ignore_errors=True)
    if not (unfinished / program).is_file():
        raise Problem("damaged")
    shutil.rmtree(folder, ignore_errors=True)
    unfinished.rename(folder)
    for archive in archives:
        archive.unlink()


MB = 1024**2
USUAL_ROOM = 16_384  # tokens of a chat: about 50 pages
USUAL = 1024 * MB  # what the screen and other programs hold of a card, where nobody can say it
CHAT = 1344 * MB  # what a model needs on the card besides itself: notes about the chat, room to work, some to spare
SEEING = 384 * MB  # room to work on pictures
FULL = 640 * MB  # with less than this left, a card begins to swap, and every word becomes slow


def _left_on(card: computer.Card, file: ModelFile, taken: int) -> tuple[int, int]:
    """(bytes that stay free with a chat of usual length but without the eyes, bytes that each further token takes)"""
    model = sum(gguf.for_the_card(one) for one in parts_of(file.path))
    return card.memory - (taken or USUAL) - CHAT - model, gguf.note(file.path)


def _fitting(file: ModelFile, spare: int, note: int) -> int:
    """More room for a chat only where all of it fits on the card: anywhere else, reading a long chat takes minutes. It
    doesn't take the place of the eyes."""
    eyes = file.eyes.stat().st_size + SEEING if file.eyes else 0
    if spare >= eyes:
        spare -= eyes
    return max((size for size in (32_768, 65_536) if note and (size - USUAL_ROOM) * note <= spare), default=0)


def _for_the_card(file: ModelFile, taken: int, spare: int) -> list[str]:
    """How a card with memory of its own holds as much of the model as it can: every layer that stays outside makes the
    answers a lot slower, and a card that is too full makes them many times slower. llama.cpp decides how many layers
    fit when it starts. The numbers were measured with a card of 6 GB. [spare]: what is left without the eyes."""
    # What lies on the card isn't kept in the computer's memory as well.
    parts = ["--load-mode", "none", "--fit-target", str(max(640, taken // MB + 192))]
    if file.eyes and spare < file.eyes.stat().st_size + SEEING:
        parts.append("--no-mmproj-offload")  # pictures take longer then, but they are rarer than words
    if spare < 0:
        parts += ["--flash-attn", "on", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]  # half as large
    return parts


def _on_card(path: Path) -> str:
    found = re.findall(r"offloaded (\d+)/(\d+) layers", path.read_text("utf-8", "replace"))
    if not found:
        return ""  # it doesn't say
    if found[-1][0] == "0":
        return "none"
    return "all" if found[-1][0] == found[-1][1] else "part"


def _free_port() -> int:
    with socket.socket() as one:
        one.bind(("127.0.0.1", 0))
        port: int = one.getsockname()[1]
        return port


def _plain_environment() -> dict[str, str]:
    """Settings for llama.cpp that the person made for another program don't apply here."""
    return {name: value for name, value in environment().items() if not name.startswith(("LLAMA_", "GGML_"))}
