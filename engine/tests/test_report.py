"""What a person can copy for a report: enough to find a mistake, and nothing about them."""

import ast
import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

import l_ai
from conftest import World
from l_ai import report

Live = Callable[[Any], None]
PRIVATE = ("walrus", "Anna", "anna", "sk-1234", "example.org", "Marzipan")


def test_it_says_what_helps_and_nothing_private(live: Live) -> None:
    async def check(here: World) -> None:
        await here.connect("tasks", "Anna's tasks")
        page = await here.chat("echo")
        await here.send(page, "Is Marzipan good for a walrus?")
        await page.finished()
        await here.http.patch(f"/api/chats/{page.chat}", json={"title": "Marzipan"})
        wrong = await here.chat("wrong-key")
        await here.send(wrong, "Hello")
        await wrong.finished()
        store = here.engine.store
        sources = store.setting("sources")
        sources[0]["name"], sources[0]["address"] = "Anna's computer", "https://anna.example.org/v1"
        sources[0]["models"][0]["name"] = "walrus-7b"
        store.set("sources", sources)
        store.run(
            "UPDATE messages SET problem = json_set(problem, '$.detail', 'sk-1234 of anna') WHERE problem NOT NULL"
        )
        text = (await here.http.get("/api/report")).raise_for_status().json()["text"]
        assert text.startswith(f"L-Ai {l_ai.__version__}")
        for one in (
            "System: ",
            "Processor: ",
            "Memory: ",
            "25 from openai",
            "Chats: 2",
            "1 of the person's own",
            "wrong_key",
        ):
            assert one in text, f"{one} in {text}"
        for one in (*PRIVATE, str(here.engine.store.folder), Path.home().name):
            assert one not in text, f"{one} in {text}"

    live(check)


def test_errors_are_noted_without_what_came_with_them(tmp_path: Path) -> None:
    handler = report.noting(tmp_path)
    ours, theirs = logging.getLogger("l_ai.replies"), logging.getLogger("asyncio")
    for logger in (ours, theirs):
        logger.addHandler(handler)
    try:
        ours.info("nothing to note")
        ours.warning("a download failed: %s", "/home/anna/walrus.gguf")
        theirs.error("Task was never retrieved: walrus")
        try:
            try:
                json.loads("walrus")
            except ValueError as error:
                raise KeyError("Anna") from error
        except KeyError:
            ours.exception("a reply failed")
        try:
            report.last(tmp_path / "walrus")  # inside of L-Ai
            Path(tmp_path / "walrus" / "anna").write_text("x")
        except OSError:
            ours.exception("Couldn't write")
    finally:
        for logger in (ours, theirs):
            logger.removeHandler(handler)
        handler.close()
    noted = report.last(tmp_path)
    today = time.strftime("%Y-%m-%d")
    assert len(noted) == 4 and all(one.startswith(today) for one in noted)
    assert noted[0].endswith("WARNING replies: a download failed: …")
    assert noted[1].endswith("ERROR asyncio")
    assert "ERROR replies: a reply failed (KeyError after JSONDecodeError, at test_report.py:" in noted[2]
    assert "FileNotFoundError" in noted[3]
    assert not any(one in "\n".join(noted) for one in PRIVATE)


def test_the_last_step_in_l_ai_is_always_named() -> None:
    def deeper(steps: int) -> None:
        if not steps:
            raise ValueError
        deeper(steps - 1)

    names: dict[str, Any] = {}
    exec(compile("def ours(then):\n    then(7)", str(Path("/x/l_ai/ours.py")), "exec"), names)
    with pytest.raises(ValueError) as found:
        names["ours"](deeper)
    place = report._place(found.value)
    assert place.startswith("ours.py:2 > test_report.py:") and place.count(" > ") == 3


def test_only_the_last_ones_are_kept(tmp_path: Path) -> None:
    handler = report.noting(tmp_path)
    logger = logging.getLogger("l_ai.many")
    logger.addHandler(handler)
    logger.propagate = False
    for number in range(3000):
        logger.warning("something went wrong, for the sake of a test", extra={"number": number})
    logger.removeHandler(handler)
    handler.close()
    assert len(report.last(tmp_path)) == report.MOST
    assert sum(one.stat().st_size for one in tmp_path.rglob("*") if one.is_file()) < 250_000


def test_every_text_for_the_log_is_a_fixed_one() -> None:
    """What stands in the first place is written into the report. A name put into it there would get out."""
    for path in Path(l_ai.__file__).parent.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in ("warning", "error", "exception", "critical")
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "log"
            ):
                assert isinstance(node.args[0], ast.Constant), f"{path.name}:{node.lineno}"
