"""The tools that L-Ai brings along: the web, one folder of the person, and what this computer has.

They stand among the connectors, with the same switches, the same cards and the same list of what was looked up. Only
their work is done here and not by a server. All of them only look, and none can change anything.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from . import catalog, computer, toolbox
from .computer import GB
from .folder import Folder, NotThere
from .store import Store

if TYPE_CHECKING:
    from .files import Files
    from .link import Outcome

log = logging.getLogger(__name__)

SCHEME = "l-ai:"  # stands where a connector has its address
WEB, FILES, COMPUTER = "l-ai-web", "l-ai-files", "l-ai-computer"
IDS = (WEB, FILES, COMPUTER)
ONLY_HERE = (FILES, COMPUTER)  # nothing leaves the computer when these are used
EXA = "https://mcp.exa.ai/mcp"  # a search that is free and wants no account
MOST_PAGES = 5  # in one search
LONGEST_PAGE = 12_000  # letters

_NOTHING: dict[str, Any] = {"type": "object", "properties": {}}


def _inputs(needed: str = "", **values: str) -> dict[str, Any]:
    found = {name: {"type": "integer" if name == "part" else "string", "description": about}
             for name, about in values.items()}  # fmt: skip
    return {"type": "object", "properties": found, **({"required": needed.split()} if needed else {})}


# (name, title, description, inputs) of each tool
TOOLS: dict[str, tuple[tuple[str, str, str, dict[str, Any]], ...]] = {
    WEB: (
        (
            "search_web", "Search the web",
            "Searches the web and gives the best pages with their addresses and the passages that fit. For what "
            "changes with time or what you don't know for sure: news, prices, versions, people, places. Name the pages "
            "that you used, as links.",
            _inputs("query", query="What to look for, in plain words"),
        ),
        (
            "read_page", "Read a web page",
            "Reads one page of the web as text. For an address that the person gave, or one from a search when its "
            "passages aren't enough.",
            _inputs("address", address="The whole address, beginning with https://"),
        ),
    ),
    FILES: (
        (
            "list_files", "Look into the folder",
            "Lists the files and folders in the folder that the person chose for you, or in one of the folders in it.",
            _inputs(folder="A folder in it, as it stands in the list. Leave it out for the whole folder"),
        ),
        (
            "search_files", "Search the files",
            "Finds the files in the person's folder that have some words in their name or their text.",
            _inputs("words", words="One or a few words that stand in the file"),
        ),
        (
            "read_file", "Read a file",
            "Reads one file of the person's folder: texts, tables, code and PDF. Long ones come in parts.",
            _inputs("file", file="The file, as it stands in the list", part="Which part of a long one, from 1 on"),
        ),
    ),
    COMPUTER: (
        (
            "look_at_computer", "Look at this computer",
            "Tells what the person's computer has: its system, processor, memory, graphics card, free space, and which "
            "AI models can run on it. Use it whenever they speak of their PC, its specs or what it can run.",
            _NOTHING,
        ),
    ),
}  # fmt: skip


class BuiltIn:
    def __init__(
        self,
        store: Store,
        files: "Files",
        say: Callable[..., str],
        models_folder: Callable[[], Path],
        exa: str = EXA,
    ) -> None:
        """[say] gives their names in the language of the person, [models_folder] is where models are kept."""
        self.store = store
        self.files = files
        self.say = say
        self.models_folder = models_folder
        self.exa = exa

    def prepare(self) -> None:
        """Puts them among the connectors. What the person switched on or off stays."""
        with self.store.together():
            for place, id in enumerate(IDS, 1):
                on = id != FILES  # those wait for a folder
                self.store.run(
                    "INSERT INTO connectors (id, name, address, enabled, local_only, only_asked, confirmed_at, "
                    "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (id) DO UPDATE SET name = excluded.name",
                    id, self.say(id), SCHEME + id, on, id == FILES, id == WEB, time.time(), place,
                )  # fmt: skip
                self.store.run("UPDATE tools SET gone = 1 WHERE connector = ?", id)
                for position, (name, title, about, inputs) in enumerate(TOOLS[id]):
                    print = toolbox.print_of(name, title, about, inputs)
                    self.store.run(
                        "INSERT INTO tools (connector, name, position, title, description, inputs, claims, print, "
                        "changes, confirmed) VALUES (?, ?, ?, ?, ?, ?, '{}', ?, 0, ?) ON CONFLICT (connector, name) DO "
                        "UPDATE SET position = excluded.position, title = excluded.title, "
                        "description = excluded.description, inputs = excluded.inputs, print = excluded.print, "
                        "confirmed = excluded.print, gone = 0",
                        id, name, position, title, about, json.dumps(inputs), print, print,
                    )  # fmt: skip
                self.store.run("DELETE FROM tools WHERE connector = ? AND gone", id)

    def folder(self) -> Path | None:
        """The one that the person chose for the files."""
        row = self.store.one("SELECT server FROM connectors WHERE id = ?", FILES)
        chosen = json.loads(row["server"]).get("folder") if row else None
        return Path(chosen) if chosen else None

    async def call(self, tool: str, values: dict[str, Any], patience: float) -> "Outcome":
        from .link import LinkProblem, Outcome

        try:
            match tool:
                case "search_web":
                    return await self._search(str(values["query"]), patience)
                case "read_page":
                    return await self._page(str(values["address"]), patience)
                case "look_at_computer":
                    return Outcome("done", await asyncio.to_thread(_computer, self.models_folder()))
            if not (chosen := self.folder()):
                return Outcome("refused", "No folder is chosen. The person can choose one in the settings.")
            folder = Folder(chosen)
            match tool:
                case "list_files":
                    return Outcome("done", await asyncio.to_thread(folder.listed, str(values.get("folder") or "")))
                case "search_files":
                    return Outcome("done", await asyncio.to_thread(folder.search, str(values["words"])))
                case "read_file":
                    text = await folder.read(self.files, str(values["file"]), int(values.get("part") or 1))
                    return Outcome("done", text)
        except NotThere as problem:
            return Outcome("refused", str(problem))
        except OSError as problem:
            log.info("a built-in tool failed: %s", type(problem).__name__)  # without a path
            return Outcome("refused", "That couldn't be read.")
        return Outcome("refused", "", LinkProblem("not_there"))

    # --- the web

    async def _exa(self, tool: str, values: dict[str, Any], patience: float) -> "Outcome":
        import httpx2

        from . import link

        return await link.call(self.exa, httpx2.Auth(), {}, tool, values, patience)

    async def _search(self, query: str, patience: float) -> "Outcome":
        found = await self._exa(
            "web_search_exa", {"query": query, "objective": query, "numResults": MOST_PAGES}, patience
        )
        return replace(found, text=_tidy(found.text))

    async def _page(self, address: str, patience: float) -> "Outcome":
        address = public(address)
        found = await self._exa("web_fetch_exa", {"urls": [address], "maxCharacters": LONGEST_PAGE}, patience)
        return replace(found, text=_tidy(found.text))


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
    lines += [f"Free space on the disk with the models: {_gb(free)}", "", *_what_runs(found, free)]
    return "\n".join(lines)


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
        "Models that this app can fetch by itself, under Settings, Models:",
        *(f"- {one['name']} ({_gb(one['size'])}): {how[one['fits']]}"
          f"{', suggested for this computer' if one['id'] == offers['suggested'] else ''}" for one in offers["offers"]),
        *rule,
    ]  # fmt: skip


def _gb(size: int) -> str:
    return f"{size / GB:.0f} GB" if size >= 10 * GB else f"{size / GB:.1f} GB"


def public(address: str) -> str:
    """An address that anybody could open. The names of the person's own network are nobody's business."""
    address = address.strip()
    if "://" not in address:
        address = f"https://{address}"
    try:
        parts = urlsplit(address)
        host = (parts.hostname or "").rstrip(".").lower()
        port = parts.port
    except ValueError as error:
        raise NotThere("This is no address of a web page.") from error
    private = (".local", ".lan", ".home", ".internal", ".intranet", ".corp", ".ts.net", ".home.arpa", ".localhost")
    if (
        parts.scheme not in ("http", "https")
        or "." not in host
        or not re.search(r"[^\d.]", host)
        or ":" in host
        or host.endswith(private)
        or parts.username
        or parts.password
        or port not in (None, 80, 443)
        or re.search(r"\s", address)
    ):
        raise NotThere("This is no public web page, so it can't be read.")
    return address


def _tidy(text: str) -> str:
    """Without the lines that say nothing."""
    text = re.sub(r"^(?:Published|Author): N/A\n|^Highlights:\n", "", text, flags=re.M)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
