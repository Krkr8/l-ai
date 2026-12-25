"""What this computer has: memory, graphics cards and room on the disk."""

import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

GB = 1024**3


@dataclass(frozen=True)
class Card:
    name: str
    memory: int  # bytes of its own. 0 when it shares the computer's memory
    maker: str  # nvidia, amd, intel or other


@dataclass(frozen=True)
class Computer:
    memory: int
    memory_free: int
    cards: tuple[Card, ...]

    @property
    def best_card(self) -> Card | None:
        return max(self.cards, key=lambda card: card.memory, default=None)

    def as_data(self, folder: Path) -> dict[str, Any]:
        return {
            "memory": self.memory,
            "cards": [asdict(card) for card in self.cards],
            "disk_free": free_space(folder),
        }


def look() -> Computer:
    """Takes a moment, because it asks the graphics driver. Call it in a thread."""
    if sys.platform == "win32":
        from . import windows

        total, free = windows.memory()
        cards = [Card(name, _own(size), _maker(name)) for name, size in windows.cards() if _real(name)]
    else:
        total, free = _linux_memory()
        cards = _linux_cards()
    return Computer(total, free, tuple(cards))


def card_taken() -> int:
    """Bytes that all programs together hold of a card's own memory, where L-Ai has to look itself: on Windows,
    llama.cpp is told that almost everything is free, even when a game holds half of it."""
    if sys.platform == "win32":
        from . import windows_usage

        return windows_usage.taken()
    return 0


def system() -> str:
    if sys.platform == "win32":
        return f"Windows {platform.release()}"
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        return "Linux"


def processor() -> str:
    """Its name, and how many threads it runs at once."""
    name = ""
    try:
        if sys.platform == "win32":
            from . import windows

            name = windows.processor()
        else:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as file:
                name = next((line.partition(":")[2] for line in file if line.startswith("model name")), "")
    except OSError:
        pass
    name = " ".join(re.sub(r"\((?:R|TM)\)|\bCPU\b|@.*", " ", name).split()) or platform.machine()
    return f"{name}, {os.cpu_count() or 1} threads"


def free_space(folder: Path) -> int:
    """Where [folder] is, or will be."""
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    return shutil.disk_usage(folder).free


def _own(size: int) -> int:
    """Graphics built into the processor report a small part of the computer's memory as theirs."""
    return size if size >= 2 * GB else 0


def _real(name: str) -> bool:
    return not any(word in name.lower() for word in ("basic", "remote", "virtual", "hyper-v", "parsec", "meta"))


def _maker(name: str) -> str:
    name = name.lower()
    for maker, words in {
        "nvidia": ("nvidia", "geforce", "quadro", "rtx"),
        "amd": ("amd", "radeon"),
        "intel": ("intel",),
    }.items():
        if any(word in name for word in words):
            return maker
    return "other"


def _linux_memory() -> tuple[int, int]:
    found = {}
    with open("/proc/meminfo", encoding="ascii") as file:
        for line in file:
            name, _, value = line.partition(":")
            found[name] = int(value.split()[0]) * 1024
    return found["MemTotal"], found.get("MemAvailable", found["MemFree"])


def _linux_cards() -> list[Card]:
    cards = []
    for folder in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        if "-" in folder.name:
            continue  # an outlet of a card
        try:
            vendor = (folder / "device/vendor").read_text().strip()
        except OSError:
            continue
        if vendor == "0x10de":
            cards.append(_nvidia())
        elif vendor == "0x1002":
            try:
                size = int((folder / "device/mem_info_vram_total").read_text())
            except (OSError, ValueError):
                size = 0
            cards.append(Card(_named(folder) or "AMD Radeon", _own(size), "amd"))
        elif vendor == "0x8086":
            cards.append(Card(_named(folder) or "Intel", 0, "intel"))
    return cards


PCI_NAMES = ("/usr/share/hwdata/pci.ids", "/usr/share/misc/pci.ids")


def _named(folder: Path) -> str:
    """What the list of all devices calls a card, such as "Radeon RX 7600". Most systems have that list."""
    try:
        vendor, device = ((folder / "device" / one).read_text().strip()[2:] for one in ("vendor", "device"))
        where = next(one for one in PCI_NAMES if Path(one).is_file())
        with open(where, encoding="utf-8", errors="replace") as file:
            inside = False
            for line in file:
                if line[:1] not in ("\t", "#", "\n"):
                    if inside:
                        break
                    inside = line.startswith(vendor)
                elif inside and line.startswith(f"\t{device}"):
                    name = line[5:].strip()
                    # "Navi 33 [Radeon RX 7600/7600 XT]": what is written on the box stands in the brackets.
                    name = name[name.rfind("[") + 1 : -1] if name.endswith("]") else name
                    return name if vendor == "1002" or "intel" in name.lower() else f"Intel {name}"
    except (OSError, StopIteration, ValueError):
        pass
    return ""


def _nvidia() -> Card:
    """Without its own driver, the card can't be used well, and it is counted without memory."""
    try:
        said = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],  # noqa: S607
            capture_output=True, text=True, timeout=10, check=True, env={**os.environ, "LC_ALL": "C"},
        )  # fmt: skip
        name, size = said.stdout.strip().splitlines()[0].rsplit(",", 1)
        return Card(name.strip(), int(size) * 1024**2, "nvidia")
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return Card("NVIDIA", 0, "nvidia")
