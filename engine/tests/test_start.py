"""Starts the real engine as a separate program, the way the shell does."""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest

from l_ai.store import Store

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
        return engine, read(engine)

    yield go
    for engine in running:
        engine.kill()
        engine.wait()
        for pipe in (engine.stdin, engine.stdout):
            if pipe:
                pipe.close()


def read(engine: subprocess.Popen[str]) -> dict[str, Any]:
    """The next thing that it says to the shell, apart from what the person chose for the desktop."""
    assert engine.stdout
    while "desktop" in (said := json.loads(engine.stdout.readline())):
        pass
    return dict(said)


def test_it_ends_when_the_shell_is_gone(start: Start) -> None:
    engine, hello = start()
    assert httpx2.get(hello["ready"]).status_code == 303
    assert engine.stdin
    engine.stdin.close()
    assert engine.wait(10) == 0


@pytest.mark.skipif(sys.platform == "win32", reason="Windows keeps the folders of people apart by itself")
def test_nobody_else_on_the_computer_can_read_it(start: Start, tmp_path: Path) -> None:
    (tmp_path / "data").mkdir(mode=0o755)
    start()
    assert (tmp_path / "data").stat().st_mode & 0o777 == 0o700
    for one in ("l-ai.db", "logs/engine.log"):
        assert (tmp_path / "data" / one).stat().st_mode & 0o777 == 0o600


def test_the_shell_can_ask_for_another_ticket(start: Start) -> None:
    engine, _ = start()
    assert engine.stdin
    assert engine.stdout
    engine.stdin.write("not json\n" + json.dumps({"want": "ticket", "for": "browser"}) + "\n")
    engine.stdin.flush()
    answer = read(engine)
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


def test_a_crash_in_the_middle_of_a_reply_loses_nothing(start: Start, tmp_path: Path) -> None:
    fakes = Path(__file__).parents[2] / "tests" / "fakes" / "model_server.py"
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        fake_port = free.getsockname()[1]
    fake = subprocess.Popen([sys.executable, str(fakes), "--port", str(fake_port)])
    try:
        data = tmp_path / "data"
        data.mkdir()
        store = Store(data)
        models = [{"name": "slow", "limit": 8000}]
        address = f"http://127.0.0.1:{fake_port}/v1"
        store.set(
            "sources",
            [{"id": "fake", "kind": "openai", "name": "Fake", "address": address, "models": models}],
        )
        store.set("model", "fake/slow")
        store.close()
        for _ in range(100):
            try:
                httpx2.get(f"{address}/models")
                break
            except httpx2.HTTPError:
                time.sleep(0.05)

        engine, hello = start()
        with sign_in(hello["ready"]) as page:
            chat = page.post("/api/chats", json={}).json()["chat"]["id"]
            page.post(f"/api/chats/{chat}/messages", json={"text": "Hello", "key": "a"}).raise_for_status()
            shown = ""
            with page.stream("GET", "/api/events") as events:
                for line in events.iter_lines():
                    if line.startswith("data: ") and (event := json.loads(line[6:]))["kind"] == "text":
                        shown += event["text"]
                        if len(shown) > 60:
                            break
                engine.kill()
                engine.wait()

        _, hello = start()
        with sign_in(hello["ready"]) as page:
            reply = page.get(f"/api/chats/{chat}").json()["messages"][-1]
            assert reply["state"] == "interrupted"
            assert shown in reply["parts"][0]["text"]
            assert not page.get("/api/state").json()["chats"][0]["writing"]
            page.post(f"/api/messages/{reply['id']}/retry").raise_for_status()
        log = (data / "logs" / "engine.log").read_text("utf-8")
        assert "listens on port" in log
        assert str(fake_port) not in log, "the log names addresses, and people share it"
    finally:
        fake.kill()
        fake.wait()


def sign_in(ready: str) -> httpx2.Client:
    address = ready.partition("/login")[0]
    secret = httpx2.get(ready).headers["set-cookie"].partition(";")[0]
    return httpx2.Client(base_url=address, headers={"Origin": address, "Cookie": secret})
