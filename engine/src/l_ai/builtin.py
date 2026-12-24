"""The tools that L-Ai brings along: the web, the person's folder, sums, reminders, the weather and more.

They stand among the connectors, with the same switches, the same cards and the same list of what was looked up. Only
their work is done here, or in `own`, and not by a server.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import catalog, computer, toolbox
from .computer import GB
from .own import NotThere, agenda, apps, past, saving, sums, weather
from .own.agenda import Agenda
from .own.folder import Folder
from .own.programs import Programs
from .own.reminders import AGAIN, Reminders
from .store import Store

if TYPE_CHECKING:
    from .chats import Chats
    from .files import Files
    from .link import Outcome

log = logging.getLogger(__name__)

SCHEME = "l-ai:"  # stands where a connector has its address
WEB, FILES, COMPUTER = "l-ai-web", "l-ai-files", "l-ai-computer"
SUMS, REMINDERS, CHATS, WEATHER = "l-ai-sums", "l-ai-reminders", "l-ai-chats", "l-ai-weather"
CALENDAR, SAVE, SCREEN, APPS, PROGRAMS = (
    "l-ai-calendar", "l-ai-save", "l-ai-screen", "l-ai-apps", "l-ai-programs",
)  # fmt: skip
IDS = (WEB, FILES, SAVE, REMINDERS, CALENDAR, CHATS, WEATHER, SUMS, COMPUTER, SCREEN, APPS, PROGRAMS)
ONLY_HERE = tuple(id for id in IDS if id not in (WEB, WEATHER))  # nothing leaves the computer when these are used
MODELS_TOOL = "models_for_computer"  # comes along only when the person speaks of models
PRIVATE = (FILES, CHATS, CALENDAR, SCREEN)  # for models on this computer only, until the person says otherwise
WAITING = (FILES, CALENDAR, PROGRAMS)  # those need something first: a folder, a link, a download
PARALLEL = "https://search.parallel.ai/mcp"  # searches that are free and want no account. The first one is asked first
EXA = "https://mcp.exa.ai/mcp"
MOST_PAGES = 5  # in one search
LONGEST_PAGE = 12_000  # letters
LONGEST_PASSAGE = 1_600  # letters of one page in a search


@dataclass(frozen=True)
class OwnTool:
    name: str
    title: str
    about: str
    inputs: dict[str, Any]
    changes: bool = False


def _inputs(needed: str = "", /, **values: Any) -> dict[str, Any]:
    """Of each value, what it is about. For anything but words, the whole schema."""
    found = {
        name: about if isinstance(about, dict) else {"type": "string", "description": about}
        for name, about in values.items()
    }
    return {"type": "object", "properties": found, **({"required": needed.split()} if needed else {})}


def _number(about: str) -> dict[str, Any]:
    return {"type": "integer", "description": about}


def _one_of(about: str, options: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(options), "description": about}


TOOLS: dict[str, tuple[OwnTool, ...]] = {
    WEB: (
        OwnTool(
            "search_web", "Search the web",
            "Searches the web and gives the best pages with their addresses and the passages that fit. For what "
            "changes with time or what you don't know for sure: news, prices, versions, people, places. Name the pages "
            "that you used, as links.",
            _inputs("query", query="What to look for, in plain words"),
        ),
        OwnTool(
            "read_page", "Read a web page",
            "Reads one page of the web as text. For an address that the person gave, or one from a search when its "
            "passages aren't enough.",
            _inputs("address", address="The whole address, beginning with https://"),
        ),
    ),
    FILES: (
        OwnTool(
            "list_files", "Look into the folder",
            "Lists the files and folders in the folder that the person chose for you, or in one of the folders in it.",
            _inputs(folder="A folder in it, as it stands in the list. Leave it out for the whole folder"),
        ),
        OwnTool(
            "search_files", "Search the files",
            "Finds the files in the person's folder that have some words in their name or their text.",
            _inputs("words", words="One or a few words that stand in the file"),
        ),
        OwnTool(
            "read_file", "Read a file",
            "Reads one file of the person's folder: texts, tables, code and PDF. Long ones come in parts.",
            _inputs(
                "file", file="The file, as it stands in the list", part=_number("Which part of a long one, from 1 on"),
            ),
        ),
    ),
    SAVE: (
        OwnTool(
            "save_file", "Save as a file",
            "Saves a text as a new file on the person's computer, when they ask for a file. The app shows them the "
            "file first and asks. It never writes over another file.",
            _inputs(
                "name text", name="The name with its ending, such as shopping.md, table.csv or notes.txt",
                text="Everything that the file should hold",
            ),
            changes=True,
        ),
    ),
    REMINDERS: (
        OwnTool(
            "set_reminder", "Set a reminder",
            "Reminds the person at a time: the app says it on their computer. Call it when they want to be reminded or "
            "want a timer or an alarm. Give either in_minutes, or a time with a day. If they said no time, ask them "
            "for it first.",
            _inputs(
                "text", text="What to remind them of, in their language and in a few words",
                day="The day as YYYY-MM-DD. Leave it out for the next time the clock shows that time",
                time="The time as HH:MM, on a clock with 24 hours",
                in_minutes=_number('For "in 20 minutes" or "in two hours" (120), instead of a day and a time'),
                repeat=_one_of("Only when it should come again and again", AGAIN),
            ),
            changes=True,
        ),
        OwnTool(
            "list_reminders", "Look at the reminders",
            "Lists the reminders that are set in this app, with their ids.", _inputs(),
        ),
        OwnTool(
            "remove_reminder", "Remove a reminder",
            "Removes one reminder. Look at the list first, for its id.",
            _inputs("id", id=_number("The id from the list")), changes=True,
        ),
    ),
    CALENDAR: (
        OwnTool(
            "look_at_calendar", "Look at the calendar",
            "Shows what stands in the person's calendar on some days. It can only read: nothing can be added or "
            "changed there.",
            _inputs(
                **{"from": {"type": "string", "format": "date", "description": "The first day as YYYY-MM-DD"},
                   "to": {"type": "string", "format": "date", "description": "The last day as YYYY-MM-DD"},
                   "words": "Only entries with these words. Leave it out to see everything"},
            ),
        ),
    ),
    CHATS: (
        OwnTool(
            "search_chats", "Search earlier chats",
            "Finds what the person and you said in their earlier chats in this app. Use it when they speak of "
            "something from another chat.",
            _inputs("words", words="A few words that were said there, without filler words"),
        ),
        OwnTool(
            "read_chat", "Read an earlier chat",
            "Reads one earlier chat, when what the search shows isn't enough.",
            _inputs("chat_id", chat_id="The chat_id from the search"),
        ),
    ),
    WEATHER: (
        OwnTool(
            "look_at_weather", "Look at the weather",
            "The weather now and for the next ten days at a place. If you don't know the place, ask the person for it.",
            _inputs(
                "place", place="The town, if needed with its country",
                day="One day as YYYY-MM-DD. Leave it out for now and all days",
            ),
        ),
    ),
    SUMS: (
        OwnTool(
            "work_out", "Work something out",
            "Works out sums exactly. Always use it for anything beyond the simplest sum, and never guess a number.",
            _inputs(
                "sum", sum="For example 1234 * 56.7, 15% of 80, sqrt(2), or mean(3, 4, 8). Several with a line each",
            ),
        ),
        OwnTool(
            "count_days", "Count days",
            "Counts the days between two dates, or tells which day it is some time after or before one.",
            _inputs(
                "start", start="The first day as YYYY-MM-DD",
                end="The last day as YYYY-MM-DD, to count what lies between",
                days=_number("Days to go on, or back with a minus"), weeks=_number("The same in weeks"),
                months=_number("The same in months"), years=_number("The same in years"),
            ),
        ),
    ),
    COMPUTER: (
        OwnTool(
            "look_at_computer", "Look at this computer",
            "Tells what the person's computer has: its system, processor, memory, graphics card and free space. Use it "
            "whenever they speak of their PC or its specs.",
            _inputs(),
        ),
        OwnTool(
            MODELS_TOOL, "See which models run here",
            "Tells which AI models can run on the person's computer, and how fast. Only for questions about models.",
            _inputs(),
        ),
    ),
    SCREEN: (
        OwnTool(
            "look_at_screen", "Look at the screen",
            "Takes one picture of the person's screen and shows it to you. For questions about what they see there. "
            "The app asks them first.",
            _inputs(),
        ),
    ),
    APPS: (
        OwnTool(
            "open_app", "Open a program",
            "Starts a program on the person's computer, when they ask for it. The app asks them first.",
            _inputs("name", name="Its name, such as Firefox"), changes=True,
        ),
        OwnTool(
            "control_media", "Control music and sound",
            "Plays or pauses the music or video that runs on the person's computer, goes to the next or the one "
            "before, or changes the sound.",
            _inputs("what", what=_one_of("What to do", apps.MEDIA)), changes=True,
        ),
    ),
    PROGRAMS: (
        OwnTool(
            "run_program", "Run a small program",
            "Runs a Python program that you write, and gives back what it prints. For work on lists, tables and texts "
            "that is too much for work_out. It has Python's own modules only, no internet, no files and ten seconds. "
            "The app shows the person the program first and asks.",
            _inputs("code", code="The whole program. Only what it prints with print() comes back"),
        ),
    ),
}  # fmt: skip


@dataclass(frozen=True)
class Asker:
    """Who wants to know, for the tools that need it."""

    chat: str | None = None
    away: bool = True  # whether the model is a cloud


NOBODY = Asker()


class BuiltIn:
    def __init__(
        self,
        store: Store,
        files: "Files",
        chats: "Chats",
        reminders: Reminders,
        programs: Programs,
        say: Callable[..., str],
        models_folder: Callable[[], Path],
        addresses: dict[str, str],
    ) -> None:
        """[say] gives their names in the language of the person, [models_folder] is where models are kept.
        [addresses] puts test servers in the place of the real ones."""
        self.store = store
        self.files = files
        self.chats = chats
        self.reminders = reminders
        self.programs = programs
        self.say = say
        self.models_folder = models_folder
        self.agenda = Agenda()
        self.secret: Callable[[str], Any] | None = None  # reads one from the vault
        self.addresses = addresses
        self.picture: Callable[[], bytes] = _screen
        self._parallel_rests = 0.0  # until when only the other search is asked

    def prepare(self) -> None:
        """Puts them among the connectors. What the person switched on or off stays."""
        with self.store.together():
            for place, id in enumerate(IDS, 1):
                self.store.run(
                    "INSERT INTO connectors (id, name, address, enabled, local_only, only_asked, confirmed_at, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET "
                    "name = excluded.name, created_at = excluded.created_at",
                    id, self.say(id), SCHEME + id, id not in WAITING, id in PRIVATE, id == WEB, time.time(), place,
                )  # fmt: skip
                self.store.run("UPDATE tools SET gone = 1 WHERE connector = ?", id)
                for position, one in enumerate(TOOLS[id]):
                    print = toolbox.print_of(one.name, one.title, one.about, one.inputs)
                    self.store.run(
                        "INSERT INTO tools (connector, name, position, title, description, inputs, claims, print, "
                        "changes, confirmed) VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?) ON CONFLICT (connector, name) DO "
                        "UPDATE SET position = excluded.position, title = excluded.title, "
                        "description = excluded.description, inputs = excluded.inputs, print = excluded.print, "
                        "changes = excluded.changes, confirmed = excluded.print, gone = 0",
                        id, one.name, position, one.title, one.about, json.dumps(one.inputs), print, one.changes, print,
                    )  # fmt: skip
                self.store.run("DELETE FROM tools WHERE connector = ? AND gone", id)

    def about(self, id: str) -> dict[str, Any]:
        """What the person chose for one of them."""
        row = self.store.one("SELECT server FROM connectors WHERE id = ?", id)
        found: dict[str, Any] = json.loads(row["server"]) if row else {}
        return found

    def folder(self) -> Path | None:
        """The one that the person chose for the files."""
        chosen = self.about(FILES).get("folder")
        return Path(chosen) if chosen else None

    def saves_in(self) -> Path:
        chosen = self.about(SAVE).get("folder")
        return saving.folder(Path(chosen) if chosen else None)

    def more_about(self, id: str) -> dict[str, Any]:
        """For the page: what belongs to one of them only."""
        match id:
            case "l-ai-save":
                return {"folder": str(self.saves_in())}
            case "l-ai-files":
                return {"folder": self.about(FILES).get("folder")}
            case "l-ai-calendar":
                return {"link": self.about(CALENDAR).get("host")}
            case "l-ai-programs":
                return {"ready": self.programs.ready(), "size": self.programs.python.size}
        return {}

    async def before(self, tool: str, values: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """What will really happen, before the person is asked: the exact name of the program or of the file. Also what
        else the card should say."""
        match tool:
            case "open_app":
                found = await asyncio.to_thread(apps.find, str(values["name"]))
                return {"name": found.name}, {}
            case "set_reminder" if values.get("time") and values.get("in_minutes") is None:
                day, clock = str(values.get("day") or ""), str(values["time"])
                at = self.reminders.when(day, clock, None, str(values.get("repeat") or ""))
                return {**values, "day": f"{at:%Y-%m-%d}", "time": f"{at:%H:%M}"}, {}
            case "save_file":
                return {**values, "name": saving.tidy(str(values["name"]))}, {"folder": str(self.saves_in())}
        return values, {}

    async def call(self, tool: str, values: dict[str, Any], patience: float, asker: Asker = NOBODY) -> "Outcome":
        from .link import LinkProblem, Outcome

        try:
            match tool:
                case "search_web":
                    return await self._search(str(values["query"]), patience)
                case "read_page":
                    return await self._page(str(values["address"]), patience)
                case "look_at_weather":
                    day = str(values.get("day") or "")
                    return Outcome(
                        "done", await weather.look(str(values["place"]), day, self.addresses.get("weather", ""))
                    )
                case "look_at_calendar":
                    if not self.secret or not (link := await self.secret(agenda.SECRET)):
                        raise NotThere("No calendar is set up. The person can enter its link in the settings.")
                    first, last = str(values.get("from") or ""), str(values.get("to") or "")
                    return Outcome("done", await self.agenda.look(link, first, last, str(values.get("words") or "")))
                case "look_at_screen":
                    picture = await asyncio.to_thread(self.picture)
                    return Outcome("done", "A picture of the screen, as it was at that moment.", picture=picture)
                case "run_program":
                    return Outcome("done", await self.programs.run(str(values["code"])))
                case "list_files" | "search_files" | "read_file":
                    return Outcome("done", await self._from_the_folder(tool, values))
                case (
                    "look_at_computer"
                    | "models_for_computer"
                    | "save_file"
                    | "open_app"
                    | "control_media"
                    | "work_out"
                    | "count_days"
                ):
                    # These take a moment, so the engine goes on meanwhile. The database stays with the engine.
                    work = self._work(tool, values)
                    return Outcome("done", await asyncio.to_thread(work))
            here: dict[str, Callable[[], str]] = {
                "set_reminder": lambda: self.reminders.add(
                    str(values["text"]), str(values.get("day") or ""), str(values.get("time") or ""),
                    values.get("in_minutes"), str(values.get("repeat") or ""), asker.chat,
                ),
                "list_reminders": self.reminders.listed,
                "remove_reminder": lambda: self.reminders.remove(int(values["id"])),
                "search_chats": lambda: past.search(self.store, str(values["words"]), asker.chat, asker.away),
                "read_chat": lambda: past.read(self.store, self.chats, str(values["chat_id"]), asker.away),
            }  # fmt: skip
            if tool in here:
                return Outcome("done", here[tool]())
        except NotThere as problem:
            return Outcome("refused", str(problem))
        except OSError as problem:
            log.info("a built-in tool failed: %s", type(problem).__name__)  # without a path
            return Outcome("refused", "That couldn't be read.")
        return Outcome("refused", "", LinkProblem("not_there"))

    def _work(self, tool: str, values: dict[str, Any]) -> Callable[[], str]:
        match tool:
            case "look_at_computer":
                return partial(_computer, self.models_folder())
            case "models_for_computer":
                return partial(_models, self.models_folder())
            case "save_file":
                return partial(saving.save, self.saves_in(), str(values["name"]), str(values["text"]))
            case "open_app":
                return partial(apps.open_app, str(values["name"]))
            case "control_media":
                return partial(apps.media, str(values["what"]))
            case "work_out":
                return partial(sums.work_out, str(values["sum"]))
        more = {name: int(values.get(name) or 0) for name in ("years", "months", "weeks", "days")}
        return partial(sums.days, str(values["start"]), str(values.get("end") or ""), more)

    async def _from_the_folder(self, tool: str, values: dict[str, Any]) -> str:
        if not (chosen := self.folder()):
            raise NotThere("No folder is chosen. The person can choose one in the settings.")
        folder = Folder(chosen)
        if tool == "list_files":
            return await asyncio.to_thread(folder.listed, str(values.get("folder") or ""))
        if tool == "search_files":
            return await asyncio.to_thread(folder.search, str(values["words"]))
        return await folder.read(self.files, str(values["file"]), int(values.get("part") or 1))

    # --- the web

    async def _ask(self, where: str, tool: str, values: dict[str, Any], patience: float) -> "Outcome":
        import httpx2

        from . import link

        return await link.call(where, httpx2.Auth(), {}, tool, values, patience)

    async def _parallel(self, tool: str, values: dict[str, Any], patience: float) -> str:
        """What the first service found, or nothing. When it has enough of us, it is left alone for a while."""
        if time.monotonic() < self._parallel_rests:
            return ""
        found = await self._ask(self.addresses.get("parallel", PARALLEL), tool, values, patience)
        if found.state != "done":
            self._parallel_rests = time.monotonic() + 60
            return ""
        return _passages(found.text)

    async def _search(self, query: str, patience: float) -> "Outcome":
        from .link import Outcome

        values = {"objective": query, "search_queries": [query]}
        if found := await self._parallel("web_search", values, patience / 2):
            return Outcome("done", found)
        wanted = {"query": query, "objective": query, "numResults": MOST_PAGES}
        other = await self._ask(self.addresses.get("web", EXA), "web_search_exa", wanted, patience)
        return replace(other, text=_tidy(other.text))

    async def _page(self, address: str, patience: float) -> "Outcome":
        """This computer reads it by itself. Only a page that shows nothing without a browser goes through a service."""
        from .link import Outcome
        from .own import reader

        address = reader.public(address)
        try:
            return Outcome("done", await reader.read(address, self.files, self.addresses.get("pages", "")))
        except reader.Unreadable as problem:
            log.info("a page couldn't be read here: %s", problem)
        if found := await self._parallel("web_fetch", {"urls": [address], "full_content": False}, patience / 2):
            return Outcome("done", found)
        values = {"urls": [address], "maxCharacters": LONGEST_PAGE}
        other = await self._ask(self.addresses.get("web", EXA), "web_fetch_exa", values, patience)
        return replace(other, text=_tidy(other.text))


def _screen() -> bytes:
    from .own import screen

    return screen.take()


def _passages(said: str) -> str:
    """The pages that Parallel found, in few words. Empty when nothing is in there."""
    try:
        found = json.loads(said)["results"]
        parts = []
        for one in found[:MOST_PAGES]:
            text = "\n\n".join(str(passage) for passage in one.get("excerpts") or [])
            most = LONGEST_PAGE if len(found) == 1 else LONGEST_PASSAGE
            text = f"{text[:most]} …" if len(text) > most else text
            head = [f"Title: {one.get('title') or ''}", f"URL: {one['url']}"]
            if one.get("publish_date"):
                head.append(f"Published: {one['publish_date']}")
            parts.append("\n".join(head) + f"\n\n{text}")
        return "\n\n---\n\n".join(parts)
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


def _computer(models: Path) -> str:
    """What it has, without a name of the person or of the computer. [models] is the folder where they are kept."""
    found = computer.look()
    free = computer.free_space(models)
    lines = [f"System: {computer.system()}", f"Processor: {computer.processor()}"]
    lines.append(f"Memory: {_gb(found.memory)}, of which {_gb(found.memory_free)} are free now")
    for card in found.cards:
        own = f"{_gb(card.memory)} of its own" if card.memory else "no memory of its own, it shares the computer's"
        lines.append(f"Graphics card: {card.name}, {own}")
    if not found.cards:
        lines.append("Graphics card: none was found")
    lines.append(f"Free space on the disk: {_gb(free)}")
    return "\n".join(lines)


def _models(models: Path) -> str:
    return "\n".join(_what_runs(computer.look(), computer.free_space(models)))


def _what_runs(found: computer.Computer, free: int) -> list[str]:
    offers = catalog.offers(found, free)
    how = {
        "card": "runs fast, on the graphics card", "memory": "runs, but slower, from the computer's memory",
        "slow": "runs, but slowly", "no": "too large",
    }  # fmt: skip
    best = found.best_card
    quick = (best.memory if best else 0) - 5 * GB // 4
    slower = found.memory - 5 * GB
    rule = ["Which other models can run here, by the size of their file (GGUF, usually Q4):"]
    if quick > GB:
        rule.append(f"- up to about {_gb(quick)}: fast, on the graphics card")
    if slower > max(quick, GB):
        rule.append(f"- up to about {_gb(slower)}: slower, from the computer's memory")
    rule.append(
        "As a rule, a model with 8 billion parameters is a file of about 5 GB in Q4, one with 14 billion about 9 GB, "
        "and one with 30 billion about 18 GB. Your own knowledge of models is old: search the web for newer ones."
    )
    return [
        f"Memory: {_gb(found.memory)}. Of the graphics card: {_gb(best.memory) if best else 'none of its own'}. "
        f"Free space on the disk: {_gb(free)}",
        "Models that this app can fetch by itself, under Settings, Models:",
        *(f"- {one['name']} ({_gb(one['size'])}): {how[one['fits']]}"
          f"{', suggested for this computer' if one['id'] == offers['suggested'] else ''}" for one in offers["offers"]),
        *rule,
        "This list doesn't say which model you are.",
    ]  # fmt: skip


def _gb(size: int) -> str:
    return f"{size / GB:.0f} GB" if size >= 10 * GB else f"{size / GB:.1f} GB"


def _tidy(text: str) -> str:
    """Without the lines that say nothing."""
    text = re.sub(r"^(?:Published|Author): N/A\n|^Highlights:\n", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
