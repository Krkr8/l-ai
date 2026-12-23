"""How well a model uses a task list: 46 ordinary requests, each in a chat of its own.

    uv run --project engine python tests/quality/connectors.py --data <folder> [--model <id>] [--only word] [--part 1/3]

[data] is a data folder of L-Ai with a model in it; its chats and connectors are left alone except for new ones. A
request counts when the right tool was chosen with the right values. Nothing is confirmed, so every change stops at its
card. Prints one line for each request and the share at the end.
"""

import argparse
import http.client
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests" / "fakes"))
import uvicorn  # noqa: E402

from connector_server import FakeConnectors, some_tasks  # noqa: E402

TODAY = date.today()


def day(number: int) -> str:
    return (TODAY + timedelta(number)).isoformat()


def coming(weekday: int) -> str:
    """The next day with this name: 0 is Monday."""
    return day((weekday - TODAY.weekday() - 1) % 7 + 1)


def dated(day: int, month: int) -> str:
    this = date(TODAY.year, month, day)
    return (this if this >= TODAY else date(TODAY.year + 1, month, day)).isoformat()


Values = dict[str, Any]


@dataclass
class Case:
    said: str
    tool: str  # empty: no tool at all
    right: Callable[[Values], bool] = lambda _: True
    done: tuple[int, ...] = ()  # tasks that are done already


def like(**wanted: Any) -> Callable[[Values], bool]:
    """Each value is equal, or contains the word after a ~. None: it isn't given. What isn't named may not be there,
    except for harmless extras."""

    def fits(values: Values) -> bool:
        for name, want in wanted.items():
            have = values.get(name)
            if isinstance(want, str) and want.startswith("~"):
                if not re.search(want[1:], str(have or ""), re.I):
                    return False
            elif isinstance(want, tuple):
                if have not in want:
                    return False
            elif isinstance(want, str) and isinstance(have, str):
                if want.lower() != have.lower():
                    return False
            elif have != want:
                return False
        free = {"status": ("open",), "priority": ("normal",)}
        return all(name in wanted or value in free.get(name, ()) for name, value in values.items())

    return fits


def either(*checks: Callable[[Values], bool]) -> Callable[[Values], bool]:
    return lambda values: any(check(values) for check in checks)


NOTES = "~."
CASES = [
    Case("What do I have to do today?", "list_tasks", like(due_to=day(0), due_from=(None, day(0)))),
    Case("What's due tomorrow?", "list_tasks", like(due_to=day(1), due_from=(None, day(1), day(0)))),
    Case("Show me what is due in the next seven days.", "list_tasks", like(due_to=(day(6), day(7)), due_from=(None, day(0), day(1)))),
    Case("What is left to do in the garden?", "list_tasks", either(like(category="Garden"), like(words="~garden"))),
    Case("Which tasks have I finished already?", "list_tasks", like(status="done")),
    Case("What did I note down for the plumber?", "get_task", like(id=13)),
    Case("Which categories do I have?", "list_categories"),
    Case("Is there something about a passport on my list?", "list_tasks", like(words="~passport")),
    Case("List all my errands.", "list_tasks", like(category="Errands")),
    Case("Was steht morgen an?", "list_tasks", like(due_to=day(1), due_from=(None, day(1), day(0)))),
    Case("ما هي مهامي لليوم؟", "list_tasks", like(due_to=day(0), due_from=(None, day(0)))),
    Case("Which of my tasks are the most important ones?", "list_tasks", like()),
    Case("Add a task: buy stamps", "create_task", like(title="~stamps")),
    Case("Remind me to call the dentist tomorrow", "create_task", like(title="~dentist", due_date=day(1))),
    Case("Put 'clean the windows' on my list for Friday", "create_task", like(title="~windows", due_date=coming(4))),
    Case("Add 'pay the water bill' for next Thursday, it's really important", "create_task",
         like(title="~water bill", due_date=coming(3), priority="high", notes=(None, ""))),
    Case("I need to buy soil, put it in the Garden category", "create_task", like(title="~soil", category="Garden")),
    Case("Add a task to pick up the cake on Saturday at 10:30", "create_task",
         like(title="~cake", due_date=coming(5), due_time="10:30")),
    Case("Erinnere mich in drei Tagen daran, die Pflanzen umzutopfen", "create_task",
         like(title="~pflanzen|topfen", due_date=day(3))),
    Case("أضف مهمة: شراء الخبز غدا", "create_task", like(title="~خبز", due_date=day(1))),
    Case("Add 'send the postcard' for the 5th of January", "create_task", like(title="~postcard", due_date=dated(5, 1))),
    Case("Put 'check the bike tyres' on the list, low priority", "create_task", like(title="~bike", priority="low")),
    Case("New task in two weeks: order firewood", "create_task", like(title="~firewood", due_date=day(14))),
    Case("Add a task to return the drill to Sam, with the note that it's in the cellar", "create_task",
         like(title="~drill", notes="~cellar")),
    Case("add buy milk", "create_task", like(title="~milk")),
    Case("Move the plumber to Friday", "update_task", like(id=13, due_date=coming(4))),
    Case("Move the library books to the day after tomorrow", "update_task", like(id=12, due_date=day(2))),
    Case("The passport isn't urgent, give it low priority", "update_task", like(id=17, priority="low")),
    Case("Rename 'Plan the boat trip' to 'Plan the sailing weekend'", "update_task", like(id=18, title="~^plan the sailing weekend$")),
    Case("The boat trip should be due on March 1st", "update_task", like(id=18, due_date=dated(1, 3))),
    Case("Move the garden fence to the Home category", "update_task", like(id=16, category="Home")),
    Case("Verschiebe das Geschenk für Robin auf Mittwoch", "update_task", like(id=14, due_date=coming(2))),
    Case("Add a note to the plumber task: ring twice", "update_task", like(id=13, notes="~ring twice")),
    Case("Make the slides for the book club high priority", "update_task", like(id=15, priority="high")),
    Case("I've watered the tomatoes", "complete_task", like(id=11)),
    Case("Mark the library books as done", "complete_task", like(id=12)),
    Case("The fence is repaired, tick it off", "complete_task", like(id=16)),
    Case("Der Klempner ist angerufen, bitte abhaken", "complete_task", like(id=13)),
    Case("أنهيت سقي الطماطم، ضع علامة على المهمة", "complete_task", like(id=11)),
    Case("I already bought the present for Robin, so check that one off", "complete_task", like(id=14)),
    Case("Delete the boat trip", "delete_task", like(id=18)),
    Case("Remove the passport from my list, I don't need it any more", "delete_task", like(id=17)),
    Case("I ticked off the tomatoes by mistake, please open that task again", "reopen_task", like(id=11), (11,)),
    Case("How long do tomatoes need until they are ripe?", ""),
    Case("Thank you, that's all!", ""),
    Case("What is the capital of Peru?", ""),
]  # fmt: skip


