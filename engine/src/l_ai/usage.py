"""How much of this computer L-Ai uses itself right now: memory, memory of the graphics card, and the card's work.

It counts the app, its window, this engine and everything they started, such as the model. Other programs aren't
looked at. Nothing is kept."""

import asyncio
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import computer

PAUSE = 0.4  # seconds between two looks, when there is no earlier one to compare with
FRESH = 5.0  # seconds after which an earlier look says nothing about now
UNITS = {"": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}


@dataclass(frozen=True)
class Look:
    """What was seen at one moment."""

    at: float  # seconds
    memory: int = 0
    card_memory: int | None = None  # nothing, when it can't be told
    works: dict[str, float] = field(default_factory=dict)  # how long each part of a card worked for us, since ever
    clocks: dict[str, float] = field(default_factory=dict)  # the time by that part's own clock. Otherwise, seconds
    load: float | None = None  # percent, from a driver that says so by itself


class Usage:
    """Keeps the look before, because work can only be told between two of them."""

    def __init__(self, shell: bool) -> None:
        self.root = os.getppid() if shell else os.getpid()
        self._before: Look | None = None
        self._computer: computer.Computer | None = None
        self._one = asyncio.Lock()

    async def now(self) -> dict[str, Any]:
        async with self._one:  # the page and a phone can ask at once
            return await asyncio.to_thread(self._now)

    def _now(self) -> dict[str, Any]:
        found = self._computer = self._computer or computer.look()
        before = self._before
        if before is None or not 0.2 < time.monotonic() - before.at < FRESH:
            before = self._look()
            time.sleep(PAUSE)
        self._before = after = self._look()
        card = found.best_card
        own = bool(card and card.memory)
        return {
            "memory": {"used": min(after.memory, found.memory), "all": found.memory},
            "card": {
                "name": card.name,
                "used": min(after.card_memory, card.memory) if own and after.card_memory is not None else None,
                "all": card.memory,
                "load": load(before, after),
            } if card else None,
        }  # fmt: skip

    def _look(self) -> Look:
        if sys.platform == "win32":
            from . import windows_usage

            return windows_usage.look(self.root)
        return _look_on_linux(self.root)


def load(before: Look, after: Look) -> int | None:
    """In percent. A card has several parts that work side by side; as in the Task Manager, the busiest one counts."""
    if after.load is not None:
        return round(min(100.0, max(0.0, after.load)))
    if not after.works:
        return None
    most = 0.0
    for part, done in after.works.items():
        span = after.clocks.get(part, after.at) - before.clocks.get(part, before.at)
        if part in before.works and span > 0:
            most = max(most, (done - before.works[part]) / span)
    return round(min(100.0, 100 * most))


def family(root: int, parents: Iterable[tuple[int, int]]) -> set[int]:
    """[root] and all that it started, and those started. [parents] are pairs of a process and its parent."""
    children: dict[int, list[int]] = {}
    for one, parent in parents:
        children.setdefault(parent, []).append(one)
    found, waiting = {root}, [root]
    while waiting:
        for child in children.get(waiting.pop(), ()):
            if child not in found:
                found.add(child)
                waiting.append(child)
    return found


# --- Linux


def _look_on_linux(root: int, proc: Path = Path("/proc")) -> Look:
    ours = family(root, _parents(proc))
    works: dict[str, float] = {}
    clocks: dict[str, float] = {}
    card_memory, lent, seen = 0, 0, False
    clients: set[tuple[str, str]] = set()
    for process in ours:
        for about in _cards_of(proc / str(process) / "fdinfo"):
            client = about.get("drm-pdev", ""), about.get("drm-client-id", "")
            if client in clients:
                continue  # several processes can hold the same one
            clients.add(client)
            one = read_drm(about)
            if one.own is not None:
                card_memory, seen = card_memory + one.own, True
            lent += one.lent
            for part, seconds in one.works.items():
                works[part] = works.get(part, 0.0) + seconds
            clocks |= one.clocks
    # A model on a card without memory of its own lies in what the driver took, and no program is charged for it.
    memory = lent + sum(_memory_of(proc / str(process)) for process in ours)
    percent = None
    if (proc / "driver/nvidia/version").exists():  # it has a way of its own to tell
        if said := _nvidia():
            size, percent = read_pmon(said, ours)
            card_memory, seen = card_memory + size, True
    elif not clients:  # nothing of ours has a card open
        seen, percent = True, 0.0
    return Look(time.monotonic(), memory, card_memory if seen else None, works, clocks, percent)


