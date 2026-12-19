"""Starts the real engine as a separate program, the way the shell does."""

import json
import os
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

Start = Callable[..., tuple[subprocess.Popen[str], dict[str, Any]]]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    page = tmp_path / "page"
    page.mkdir()
    (page / "index.html").write_text("<p>hello</p>")
    running: list[subprocess.Popen[str]] = []

    def go(port: int = 0) -> tuple[subprocess.Popen[str], dict[str, Any]]:
        engine = subprocess.Popen(
            [sys.executable, "-m", "l_ai", "--shell", "--port", str(port)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "L_AI_DATA": str(tmp_path / "data"), "L_AI_PAGE": str(page)},
        )
        running.append(engine)
        assert engine.stdout
        return engine, json.loads(engine.stdout.readline())

    yield go
    for engine in running:
        engine.kill()
        engine.wait()
        for pipe in (engine.stdin, engine.stdout):
            if pipe:
                pipe.close()


def test_it_ends_when_the_shell_is_gone(start: Start) -> None:
    engine, hello = start()
    assert httpx2.get(hello["ready"]).status_code == 303
    assert engine.stdin
    engine.stdin.close()
    assert engine.wait(10) == 0


def test_the_shell_can_ask_for_another_ticket(start: Start) -> None:
    engine, _ = start()
    assert engine.stdin
    assert engine.stdout
    engine.stdin.write("not json\n" + json.dumps({"want": "ticket", "for": "browser"}) + "\n")
    engine.stdin.flush()
    answer = json.loads(engine.stdout.readline())
    assert answer["to"] == "browser"
    assert httpx2.get(answer["ticket"]).status_code == 303


def test_two_engines_never_share_a_folder(start: Start) -> None:
    start()
    second, hello = start()
    assert hello == {"failed": "in-use"}
    assert second.wait(10) == 3


def test_a_taken_port_is_not_the_end(start: Start) -> None:
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        taken = other.getsockname()[1]
        _, hello = start(taken)
    assert f":{taken}/" not in hello["ready"]
    assert httpx2.get(hello["ready"]).status_code == 303


@pytest.mark.skipif(sys.platform == "win32", reason="Windows protects the folder itself")
def test_only_this_user_can_read_the_secret(start: Start, tmp_path: Path) -> None:
    start()
    assert (tmp_path / "data" / "session.key").stat().st_mode & 0o077 == 0