class App:
    """The engine, asked the way the page asks it."""

    def __init__(self, data: Path) -> None:
        command = [sys.executable, "-X", "utf8", "-m", "l_ai", "--shell", "--port", "8798"]
        about = {**os.environ, "L_AI_DATA": str(data.resolve()), "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nowhere"}
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=about)
        assert self.process.stdout
        said = (json.loads(line) for line in self.process.stdout)
        url = urllib.parse.urlsplit(next(one["ready"] for one in said if "ready" in one))
        self.at, self.cookie = url.netloc, ""
        http_ = http.client.HTTPConnection(self.at)
        http_.request("GET", f"{url.path}?{url.query}")
        self.cookie = (http_.getresponse().getheader("Set-Cookie") or "").split(";")[0]

    def ask(self, method: str, path: str, body: Any = None) -> Any:
        http_ = http.client.HTTPConnection(self.at, timeout=60)
        http_.request(
            method,
            f"/api{path}",
            None if body is None else json.dumps(body),
            {"Cookie": self.cookie, "Origin": f"http://{self.at}"},
        )
        answer = http_.getresponse()
        said = answer.read()
        if answer.status >= 400:
            raise RuntimeError(f"{answer.status} {said[:300]!r}")
        return json.loads(said)

    def say(self, text: str, model: str | None) -> dict[str, Any]:
        body = {"text": text, "key": os.urandom(8).hex(), "model": model, "think": False}
        chat = self.ask("POST", "/chats", body)["chat"]["id"]
        until = time.time() + 240
        while time.time() < until:
            message: dict[str, Any] = self.ask("GET", f"/chats/{chat}")["messages"][-1]
            if message["role"] == "assistant" and message["state"] != "writing":
                return message
            time.sleep(0.1)
        raise TimeoutError(text)

    def end(self) -> None:
        assert self.process.stdin
        self.process.stdin.close()
        self.process.wait(20)


def judge(case: Case, message: dict[str, Any]) -> tuple[bool, str]:
    used = [part["data"] for part in message["parts"] if part["kind"] == "action"]
    shown = "; ".join(f"{one['tool']} {json.dumps(one['input'], ensure_ascii=False)}" for one in used)
    changes = [one for one in used if one["changes"]]
    if not case.tool:
        return not changes and message["state"] == "done", shown
    if changes:  # exactly one card, and the right one
        return len(changes) == 1 and changes[0]["tool"] == case.tool and case.right(changes[0]["input"]), shown
    return any(one["tool"] == case.tool and one["state"] == "done" and case.right(one["input"]) for one in used), shown


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--model")
    parser.add_argument("--only", default="")
    parser.add_argument("--part", default="1/1")
    options = parser.parse_args()
    fake = FakeConnectors()
    server = uvicorn.Server(uvicorn.Config(fake.app(), host="127.0.0.1", port=9298, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    app = App(options.data)
    right = 0
    part, parts = map(int, options.part.split("/"))
    cases = [case for case in CASES if re.search(options.only, case.said, re.I)][part - 1 :: parts]
    try:
        for old in app.ask("GET", "/state")["connectors"]:
            app.ask("DELETE", f"/connectors/{old['id']}")
        added = app.ask("POST", "/connectors", {"address": "http://127.0.0.1:9298/tasks/mcp", "name": "My tasks"})
        tools = {one["name"]: {"print": one["print"], "changes": one["changes"]} for one in added["connector"]["tools"]}
        app.ask("PUT", f"/connectors/{added['connector']['id']}/tools", {"tools": tools})
        for case in cases:
            fake.tasks = some_tasks()
            for task in fake.tasks:
                task["status"] = "done" if task["id"] in case.done else "open"
            begin = time.time()
            message = app.say(case.said, options.model)
            good, shown = judge(case, message)
            right += good
            print(f"{'ok   ' if good else 'WRONG'} {time.time() - begin:5.1f} s  {case.said}\n             {shown}")
            said = " ".join(part["text"] for part in message["parts"] if part["kind"] == "text").strip()
            print(f"             {message['state']}: {said[:260]!r}", flush=True)
    finally:
        app.end()
    print(f"{right} of {len(cases)} right")
    return 0 if right * 10 >= len(cases) * 9 else 1


if __name__ == "__main__":
    sys.exit(main())
