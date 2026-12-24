"""L-Ai's own way to the person's other devices, without an account anywhere.

The program `l-ai-link` runs beside the engine and finds the other devices by their keys, see `link/`. It only carries:
who may come in is decided here. A device is added with a code that works once and for a few minutes. It holds the key
of this computer, so nobody can put themselves in its place, and from then on both know each other's key.
"""

import asyncio
import base64
import contextlib
import hmac
import json
import logging
import os
import platform
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .children import dependent, environment
from .hub import Hub
from .store import Store

log = logging.getLogger(__name__)
MINUTES = 15  # that a code can be used. On an iPhone, L-Ai is first put on the Home Screen
TRIES = 5  # with a wrong code, before the right one is worth nothing either
PATIENCE = 12  # seconds
KNOWN = 1  # the first byte of a code, should there ever be another kind
JOIN = "/api/link/join"
RELAY = re.compile(r"https://[a-z0-9.-]+(:\d{1,5})?/?|http://(127\.0\.0\.1|localhost):\d{1,5}/?", re.IGNORECASE)


class CantLink(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Far:
    """Another computer: its key, where it was found when it made the code, and whether that is a relay of its own."""

    id: str
    relay: str
    own: bool


def write_code(far: Far, secret: bytes) -> str:
    whole = bytes([KNOWN, far.own]) + bytes.fromhex(far.id) + secret + far.relay.encode()
    return base64.urlsafe_b64encode(whole).decode().rstrip("=")


def read_code(text: str) -> tuple[Far, str] | None:
    """What stands in a code, or in the address that the phone gets, and its secret part. Nothing if it isn't one."""
    said = text.strip().rpartition("#")[2]
    if not re.fullmatch(r"[\w-]{60,500}", said, re.ASCII):
        return None
    try:
        whole = base64.urlsafe_b64decode(said + "=" * (-len(said) % 4))
        relay = whole[50:].decode("ascii")
    except ValueError:
        return None
    if len(whole) < 50 or whole[0] != KNOWN or (relay and not RELAY.fullmatch(relay)):
        return None
    return Far(whole[2:34].hex(), relay, bool(whole[1])), whole[34:50].hex()


def program() -> Path | None:
    name = "l-ai-link.exe" if sys.platform == "win32" else "l-ai-link"
    if chosen := os.environ.get("L_AI_LINK"):
        return Path(chosen) if Path(chosen).is_file() else None
    built = Path(__file__).parents[3] / "link" / "target"
    places = (Path(sys.base_prefix).parent / name, built / "release" / name, built / "debug" / name)
    return next((one for one in places if one.is_file()), None)


def own_name() -> str:
    return platform.node().partition(".")[0][:60] or "L-Ai"


class Devices:
    def __init__(self, store: Store, hub: Hub, folder: Path) -> None:
        self.store = store
        self.hub = hub
        self.folder = folder
        self.port = 0  # the engine's own
        self.secret = secrets.token_urlsafe(32)  # between the engine and the program, new every time
        self.far: Callable[[], Far | None] = lambda: None  # the computer that this one is a window to
        self.id = ""
        self._at = 0  # the port on which the program takes questions for the other computer
        self._found_at: str | None = None  # the relay at which this computer can be found now
        self._here: dict[str, bool] = {}  # the devices that are connected, and whether straight
        self._code: tuple[bytes, float] | None = None
        self._wrong = 0
        self._process: asyncio.subprocess.Process | None = None
        self._running: asyncio.Task[None] | None = None
        self._started_with: str | None = None
        self._changed = asyncio.Event()
        self._ended = False

    # --- what there is

    def all(self) -> list[dict[str, Any]]:
        return [
            {**dict(row), "here": row["id"] in self._here, "straight": self._here.get(row["id"], False)}
            for row in self.store.all("SELECT id, name, added_at, seen_at FROM devices ORDER BY added_at")
        ]

    @property
    def relay(self) -> str:
        """One of the person's own. Without it, the public ones of iroh's makers are used."""
        return str(self.store.setting("link_relay") or "")

    @property
    def awaiting(self) -> bool:
        return self._code is not None and self._code[1] > time.monotonic()

    def as_data(self) -> dict[str, Any]:
        return {
            "can": program() is not None, "all": self.all(), "awaiting": self.awaiting, "relay": self.relay,
            "name": own_name(),
        }  # fmt: skip

    def tell(self) -> None:
        self.hub.tell("devices", devices=self.as_data())

    def lets_in(self, secrets_said: list[str], devices: list[str], path: str) -> bool:
        """Whether a request comes from our own program, for a device that was added or wants to be."""
        if len(secrets_said) != 1 or len(devices) != 1 or self.far():
            return False
        if not hmac.compare_digest(secrets_said[0].encode(), self.secret.encode()):
            return False
        return self.knows(devices[0]) or (path == JOIN and self.awaiting)

    def knows(self, device: str) -> bool:
        return self.store.one("SELECT 1 FROM devices WHERE id = ?", device) is not None

    # --- adding and removing

    async def code(self) -> str:
        """A new one, and the one before is worth nothing any more."""
        self._code, self._wrong = (secrets.token_bytes(16), time.monotonic() + MINUTES * 60), 0
        try:
            await self.running()
            await self._until(lambda: self._found_at is not None)
        except TimeoutError as error:
            self._code = None
            self.settle()
            raise CantLink("no_relay") from error
        self.settle()
        asyncio.get_running_loop().call_later(MINUTES * 60 + 1, self._forget, self._code[0])
        self.tell()
        return write_code(Far(self.id, self._found_at or "", bool(self.relay)), self._code[0])

    def _forget(self, secret: bytes) -> None:
        if self._code and self._code[0] == secret and not self._ended:
            self.stop_waiting()

    def stop_waiting(self) -> None:
        self._code = None
        self.settle()
        self.tell()

    def join(self, device: str, code: str, name: str) -> None:
        if not self._code or not self.awaiting:
            raise CantLink("code_used")
        if not hmac.compare_digest(code.encode(), self._code[0].hex().encode()):
            self._wrong += 1
            if self._wrong >= TRIES:
                self.stop_waiting()
            raise CantLink("code_used")
        self.store.run(
            "INSERT INTO devices (id, name, added_at, seen_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET name = excluded.name, seen_at = excluded.seen_at",
            device, " ".join(name.split())[:60] or "?", time.time(), time.time(),
        )  # fmt: skip
        log.info("a device was added")
        self.stop_waiting()

    def remove(self, device: str) -> None:
        self.store.run("DELETE FROM devices WHERE id = ?", device)
        self._here.pop(device, None)
        self.settle()
        self.tell()

    def use_relay(self, relay: str) -> None:
        """The devices that are there already have to be added again: they look for this computer where it was."""
        relay = relay.strip()
        if relay and not RELAY.fullmatch(relay):
            raise CantLink("not_a_relay")
        self.store.set("link_relay", relay or None)
        self._code = None
        self.settle()
        self.tell()

    # --- the program

    @property
    def _wanted(self) -> bool:
        if self._ended or not self.port:
            return False
        return bool(self.awaiting or self.far() or self.store.one("SELECT 1 FROM devices LIMIT 1"))

    @property
    def _relay_to_use(self) -> str:
        far = self.far()
        return (far.relay if far.own else "") if far else self.relay

    def _door(self) -> dict[str, Any]:
        if self.far():
            return {"let_in": [], "awaiting": False}
        return {"let_in": [one["id"] for one in self.all()], "awaiting": self.awaiting}

    def settle(self) -> None:
        """Starts the program when somebody needs it, ends it when nobody does, and tells it who may come in."""
        if self._running and self._running.done():
            self._running = None
        if self._process and (not self._wanted or self._started_with != self._relay_to_use):
            self._stop()
        if self._wanted and not self._running:
            self._running = asyncio.create_task(self._run())
        elif self._process:
            self._say(self._door())

    def _say(self, what: dict[str, Any]) -> None:
        if self._process and self._process.stdin and not self._process.stdin.is_closing():
            self._process.stdin.write(json.dumps(what).encode() + b"\n")

    def _stop(self) -> None:
        process, self._process = self._process, None
        self._forget_process()
        if process and process.stdin:
            process.stdin.close()  # it ends by itself then, and tells the others

    def _forget_process(self) -> None:
        self.id, self._at, self._found_at = "", 0, None
        self._here.clear()

    async def _run(self) -> None:
        pause = 1.0
        while self._wanted:
            exe = program()
            if not exe:
                return
            began = time.monotonic()
            relay = self._relay_to_use
            process = await asyncio.create_subprocess_exec(
                str(exe), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=subprocess.DEVNULL, env=environment(), **dependent(),
            )  # fmt: skip
            self._process, self._started_with = process, relay
            self._say({
                "key": self._key(), "secret": self.secret, "engine": self.port, "relay": relay or None, **self._door(),
            })  # fmt: skip
            try:
                await self._follow(process)
            finally:
                by_itself = self._process is process
                if by_itself:
                    self._process = None
                    self._forget_process()
                if process.stdin:
                    process.stdin.close()
                try:
                    await asyncio.wait_for(process.wait(), 3)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):
                        process.kill()
            if by_itself and self._wanted:
                log.warning("the way to other devices ended by itself")
                pause = 1.0 if time.monotonic() - began > 60 else min(pause * 2, 60)
                await asyncio.sleep(pause)

    async def _follow(self, process: asyncio.subprocess.Process) -> None:
        assert process.stdout
        while line := await process.stdout.readline():
            if self._process is not process:
                continue
            with contextlib.suppress(ValueError, KeyError, TypeError):
                self._hear(json.loads(line))
            changed, self._changed = self._changed, asyncio.Event()
            changed.set()

    def _hear(self, said: dict[str, Any]) -> None:
        if "port" in said:
            self.id, self._at = str(said["id"]), int(said["port"])
        elif "relay" in said:
            self._found_at = said["relay"]
        elif "device" in said:
            device = str(said["device"])
            if said["here"]:
                self._here[device] = bool(said["straight"])
            else:
                self._here.pop(device, None)
            if self.knows(device):
                self.store.run("UPDATE devices SET seen_at = ? WHERE id = ?", time.time(), device)
                self.tell()

    async def _until(self, what: Callable[[], bool]) -> None:
        async with asyncio.timeout(PATIENCE):
            while not what():
                await self._changed.wait()

    async def running(self) -> None:
        """Until the program takes questions."""
        if not program():
            raise CantLink("no_link")
        self.settle()
        await self._until(lambda: bool(self._at))

    async def way(self, far: Far) -> tuple[str, dict[str, str]]:
        """Where a question for [far] goes, and what it needs to say for that."""
        await self.running()
        names = {"L-Ai-Link": self.secret, "L-Ai-To": far.id}
        return f"http://127.0.0.1:{self._at}", names | ({"L-Ai-Relay": far.relay} if far.relay else {})

    def _key(self) -> str:
        """This computer's own, made once. Only this user can read it, and it is in no backup."""
        path = self.folder / "device.key"
        with contextlib.suppress(FileNotFoundError):
            if re.fullmatch(r"[0-9a-f]{64}", found := path.read_text("ascii").strip()):
                return found
        made = secrets.token_hex(32)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            file.write(made)
        return made

    async def end(self) -> None:
        self._ended = True
        self._stop()
        if self._running:
            try:
                await asyncio.wait_for(self._running, 3)
            except TimeoutError:
                log.info("the way to other devices didn't end in time")
