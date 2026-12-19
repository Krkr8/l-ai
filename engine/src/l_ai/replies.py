"""Writes replies. A reply belongs to the engine, not to a page: it goes on when every page is closed."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Protocol

from .chats import Chats
from .context import Memory, Said, tokens, with_summary
from .models import Ended, Model, ModelProblem, Request, Text, Thought, ToolCall, Turn
from .settings import Settings

log = logging.getLogger(__name__)

PAUSE = 0.04  # seconds between two writes: fast enough to look steady, slow enough to be cheap
MOST_ROUNDS = 12  # of asking for tools, before the model has to answer
SYSTEM = (
    "You are {name}, a helpful assistant. Answer in the language of the person. Be clear and to the point. "
    "Use Markdown where it helps. If you don't know something, say so."
)


class Busy(Exception):
    """This chat already has a reply on its way."""


class NoModel(Exception):
    """No model is chosen, or it is gone."""


class Models(Protocol):
    def find(self, name: str | None) -> Model: ...

    def is_away(self, name: str | None) -> bool: ...


@dataclass
class Job:
    message: str
    model: str | None
    task: asyncio.Task[None]


class Writer:
    """Collects pieces for a moment, saves them, and only then shows them."""

    def __init__(self, chats: Chats, chat: str, message: str) -> None:
        self.chats = chats
        self.chat = chat
        self.message = message
        self.kind = ""
        self.part = 0
        self.waiting = ""
        self.timer: asyncio.TimerHandle | None = None

    def add(self, kind: str, text: str) -> None:
        if kind != self.kind:
            self.flush()
            self.kind = kind
            self.part = 0
        self.waiting += text
        if not self.part and self.waiting.strip():
            self.flush()  # the first word doesn't wait
        elif self.timer is None:
            self.timer = asyncio.get_running_loop().call_later(PAUSE, self.flush)

    def flush(self) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if not self.waiting:
            return
        if not self.part:
            if not self.waiting.strip():
                return  # no part for a few empty lines
            self.part = self.chats.new_part(self.chat, self.message, self.kind)
            self.waiting = self.waiting.lstrip()
        text, self.waiting = self.waiting, ""
        self.chats.write(self.chat, self.message, self.part, text)

    def end(self) -> None:
        self.flush()
        self.waiting = ""
        self.kind = ""
        self.part = 0


class Replies:
    def __init__(self, chats: Chats, memory: Memory, settings: Settings, models: Models) -> None:
        self.chats = chats
        self.memory = memory
        self.settings = settings
        self.models = models
        self.jobs: dict[str, Job] = {}
        self.limits: dict[str, int] = {}  # what models said about their size when a chat didn't fit

    # --- what a person can do

    def begin(self, model: str | None, project: str | None, text: str, sent_key: str, think: bool | None) -> str:
        """A new chat with its first message."""
        known = self.chats.store.one("SELECT chat FROM messages WHERE sent_key = ?", sent_key)
        if known:
            return str(known["chat"])
        model = model or self.settings["model"]  # the chat keeps it, also when another one is chosen for new chats
        self.models.find(model)  # complains before there is a chat
        chat = self.chats.create(model, project, think)
        self.send(chat, text, sent_key)
        return chat

    def send(self, chat: str, text: str, sent_key: str) -> str:
        """Adds what the person wrote and starts the reply. The same [sent_key] never counts twice."""
        known = self.chats.store.one("SELECT id FROM messages WHERE sent_key = ?", sent_key)
        if known:
            return str(known["id"])
        self._must_be_free(chat)
        row = self.chats.row(chat)
        self.models.find(row["model"])  # complains before anything is written
        parent = self.chats.last_shown(chat)
        message = self.chats.add(chat, parent, "person", "done", [("text", text, None)], sent_key=sent_key)
        self.chats.tell_message(message)
        if not row["title"]:
            self.chats.change(chat, title=first_words(text))
        self._start(chat, message)
        return message

    def edit(self, message: str, text: str) -> str:
        """A new version of something the person wrote, with a new reply. The old ones stay."""
        row = self.chats.message_row(message)
        if row["role"] != "person":
            raise ValueError("only what the person wrote can be edited")
        self._must_be_free(row["chat"])
        self.models.find(self.chats.row(row["chat"])["model"])
        others = [
            (part["kind"], part["text"], part["data"])
            for part in self.chats.message(message)["parts"]
            if part["kind"] != "text"
        ]
        new = self.chats.add(row["chat"], row["parent"], "person", "done", [*others, ("text", text, None)])
        self.chats.tell_path(row["chat"])
        self._start(row["chat"], new)
        return new

    def retry(self, message: str) -> None:
        """Another version of a reply, or the missing reply to what the person wrote."""
        row = self.chats.message_row(message)
        self._must_be_free(row["chat"])
        self._start(row["chat"], row["parent"] if row["role"] == "assistant" else message)

    async def stop(self, chat: str) -> None:
        if job := self.jobs.get(chat):
            job.task.cancel()
            await asyncio.wait([job.task])

    def stop_here(self) -> None:
        """Ends every reply that a model on this computer is writing, because the person paused the AI."""
        for job in self.jobs.values():
            if not self.models.is_away(job.model):
                job.task.cancel("paused")

    async def end(self) -> None:
        """The engine is ending. What was written so far is saved already."""
        tasks = [job.task for job in self.jobs.values()]
        for task in tasks:
            task.cancel("ending")
        if tasks:
            await asyncio.wait(tasks, timeout=2)

    def _must_be_free(self, chat: str) -> None:
        if chat in self.jobs:
            raise Busy(chat)

    # --- writing

    def _start(self, chat: str, question: str) -> None:
        name = self.chats.row(chat)["model"] or self.settings["model"]
        self.models.find(name)
        message = self.chats.add(chat, question, "assistant", "writing", model=name)
        if len(self.chats.message(message)["versions"]) > 1:
            self.chats.tell_path(chat)
        else:
            self.chats.tell_message(message)
        task = asyncio.create_task(self._write(chat, message, name))
        self.jobs[chat] = Job(message, name, task)
        task.add_done_callback(lambda _: self._never_started(chat, message))
        self.chats.tell_chat(chat)

    def _never_started(self, chat: str, message: str) -> None:
        """A reply that is stopped before its first step never gets to clean up after itself."""
        if chat in self.jobs and self.jobs[chat].message == message:
            del self.jobs[chat]
            self.chats.finish(chat, message, "stopped")

    async def _write(self, chat: str, message: str, name: str | None) -> None:
        writer = Writer(self.chats, chat, message)
        state, problem = "done", None
        try:
            await self._rounds(chat, message, self.models.find(name), writer)
        except asyncio.CancelledError as cancelled:
            if cancelled.args == ("paused",):
                state, problem = "failed", {"kind": "paused", "detail": ""}
            else:
                state = "interrupted" if cancelled.args == ("ending",) else "stopped"
        except ModelProblem as error:
            state, problem = "failed", error.as_data()
        except Exception as error:
            log.exception("a reply failed")
            state, problem = "failed", {"kind": "failed", "detail": type(error).__name__}
        writer.end()
        del self.jobs[chat]
        self.chats.finish(chat, message, state, problem)  # type: ignore[arg-type]

    async def _rounds(self, chat: str, message: str, model: Model, writer: Writer) -> None:

        async def step(what: str) -> None:
            writer.end()
            self._end_step(chat, message)
            self.chats.new_part(chat, message, "step", data={"what": what, "state": "busy"})

        await model.prepare(step)
        self._end_step(chat, message)
        row = self.chats.row(chat)
        think = self.models.is_away(row["model"]) if row["think"] is None else bool(row["think"])
        said = self._said(chat, message)
        system = SYSTEM.format(name=self.settings["name"])
        extra: list[Turn] = []  # what happened with tools during this reply
        smaller_once = False
        for round in range(MOST_ROUNDS + 1):
            limit = min(model.limit, self.limits.get(model.name, model.limit))
            writing = min(8192, limit // 4)
            sized = _Sized(model, limit)

            fixed = tokens(system) + sum(tokens(turn.text) + 20 for turn in extra)
            fitted = await self.memory.fit(sized, said, fixed, writing, lambda: step("summing_up"))
            if fitted.summed_up:
                self._end_step(chat, message)
            request = Request(with_summary(system, fitted.summary), (*fitted.turns, *extra), most=writing, think=think)
            text, calls, ended = "", [], None
            try:
                async for piece in model.answer(request):
                    match piece:
                        case Text(words):
                            text += words
                            writer.add("text", words)
                        case Thought(words):
                            writer.add("thought", words)
                        case ToolCall():
                            calls.append(piece)
                        case Ended():
                            ended = piece
            except ModelProblem as error:
                known = error.facts.get("limit")
                if error.kind == "too_long" and not smaller_once and not text:
                    # It holds less than we thought. Believe it, and try once more.
                    smaller_once = True
                    self.limits[model.name] = known if known and known < limit else limit // 2
                    continue
                raise
            writer.end()
            assert ended is not None
            if ended.why == "length":
                self.chats.new_part(chat, message, "note", data={"what": "too_long_to_finish"})
            if not calls:
                if not text.strip() and not any(turn.role == "tool" for turn in extra):
                    raise ModelProblem("broken", "The answer was empty.")
                return
            if round == MOST_ROUNDS:
                raise ModelProblem("broken", "The model kept asking for tools.")
            extra.append(Turn("assistant", text, calls=tuple(calls), replay=ended.replay))
            extra.extend(self._result(call) for call in calls)

    def _result(self, call: ToolCall) -> Turn:
        if call.values() is None:
            return Turn("tool", "The values were not valid JSON. Try again.", answers=call.id, failed=True)
        return Turn("tool", f"There is no tool called {call.name}.", answers=call.id, failed=True)

    def _end_step(self, chat: str, message: str) -> None:
        for part in self.chats.message(message)["parts"]:
            if part["kind"] == "step" and part["data"].get("state") == "busy":
                self.chats.set_part(chat, message, part["id"], {**part["data"], "state": "done"})

    def _said(self, chat: str, until: str) -> list[Said]:
        """The conversation before the reply [until], as the model should see it."""
        found = []
        for message in self.chats.path(chat):
            if message["id"] == until:
                break
            text = "\n\n".join(part["text"] for part in message["parts"] if part["kind"] == "text")
            if text.strip():
                role: Any = message["role"]
                found.append(Said(message["id"], Turn(role, text)))
        return found


class _Sized:
    """The same model, with the size we learned it really has."""

    def __init__(self, model: Model, limit: int) -> None:
        self.name = model.name
        self.limit = limit
        self.answer = model.answer


def first_words(text: str, most: int = 60) -> str:
    line = " ".join(text.split())
    if len(line) <= most:
        return line
    return line[:most].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
