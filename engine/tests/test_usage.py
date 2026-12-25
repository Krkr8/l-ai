"""What L-Ai uses of the computer: only its own programs are counted, and what a driver doesn't tell stays unknown."""

import asyncio
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from l_ai import computer, usage
from l_ai.usage import Drm, Look, family, load, read_drm, read_pmon

GB = 1024**3
Live = Callable[[Check], None]


def test_only_our_own_programs_count() -> None:
    # 10 started 11 and 12, and 12 started 13. The others belong to somebody else.
    assert family(10, [(11, 10), (13, 12), (12, 10), (20, 1), (21, 20), (10, 1)]) == {10, 11, 12, 13}
    assert family(10, [(10, 11), (11, 10)]) == {10, 11}, "a circle ends"


@pytest.mark.parametrize(
    ("before", "after", "percent"),
    [
        (Look(10, works={"render": 4.0, "copy": 1.0}), Look(12, works={"render": 5.0, "copy": 1.1}), 50),
        (Look(10, works={"render": 4.0}), Look(12, works={"render": 4.0}), 0),
        (Look(10), Look(12, works={"render": 90.0}), 0),  # a program that only came now worked at another time
        (Look(10, works={"render": 4.0}), Look(12, works={"render": 1.0}), 0),  # one of them ended
        (Look(10, works={"render": 4.0}), Look(12, works={"render": 9.0}), 100),
        (Look(10, works={"rcs": 100}, clocks={"rcs": 1000}), Look(12, works={"rcs": 350}, clocks={"rcs": 2000}), 25),
        (Look(10), Look(12, load=43.4), 43),
        (Look(10), Look(12), None),
    ],
)
def test_how_busy_the_card_is(before: Look, after: Look, percent: int | None) -> None:
    assert load(before, after) == percent


def test_what_drivers_tell() -> None:
    amd = {
        "drm-driver": "amdgpu", "drm-memory-vram": "2048 KiB", "drm-resident-vram": "4096 KiB",
        "drm-memory-gtt": "512 KiB", "drm-engine-gfx": "1500000000 ns", "drm-engine-capacity-gfx": "2",
    }  # fmt: skip
    assert read_drm(amd) == Drm(4096 * 1024, 512 * 1024, {"gfx": 1.5}, {})
    shares = {"drm-driver": "i915", "drm-resident-system0": "900 KiB", "drm-engine-render": "2000000000 ns"}
    assert read_drm(shares) == Drm(None, 900 * 1024, {"render": 2}, {})
    newer = {"drm-driver": "xe", "drm-cycles-rcs": "250", "drm-total-cycles-rcs": "1000"}
    assert read_drm(newer) == Drm(None, 0, {"rcs": 250}, {"rcs": 1000})
    said = """# gpu         pid   type     sm    mem    enc    dec    jpg    ofa     fb   ccpm    command
# Idx           #    C/G      %      %      %      %      %      %     MB     MB    name
    0         77     C     61     20      -      -      -      -   3000      0    llama-server
    0         78     G      -      -      -      -      -      -    100      0    a page
    0         99     G     30      9      -      -      -      -    900      0    a game
"""
    assert read_pmon(said, {77, 78}) == (3100 * 1024**2, 61)
    assert read_pmon("", {77}) == (0, None)


@pytest.mark.skipif(sys.platform != "linux", reason="reads /proc")
def test_what_a_program_we_started_takes_is_counted() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", "x = b'x' * 90_000_000; print(flush=True); input()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as child:  # fmt: skip
        assert child.stdout
        assert child.stdin
        child.stdout.readline()
        found = usage._look_on_linux(child.pid)
        child.stdin.write(b"\n")
    assert 90e6 < found.memory < 150e6
    if not Path("/proc/driver/nvidia/version").exists():
        assert (found.card_memory, load(Look(0), found)) == (0, 0), "it does nothing with a card"
    assert usage._look_on_linux(child.pid, Path("/proc")).memory == 0, "it is gone"


@pytest.mark.skipif(sys.platform != "win32", reason="asks Windows")
def test_windows_tells_what_a_program_we_started_takes() -> None:
    with subprocess.Popen(
        [sys.executable, "-c", "x = b'x' * 90_000_000; print(flush=True); input()"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    ) as child:  # fmt: skip
        assert child.stdout
        assert child.stdin
        child.stdout.readline()
        ours = usage.Usage(shell=False)
        first = ours._look()
        child.stdin.write(b"\n")
    assert 90e6 < first.memory < 1e9
    assert ours._look().memory < first.memory - 80e6, "it is gone"
    assert 0 <= computer.card_taken() < 100 * GB


@pytest.mark.parametrize(
    ("card", "look", "said"),
    [
        (
            computer.Card("Example 9000", 6 * GB, "nvidia"),
            Look(0, 3 * GB, 5 * GB, load=40),
            {"name": "Example 9000", "used": 5 * GB, "all": 6 * GB, "load": 40},
        ),
        (
            computer.Card("Example", 0, "intel"),
            Look(0, 3 * GB),
            {"name": "Example", "used": None, "all": 0, "load": None},
        ),
        (None, Look(0, 3 * GB), None),
    ],
)
def test_the_page_can_ask(
    live: Live, monkeypatch: pytest.MonkeyPatch, card: computer.Card | None, look: Look, said: dict[str, Any] | None
) -> None:
    monkeypatch.setattr(computer, "look", lambda: computer.Computer(16 * GB, 8 * GB, (card,) if card else ()))
    monkeypatch.setattr(usage.Usage, "_look", lambda _: look)
    monkeypatch.setattr(usage, "PAUSE", 0)

    async def check(here: World) -> None:
        for answer in await asyncio.gather(*(here.http.get("/api/usage") for _ in range(2))):
            assert answer.json() == {"memory": {"used": 3 * GB, "all": 16 * GB}, "card": said}

    live(check)