def _parents(proc: Path) -> Iterable[tuple[int, int]]:
    for one in proc.iterdir():
        if one.name.isdigit():
            try:
                # The name stands in brackets and can have brackets and spaces itself.
                yield int(one.name), int((one / "stat").read_text("utf-8", "replace").rpartition(")")[2].split()[1])
            except (OSError, ValueError, IndexError):
                continue  # it ended just now


def _memory_of(process: Path) -> int:
    """What it takes, where memory shared by several counts for each with its part only."""
    try:
        said = (process / "smaps_rollup").read_text()
        return int(next(line for line in said.splitlines() if line.startswith("Pss:")).split()[1]) * 1024
    except (OSError, StopIteration, ValueError, IndexError):
        return 0


def _cards_of(folder: Path) -> Iterable[dict[str, str]]:
    """What the drivers of graphics cards say about the files a process has open."""
    try:
        files = list(folder.iterdir())
    except OSError:
        return
    for file in files:
        try:
            if not os.readlink(folder.parent / "fd" / file.name).startswith("/dev/dri/"):
                continue
            lines = file.read_text().splitlines()
        except OSError:
            continue
        yield {name: value.strip() for name, _, value in (line.partition(":") for line in lines)}


@dataclass(frozen=True)
class Drm:
    """What a driver says about one user of a card."""

    own: int | None  # bytes in the memory of the card. Nothing, when it has none
    lent: int  # bytes it took of the computer's memory
    works: dict[str, float]
    clocks: dict[str, float]


def read_drm(about: dict[str, str]) -> Drm:
    """The names are those of the Linux kernel."""
    sizes: dict[str, int] = {}
    for name, value in about.items():
        # Older drivers of AMD say "memory" for what is resident, and some say both.
        if found := re.fullmatch(r"drm-(?:resident|memory)-((?:vram|system|gtt|cpu)\d*)", name):
            number, _, unit = value.partition(" ")
            if number.isdigit():
                sizes[found[1]] = max(sizes.get(found[1], 0), int(number) * UNITS.get(unit, 1))
    times: dict[str, float] = {}
    clocks: dict[str, float] = {}
    for name, value in about.items():
        number = value.split()[0] if value else ""
        if not number.isdigit():
            continue
        if (found := re.fullmatch(r"drm-engine-(?!capacity-)(.+)", name)) and value.endswith(" ns"):
            times[found[1]] = int(number) / 1e9
        elif found := re.fullmatch(r"drm-cycles-(.+)", name):  # Intel's newer driver
            times[found[1]] = float(number)
        elif found := re.fullmatch(r"drm-total-cycles-(.+)", name):
            clocks[found[1]] = float(number)
    own = [size for name, size in sizes.items() if name.startswith("vram")]
    lent = sum(size for name, size in sizes.items() if not name.startswith("vram"))
    return Drm(sum(own) if own else None, lent, times, clocks)


def _nvidia() -> str:
    try:
        return subprocess.run(
            ["nvidia-smi", "pmon", "-c", "1", "-s", "um"],  # noqa: S607
            capture_output=True, text=True, timeout=5, check=True, env={**os.environ, "LC_ALL": "C"},
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return ""


def read_pmon(said: str, ours: set[int]) -> tuple[int, float | None]:
    """Bytes and percent for our processes, out of the table of nvidia-smi. Its columns differ between versions."""
    names: list[str] = []
    size, percent = 0, 0.0
    for line in said.splitlines():
        parts = line.lstrip("#").split()
        if line.startswith("#"):
            names = names or parts
            continue
        row = dict(zip(names, parts, strict=False))
        if row.get("pid", "").isdigit() and int(row["pid"]) in ours:
            size += int(row["fb"]) * 1024**2 if row.get("fb", "").isdigit() else 0
            percent += float(row["sm"]) if row.get("sm", "").isdigit() else 0
    return size, percent if names else None
