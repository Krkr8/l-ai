"""L-Ai on the person's other devices, through their own Tailscale network.

L-Ai itself keeps listening on this computer only. Tailscale Serve takes requests from the person's devices, says who
sends them, and passes them on. It is told an address with a secret in it, so another program on this computer can't
pretend to be Tailscale. Tailscale Funnel, which would be open to the whole internet, is never used.
"""

import asyncio
import contextlib
import email.errors
import email.header
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2

from .children import dependent, environment
from .hub import Hub
from .store import Store

log = logging.getLogger(__name__)
PORTS = (443, 8443, 10000, 9443)  # the first one that nobody else uses
ALLOW = re.compile(r"https://login\.tailscale\.com/[\w./?=&%-]+")
STATES = {"Running": "off", "NeedsLogin": "signed_out", "NeedsMachineAuth": "not_approved"}
MEANT = {"sign_in": "signed_out", "connect": "stopped", "on": "off"}  # what can be done in which state
SOON, LATER, PATIENCE = 4, 60, 600  # seconds


class CantDo(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


def program() -> Path | None:
    """Tailscale's own command, if it is installed."""
    if chosen := os.environ.get("L_AI_TAILSCALE"):  # for tests
        return Path(chosen) if Path(chosen).exists() else None
    if sys.platform == "win32":
        installed = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
        return installed if installed.exists() else None
    found = shutil.which("tailscale", path="/usr/bin:/usr/local/bin:/usr/sbin:/opt/tailscale:/snap/bin")
    return Path(found) if found else None


class Tailscale:
    """Asks Tailscale's own command."""

    async def _start(self, *args: str, together: bool = False) -> asyncio.subprocess.Process:
        exe = program()
        if not exe:
            raise CantDo("missing")
        try:
            return await asyncio.create_subprocess_exec(
                str(exe), *args,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT if together else subprocess.PIPE,
                env=environment(), **dependent(),
            )  # fmt: skip
        except OSError as error:
            raise CantDo("no_answer", str(error)) from error

    async def ask(self, *args: str) -> str:
        process = await self._start(*args)
        try:
            async with asyncio.timeout(15):
                out, problem = await process.communicate()
        except TimeoutError as error:
            raise CantDo("no_answer") from error
        finally:
            _end(process)
        if process.returncode:
            raise _problem(problem.decode(errors="replace") or out.decode(errors="replace"))
        return out.decode(errors="replace")

    async def json(self, *args: str) -> dict[str, Any]:
        found = json.loads(await self.ask(*args, "--json") or "{}")
        return found if isinstance(found, dict) else {}

    async def follow(self, args: list[str], visit: Callable[[str], None]) -> None:
        """Carries something out that may wait for a yes on a page of Tailscale. [visit] gets that page."""
        process = await self._start(*args, together=True)
        said, told = "", False
        try:
            async with asyncio.timeout(PATIENCE):
                assert process.stdout
                while line := (await process.stdout.readline()).decode(errors="replace"):
                    said = (said + line)[-3000:]
                    if not told and (page := ALLOW.search(said)) and said.endswith("\n"):
                        told = True
                        visit(page[0])
                await process.wait()
        except TimeoutError as error:
            raise CantDo("too_long") from error
        finally:
            _end(process)
        if process.returncode:
            raise _problem(said)


def _end(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            process.kill()


def _problem(said: str) -> CantDo:
    if re.search(r"access denied|permission denied|--operator", said, re.IGNORECASE):
        return CantDo("not_allowed")  # on Linux only root may, until it allows the person
    if re.search(r"failed to connect|doesn't appear to be running|is tailscaled running", said, re.IGNORECASE):
        return CantDo("no_answer")
    return CantDo("failed", " ".join(said.split())[-300:])


class Remote:
    def __init__(self, store: Store, hub: Hub, open_page: Callable[[str], object], tailscale: Tailscale | None = None):
        self.hub = hub
        self.store = store
        self.open_page = open_page
        self.tailscale = tailscale or Tailscale()
        self.port = 0  # the engine's own
        self.state = "unknown"
        self.name = self.owner = ""
        self.devices: list[str] = []
        self.awake: list[str] = []  # the whole names of those that can be reached now
        self.problem: CantDo | None = None
        self.page = ""  # of Tailscale, while it waits for a yes there
        self.busy = ""
        self._elsewhere: set[int] = set()  # ports of this computer's address that something else answers on
        self._out = 0  # the port that leads here now, as Tailscale says
        self._wake = asyncio.Event()
        self._soon = 0.0
        self._doing: asyncio.Task[None] | None = None
        self._told: dict[str, Any] = {}

    # --- what was chosen

    @property
    def wanted(self) -> bool:
        return bool(self.store.setting("remote", False))

    @property
    def secret(self) -> str:
        found = self.store.setting("remote_secret")
        if not found:
            found = secrets.token_urlsafe(24)
            self.store.set("remote_secret", found)
        return str(found)

    @property
    def _target(self) -> str:
        return f"http://127.0.0.1:{self.port}/from/{self.secret}"

    @property
    def host(self) -> str:
        """As browsers write it: the usual port is left out."""
        return self.name if self._out == 443 else f"{self.name}:{self._out}"

    def as_data(self) -> dict[str, Any]:
        return {
            "state": self.state, "busy": self.busy, "page": self.page, "name": self.name, "owner": self.owner,
            "devices": self.devices, "address": f"https://{self.host}" if self.state == "on" else "",
            "problem": self.problem and {"code": self.problem.code, "detail": self.problem.detail},
        }  # fmt: skip

    def _tell(self) -> None:
        now = self.as_data()
        if now != self._told:
            self._told = now
            self.hub.tell("remote", remote=now)

    # --- who gets in

    def door(self, host: str, path: str, logins: list[str]) -> str | None:
        """The path without the secret when this comes from a device of the person, through Tailscale. Else nothing.

        Tailscale names the person behind every request, and removes such a name when somebody sends it along."""
        if self.state != "on" or not self.owner or host.lower() != self.host or len(logins) != 1:
            return None
        before = f"/from/{self.secret}"
        if not hmac.compare_digest(path[: len(before)].encode(), before.encode()):
            return None
        rest = path[len(before) :]
        if rest[:1] not in ("", "/") or _login(logins[0]) != self.owner:
            return None
        return rest or "/"

    # --- how things stand

    async def look(self) -> None:
        """What Tailscale says now. Anything unclear counts as closed."""
        state, name, owner, out = "missing", "", "", 0
        devices: list[str] = []
        awake: list[str] = []
        elsewhere: set[int] = set()
        try:
            if program():
                state = "stopped"
                found = await self.tailscale.json("status")
                state = STATES.get(found.get("BackendState", ""), "stopped")
                if state == "off":
                    me = found["Self"]
                    name = me["DNSName"].rstrip(".").lower()
                    owner = found["User"][str(me["UserID"])]["LoginName"]
                    peers = (found.get("Peer") or {}).values()
                    mine = [one for one in peers if one["UserID"] == me["UserID"] and not one.get("Tags")]
                    devices = sorted(one["DNSName"].partition(".")[0] for one in mine)
                    awake = [one["DNSName"].rstrip(".").lower() for one in mine if one.get("Online")]
                    if me.get("Tags"):
                        state = "tagged"  # it belongs to nobody then, so nobody could be recognised
                    elif not name:
                        state = "no_names"
                    else:
                        out, elsewhere = self._served(await self.tailscale.json("serve", "status"), name)
                        if out and self.wanted:
                            state = "on"
        except CantDo as problem:
            log.info("tailscale: %s", problem.code)
            out = 0
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("tailscale said something else than expected: %r", error)
            out = 0
        self.state, self.name, self.owner, self.devices = state, name, owner, devices
        self.awake = awake
        self._out, self._elsewhere = out, elsewhere
        self._tell()

    def _served(self, config: dict[str, Any], name: str) -> tuple[int, set[int]]:
        """The port that leads here, and those that lead somewhere else."""
        out, elsewhere = 0, set()
        public = {place for place, on in (config.get("AllowFunnel") or {}).items() if on}
        for port in config.get("TCP") or {}:
            place = f"{name}:{port}"
            handlers = ((config.get("Web") or {}).get(place) or {}).get("Handlers") or {}
            target = (handlers.get("/") or {}).get("Proxy", "")
            if place not in public and target == self._target:
                out = out or int(port)
            elif place in public or set(handlers) != {"/"} or not self._is_here(target):
                elsewhere.add(int(port))
        return out, elsewhere

    def _is_here(self, target: str) -> bool:
        """Left over from before, for example from another port or an earlier secret. It leads nowhere without us."""
        return re.fullmatch(rf"http://(127\.0\.0\.1|localhost):({self.port}/?|\d+/from/[\w-]+)", target) is not None

    async def watch(self) -> None:
        """Looks from time to time, but only when somebody wants this."""
        while True:
            self._wake.clear()
            if self.wanted or time.monotonic() < self._soon:
                await self.look()
                if self.wanted and self.state == "off" and not self.busy:
                    with contextlib.suppress(CantDo):  # Tailscale forgot it, or L-Ai listens on another port today
                        await self._serve(lambda _: None)
                        await self.look()
            wait = SOON if time.monotonic() < self._soon or (self.wanted and self.state != "on") else LATER
            try:
                async with asyncio.timeout(wait if self.wanted or time.monotonic() < self._soon else None):
                    await self._wake.wait()
            except TimeoutError:
                pass

    def attend(self) -> None:
        """Somebody is looking at this in Settings right now."""
        self._soon = time.monotonic() + PATIENCE
        self._wake.set()

    # --- what the person can ask for

    async def do(self, what: str) -> None:
        self.attend()
        if what == "look":
            await self.look()
        elif what == "off":
            await self._off()
        elif what in MEANT and not self.busy:
            await self.look()
            if self.state == MEANT[what]:
                self.busy, self.problem, self.page = what, None, ""
                self._tell()
                self._doing = asyncio.create_task(self._carry_out(what))

    async def _carry_out(self, what: str) -> None:
        def visit(page: str) -> None:
            self.page = page
            self.open_page(page)
            self._tell()

        try:
            if what == "sign_in":
                await self.tailscale.follow(["login"], visit)
            elif what == "connect":
                await self.tailscale.follow(["up"], visit)
            else:
                await self._serve(visit)
                self.store.set("remote", True)
                await self.look()
                if self.state != "on":
                    raise CantDo("failed")
                self.page, self.busy = "", "certificate"
                self._tell()
                await self._first_visit()
        except CantDo as problem:
            self.problem = problem
            log.warning("tailscale, %s: %s %s", what, problem.code, problem.detail)
        finally:
            await self.look()
            self.busy = self.page = ""
            self._tell()

    async def _serve(self, visit: Callable[[str], None]) -> None:
        port = next((one for one in PORTS if one not in self._elsewhere), None)
        if not port:
            raise CantDo("no_port")
        await self.tailscale.follow(["serve", "--bg", "--yes", f"--https={port}", self._target], visit)

    async def _off(self) -> None:
        self.store.set("remote", False)
        if self._doing:
            self._doing.cancel()
            await asyncio.gather(self._doing, return_exceptions=True)
        out, self.problem = self._out, None
        if self.state == "on":
            self.state = "off"  # from this moment nobody else gets in
            self._tell()
        try:
            if out:
                await self.tailscale.ask("serve", "--yes", f"--https={out}", "--set-path=/", "off")
            self.store.set("remote_secret", None)
        except CantDo as problem:
            log.warning("tailscale, off: %s %s", problem.code, problem.detail)
        await self.look()

    async def _first_visit(self) -> None:
        """The first visit makes the certificate, which takes a while. So it is made now and not on the phone."""
        with contextlib.suppress(httpx2.HTTPError, OSError):
            async with httpx2.AsyncClient(timeout=90) as client:
                await client.get(f"https://{self.host}/icon.svg")

    async def end(self) -> None:
        if self._doing:
            self._doing.cancel()
            await asyncio.gather(self._doing, return_exceptions=True)


def _login(value: str) -> str:
    """Names with other letters than English ones arrive in the form of emails."""
    try:
        return str(email.header.make_header(email.header.decode_header(value)))
    except (ValueError, LookupError, email.errors.HeaderParseError):
        return ""
