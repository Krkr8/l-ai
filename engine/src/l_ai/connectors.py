"""The connectors of the person: where they are, what they can do, and what the person allowed."""

import asyncio
import contextlib
import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit, urlunsplit

from . import toolbox
from .builtin import CALENDAR, FILES, IDS, NOBODY, PROGRAMS, SAVE, SCHEME, WEB, Asker
from .chats import NotFound
from .hub import Hub
from .models.base import is_this_computer
from .outcomes import LinkProblem, Outcome, loaded
from .store import Store, new_id
from .toolbox import BUILT_IN, Usable
from .vault import Vault
from .words import plain

if TYPE_CHECKING:  # loading these takes a moment, so it happens when a connector is used
    from .builtin import BuiltIn
    from .link import Found
    from .signing import Signing, Where

log = logging.getLogger(__name__)

FRESH = 60  # seconds a list of tools is believed
LOOKUP, CHANGE = 60.0, 120.0  # seconds to wait for an answer
# The public page about L-Ai as a client, for places that read it there instead of having L-Ai register. It is made
# from docs/client.json, and comes along with the page for phones.
DESCRIPTION = "https://krkr8.github.io/l-ai/client.json"
SIGN_IN_PROBLEMS = ("sign_in", "sign_in_ended", "more_access")


class CantConnect(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


class Connectors:
    def __init__(self, store: Store, hub: Hub, vault: Vault, open_page: Callable[[str], object]) -> None:
        """[open_page] shows an address in the browser of the person."""
        self.store = store
        self.hub = hub
        self.vault = vault
        self.open_page = open_page
        self.port = 8750
        self.own: BuiltIn | None = None  # the tools that L-Ai brings along
        self._signing: Signing | None = None
        self._challenges: dict[str, Any] = {}  # what a server wants to have allowed
        self._looking: dict[str, asyncio.Lock] = {}
        self._work: set[asyncio.Task[Any]] = set()
        vault.clear()

    # --- what there is

    def all(self) -> list[dict[str, Any]]:
        counts = {
            row["connector"]: row
            for row in self.store.all(
                "SELECT connector, count(*) AS tools, sum(changes) AS changes, "
                "sum(confirmed IS NOT print) AS unseen, group_concat(name, ' ') AS names "
                "FROM tools WHERE NOT gone GROUP BY connector"
            )
        }
        return [
            _brief(row, counts.get(row["id"]))
            | ({"instead": self.own_search()} if row["id"] == WEB else {})
            | (self.own.more_about(row["id"]) if self.own and is_built_in(row) else {})
            for row in self.store.all("SELECT * FROM connectors ORDER BY created_at")
        ]

    def row(self, id: str) -> sqlite3.Row:
        row = self.store.one("SELECT * FROM connectors WHERE id = ?", id)
        if row is None:
            raise NotFound(id)
        return row

    def get(self, id: str) -> dict[str, Any]:
        """One connector with all its tools."""
        self.row(id)
        brief = next(one for one in self.all() if one["id"] == id)
        tools = self.store.all("SELECT * FROM tools WHERE connector = ? AND NOT gone ORDER BY position", id)
        return {**brief, "tools": [_tool(row) for row in tools]}

    def tell(self) -> None:
        self.hub.tell("connectors", connectors=self.all())

    def _set(self, id: str, **values: Any) -> None:
        names = ", ".join(f"{name} = ?" for name in values)
        self.store.run(f"UPDATE connectors SET {names} WHERE id = ?", *values.values(), id)

    # --- adding and changing

    async def add(
        self, address: str, name: str, client_id: str | None = None, secret: str | None = None, token: str | None = None
    ) -> dict[str, Any]:
        """Asks the address what it is. Nothing is kept when it isn't a connector."""
        address = tidy(address)
        name = self._free_name(name)
        id = new_id()
        if token or secret:
            await self.vault.ready()
        self.store.run(
            "INSERT INTO connectors (id, name, address, client_id, token, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            id, name, address, client_id, bool(token), time.time(),
        )  # fmt: skip
        try:
            if token:
                await self.vault.keep(f"connector:{id}:token", token)
            if secret:
                await self.vault.keep(f"connector:{id}:secret", secret)
            problem = await self.look(id, quiet=True)
            if problem and problem.code == "not_there" and urlsplit(address).path in ("", "/"):
                self._set(id, address=address.rstrip("/") + "/mcp")  # where most of them are
                problem = await self.look(id, quiet=True)
            if problem and (problem.code != "sign_in" or token):
                raise CantConnect("wrong_token" if problem.code in SIGN_IN_PROBLEMS else problem.code, problem.detail)
        except BaseException:
            self._delete(id)
            raise
        self.tell()
        return self.get(id)

    def _free_name(self, name: str, but: str = "") -> str:
        name = " ".join(name.split())
        if not name or len(name) > 40:
            raise CantConnect("not_understood")
        if self.store.one(
            "SELECT 1 FROM connectors WHERE name = ? COLLATE NOCASE AND id != ? AND " + THEIRS, name, but
        ):
            raise CantConnect("name_taken")
        return name

    async def change(self, id: str, values: dict[str, Any]) -> None:
        row = self.row(id)
        new: dict[str, Any] = {}
        if "folder" in values:
            new |= self._folder(id, values["folder"])
        if "link" in values:
            new |= await self._calendar(id, values["link"])
        if is_built_in(row) and values.keys() & {"name", "token"}:
            raise CantConnect("not_understood")
        if values.get("on") and not new and (missing := self._missing(id, json.loads(row["server"]))):
            raise CantConnect(missing)
        if token := values.get("token"):
            if not isinstance(token, str) or not row["token"]:
                raise CantConnect("not_understood")
            await self.vault.keep(f"connector:{id}:token", token)
            if problem := await self.look(id):
                raise CantConnect("wrong_token" if problem.code in SIGN_IN_PROBLEMS else problem.code, problem.detail)
            new["problem"] = None
        if "name" in values:
            new["name"] = self._free_name(str(values["name"]), id)
        for name, column in (("on", "enabled"), ("local_only", "local_only"), ("only_asked", "only_asked")):
            if name in values:
                if not isinstance(values[name], bool):
                    raise CantConnect("not_understood")
                new[column] = values[name]
        if not new:
            raise CantConnect("not_understood")
        self._set(id, **new)
        if new.get("local_only"):
            self._keep_here(id)
        if new.get("enabled") and not row["enabled"]:
            self.look_soon([id])
        self.tell()

    def _folder(self, id: str, folder: Any) -> dict[str, Any]:
        """The folder that a model may look into. None: no longer any."""
        if id not in (FILES, SAVE) or not (folder is None or isinstance(folder, str)):
            raise CantConnect("not_understood")
        if folder is None:
            return {"server": "{}"} if id == SAVE else {"server": "{}", "enabled": 0}
        if not Path(folder).is_absolute() or not Path(folder).is_dir():
            raise CantConnect("no_folder")
        return {"server": json.dumps({"folder": folder})} | ({"enabled": 1} if id == FILES else {})

    async def _calendar(self, id: str, link: Any) -> dict[str, Any]:
        """The private link of a calendar. It is tried before it is kept, and it lies with the keys. None: forget it."""
        from .own import agenda

        if id != CALENDAR or not (link is None or isinstance(link, str)) or not self.own:
            raise CantConnect("not_understood")
        self.own.agenda.forget()
        if link is None:
            self.vault.forget(agenda.SECRET)
            return {"server": "{}", "enabled": 0}
        try:
            link = agenda.tidy(link)
            await self.own.agenda.fetch(link, fresh=True)
        except agenda.BadLink as problem:
            raise CantConnect(problem.code) from problem
        await self.vault.keep(agenda.SECRET, link)
        return {"server": json.dumps({"host": urlsplit(link).hostname}), "enabled": 1}

    def _missing(self, id: str, about: dict[str, Any]) -> str:
        """What a tool of L-Ai's own needs before it can be switched on, as a word for the page."""
        if id == FILES and not about.get("folder"):
            return "no_folder"
        if id == CALENDAR and not about.get("host"):
            return "no_calendar"
        return "no_programs" if id == PROGRAMS and not (self.own and self.own.programs.ready()) else ""

    def fetch(self, id: str) -> None:
        """What the small programs run in. They are switched on once it is there."""
        if id != PROGRAMS or not self.own:
            raise CantConnect("not_understood")

        def there() -> None:
            self._set(id, enabled=1)
            self.tell()

        self.own.programs.fetch(there)

    async def remove(self, id: str) -> None:
        row = self.row(id)
        if is_built_in(row):
            raise CantConnect("not_understood")
        if row["local_only"]:
            self._keep_here(id)
        if row["signed"]:
            with contextlib.suppress(Exception):
                await (await self._sign()).forget(id)
        self._delete(id)
        self.tell()

    def _keep_here(self, id: str) -> None:
        """Nothing it ever said may reach a cloud from now on, whatever becomes of the connector."""
        with self.store.together():
            self.store.run(
                "DELETE FROM summaries WHERE until IN (SELECT id FROM messages WHERE chat IN "
                "(SELECT chat FROM messages WHERE id IN (SELECT message FROM turns WHERE connector = ? "
                "UNION SELECT message FROM actions WHERE connector = ?)))", id, id,
            )  # fmt: skip
            self.store.run("UPDATE turns SET private = 1 WHERE connector = ?", id)
            self.store.run("UPDATE actions SET private = 1 WHERE connector = ?", id)

    def _delete(self, id: str) -> None:
        self.vault.forget(f"connector:{id}:token")
        self.vault.forget(f"connector:{id}:secret")
        self._challenges.pop(id, None)
        self.store.run("DELETE FROM connectors WHERE id = ?", id)

    # --- tools

    async def look(self, id: str, quiet: bool = False) -> LinkProblem | None:
        """Asks for the tools again. What changed has to be confirmed again."""
        async with self._looking.setdefault(id, asyncio.Lock()):
            row = self.row(id)
            if is_built_in(row):
                return None
            await loaded()
            from .link import look

            try:
                found = await look(row["address"], await self._auth(row))
                self._take(id, found)
                return None
            except LinkProblem as problem:
                self.failed(id, problem, quiet)
                return problem
            finally:
                if not quiet:
                    self.tell()

    def _take(self, id: str, found: "Found") -> None:
        with self.store.together():
            if not self.store.one("SELECT 1 FROM connectors WHERE id = ?", id):
                return  # removed while it was asked
            self._set(id, server=json.dumps(found.server), problem=None, looked_at=time.time())
            self._challenges.pop(id, None)
            self.store.run("UPDATE tools SET gone = 1 WHERE connector = ?", id)
            for position, tool in enumerate(found.tools):
                print = toolbox.print_of(tool.name, tool.title, tool.description, tool.inputs, tool.claims)
                self.store.run(
                    "INSERT INTO tools (connector, name, position, title, description, inputs, claims, print, changes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (connector, name) DO UPDATE SET "
                    "position = excluded.position, title = excluded.title, description = excluded.description, "
                    "inputs = excluded.inputs, claims = excluded.claims, print = excluded.print, gone = 0, "
                    # A tool that was one for looking things up and now sounds like changes is sorted there.
                    "changes = CASE WHEN print = excluded.print THEN changes ELSE max(changes, excluded.changes) END",
                    id, tool.name, position, tool.title, tool.description, json.dumps(tool.inputs),
                    json.dumps(tool.claims), print, toolbox.seems_to_change(tool.name, tool.claims),
                )  # fmt: skip
            self.store.run("DELETE FROM tools WHERE connector = ? AND gone AND confirmed IS NULL", id)
            row = self.row(id)
            if row["confirmed_at"] is None and _is_mail(row, " ".join(tool.name for tool in found.tools)):
                self._set(id, local_only=1)  # the person can still say otherwise when they look at the tools

    def failed(self, id: str, problem: "LinkProblem", quiet: bool = False) -> None:
        log.info("connector %s: %s", id, problem.code)  # without its address or what it said
        if problem.challenge is not None:
            self._challenges[id] = problem.challenge
        self._set(id, problem=problem.code)
        if not quiet:
            self.tell()

    def look_soon(self, ids: list[str]) -> None:
        for id in ids:
            task = asyncio.create_task(self._look_quietly(id))
            self._work.add(task)
            task.add_done_callback(self._work.discard)

    async def _look_quietly(self, id: str) -> None:
        with contextlib.suppress(NotFound):
            await self.look(id)

    def confirm(self, id: str, wanted: dict[str, Any], local_only: bool | None = None) -> None:
        """The person looked through the tools. Only what they saw is agreed to, so each comes with its print."""
        if self.row(id)["confirmed_at"] is None and not self.store.one("SELECT 1 FROM tools WHERE connector = ?", id):
            raise CantConnect("no_tools")  # nobody asked it yet, or it has none: then there is nothing to agree to
        with self.store.together():
            for name, about in wanted.items():
                if not isinstance(about, dict):
                    raise CantConnect("not_understood")
                self.store.run(
                    "UPDATE tools SET confirmed = print, changes = ?, enabled = ? "
                    "WHERE connector = ? AND name = ? AND print = ?",
                    bool(about.get("changes", True)), bool(about.get("on", True)), id, name, str(about.get("print")),
                )  # fmt: skip
            self.store.run("UPDATE connectors SET confirmed_at = ifnull(confirmed_at, ?) WHERE id = ?", time.time(), id)
            if local_only is not None:
                self._set(id, local_only=local_only)
                if local_only:
                    self._keep_here(id)
        self.tell()

    def usable(self, allowed: list[str] | None, away: bool) -> list[Usable]:
        """The tools a model may get. [allowed] is what the project chose, [away] whether the model is a cloud."""
        rows = self.store.all(
            "SELECT tools.*, connectors.name AS connector_name, local_only, only_asked FROM tools "
            "JOIN connectors ON connectors.id = connector WHERE " + USABLE + " ORDER BY created_at, position"
        )
        found = [
            _usable(row)
            for row in rows
            if (allowed is None or row["connector"] in allowed) and not (away and row["local_only"])
        ]
        return [one for one in found if one.connector != WEB] if self.own_search() else found

    def own_search(self) -> str:
        """The search that the person added. Then that one is used, or none when it is off, and not the built-in one."""
        names = (row["name"] for row in self.store.all("SELECT name FROM connectors WHERE " + THEIRS))
        return next((name for name in names if is_the_web(name)), "")

    def find_usable(self, id: str, tool: str) -> Usable | None:
        row = self.store.one(
            "SELECT tools.*, connectors.name AS connector_name, local_only, only_asked FROM tools "
            "JOIN connectors ON connectors.id = connector WHERE " + USABLE + " AND connector = ? AND tools.name = ?",
            id, tool,
        )  # fmt: skip
        return _usable(row) if row else None

    def why_not(self, id: str, tool: str | None = None) -> str:
        """Why a connector, or one of its tools, can't be used, as a word for the page."""
        row = self.store.one("SELECT * FROM connectors WHERE id = ?", id)
        if row is None:
            return "removed"
        if not row["enabled"]:
            return "switched_off"
        known = self.store.one("SELECT * FROM tools WHERE connector = ? AND name = ?", id, tool)
        if known and not known["enabled"] and not known["gone"] and known["confirmed"] == known["print"]:
            return "tool_off"
        return "tool_changed"

    def switched_off(self, allowed: list[str] | None) -> list[str]:
        """The names of the connectors that the person has turned off for now."""
        return [name for _, name in self.turned_off(allowed)]

    def turned_off(self, allowed: list[str] | None) -> list[tuple[str, str]]:
        """Not the tools that L-Ai brings along: nobody asks for those by their name."""
        rows = self.store.all(
            "SELECT id, name FROM connectors WHERE NOT enabled AND " + THEIRS + " ORDER BY created_at"
        )
        return [(row["id"], row["name"]) for row in rows if allowed is None or row["id"] in allowed]

    def theirs(self) -> bool:
        """Whether the person has added any connector."""
        return self.store.one("SELECT 1 FROM connectors WHERE " + THEIRS) is not None

    def left_out(self, allowed: list[str] | None) -> list[tuple[str, str]]:
        """Those that work, but that the project of the chat doesn't use."""
        if allowed is None:
            return []
        rows = self.store.all("SELECT id, name FROM connectors WHERE enabled AND " + THEIRS + " ORDER BY created_at")
        return [(row["id"], row["name"]) for row in rows if row["id"] not in allowed]

    def with_days(self) -> set[str]:
        """The connectors that hold what is due or planned, as far as their tools tell: a task list, a calendar."""
        rows = self.store.all(
            "SELECT connector, tools.name AS name, inputs FROM tools JOIN connectors ON connectors.id = connector "
            f"WHERE NOT gone AND ({THEIRS} OR (connector = ? AND connectors.enabled))", CALENDAR,
        )  # fmt: skip
        found = {row["connector"] for row in rows if _speaks_of_days(row["name"], *_names(row["inputs"]))}
        # After a restore nobody has asked for the tools yet. Its name and what was done with it say something too.
        for row in self.store.all("SELECT id, name FROM connectors WHERE id NOT IN (SELECT connector FROM tools)"):
            used = self.store.all("SELECT DISTINCT tool, input FROM actions WHERE connector = ? LIMIT 200", row["id"])
            words = [word for one in used for word in (one["tool"], *json.loads(one["input"]))]
            if not used or _speaks_of_days(row["name"], *words):
                found.add(row["id"])  # also when nobody knows what it is
        return found

    def waiting(self, allowed: list[str] | None) -> list[tuple[str, str]]:
        """The ids and names of those that are on, but do nothing until the person has looked at their tools."""
        rows = self.store.all(
            f"SELECT id, name FROM connectors WHERE enabled AND {THEIRS} AND (confirmed_at IS NULL OR EXISTS "
            "(SELECT 1 FROM tools WHERE connector = connectors.id AND NOT gone AND confirmed IS NOT print)) "
            "AND NOT EXISTS (SELECT 1 FROM tools JOIN connectors AS its ON its.id = connector "
            "WHERE connector = connectors.id AND NOT gone AND its.confirmed_at IS NOT NULL AND confirmed = print) "
            "ORDER BY created_at"
        )
        return [(row["id"], row["name"]) for row in rows if allowed is None or row["id"] in allowed]

    def names(self, ids: set[str]) -> list[str]:
        rows = self.store.all("SELECT id, name FROM connectors ORDER BY created_at")
        return [row["name"] for row in rows if row["id"] in ids]

    def private(self) -> set[str]:
        """The connectors whose words stay with the models on this computer."""
        return {row["id"] for row in self.store.all("SELECT id FROM connectors WHERE local_only")}

    def kept_from_clouds(self, allowed: list[str] | None) -> set[str]:
        """Those that work, but only with the models on this computer."""
        there = {one.connector for one in self.usable(allowed, False)}
        return there - {one.connector for one in self.usable(allowed, True)}

    def old(self, ids: set[str]) -> list[str]:
        """Those whose tools weren't asked for in a while."""
        return [
            row["id"]
            for row in self.store.all("SELECT id, looked_at FROM connectors WHERE " + THEIRS)
            if row["id"] in ids and (row["looked_at"] or 0) < time.time() - FRESH
        ]

    # --- signing in

    async def _sign(self) -> "Signing":
        await loaded(f"{__package__}.signing")
        from .signing import Signing

        if self._signing is None:
            # It names the way back to the usual port. With another one, that would lead to a different program.
            description = DESCRIPTION if self.port == 8750 else ""
            self._signing = Signing(self.store, self.vault, self.port, description, self._where)
        return self._signing

    def _where(self, id: str) -> "Where | None":
        from .signing import Where

        row = self.store.one("SELECT * FROM connectors WHERE id = ?", id)
        return Where(row["address"], row["client_id"], row["issuer"]) if row else None

    async def _auth(self, row: sqlite3.Row) -> Any:
        return await (await self._sign()).auth(row["id"], bool(row["token"]))

    async def sign_in(self, id: str, client_id: str | None = None, secret: str | None = None) -> str:
        """Opens the browser where the person signs in. Gives the address too, in case nothing opened."""
        from .signing import SignInProblem

        if is_built_in(self.row(id)):
            raise CantConnect("not_understood")
        await self.vault.ready()  # better to ask about the keyring now than after the sign-in
        if client_id:
            self._set(id, client_id=client_id, issuer=None)
            if secret:
                await self.vault.keep(f"connector:{id}:secret", secret)
        try:
            address = await (await self._sign()).begin(id, self._challenges.get(id))
        except SignInProblem as problem:
            raise CantConnect(problem.code, problem.detail) from problem
        self.open_page(address)
        self.tell()
        return address

    async def signed_in(self, address: str) -> str:
        """The browser came back. Says the name of the connector."""
        from .signing import SignInProblem

        try:
            id = await (await self._sign()).finish(address)
        except SignInProblem as problem:
            raise CantConnect(problem.code, problem.detail) from problem
        row = self.store.one("SELECT * FROM connectors WHERE id = ?", id)
        if row is None:  # removed in the meantime
            raise CantConnect("too_late")
        self._challenges.pop(id, None)
        self._set(id, signed=1, problem=None)
        await self.look(id)
        return str(row["name"])

    async def sign_out(self, id: str) -> None:
        self.row(id)
        await (await self._sign()).forget(id)
        self._set(id, signed=0, problem="sign_in")
        self.tell()

    # --- using them

    async def call(self, usable: Usable, values: dict[str, Any], asker: Asker = NOBODY) -> Outcome:
        """Sends exactly these values, once."""
        row = self.row(usable.connector)
        if is_built_in(row):
            assert self.own
            outcome = await self.own.call(usable.name, values, LOOKUP, asker)
            self._set(usable.connector, used_at=time.time())
            self.tell()
            return outcome
        await loaded()
        from .link import call

        row = self.row(usable.connector)  # it can have been removed meanwhile
        server = json.loads(row["server"])
        patience = CHANGE if usable.changes else LOOKUP
        outcome = await call(row["address"], await self._auth(row), server, usable.name, values, patience)
        if usable.changes and outcome.state == "refused" and outcome.problem is None:
            # It says that something went wrong, but it can have gone wrong after the change.
            outcome = Outcome("unsure", outcome.text, LinkProblem("said_error"))
        if outcome.problem and outcome.problem.code in (*SIGN_IN_PROBLEMS, "unreachable"):
            self.failed(usable.connector, outcome.problem)
        else:
            self._set(usable.connector, used_at=time.time(), problem=None)
            self.tell()
        return outcome

    async def end(self) -> None:
        for task in self._work:
            task.cancel()


# What the person agreed to, exactly as it was then.
WITH_DAYS = re.compile(
    r"\b(?:tasks?|to ?dos?|calendars?|events?|appointments?|reminders?|due|deadlines?|agenda|schedule)\b|"
    r"(?:Tasks?|Todos?|Calendar|Events?|Reminders?|Due)(?=[A-Z ]|$)"
)


def _speaks_of_days(*names: str) -> bool:
    return WITH_DAYS.search(" ".join(names).replace("_", " ").replace("-", " ")) is not None


def _names(inputs: str) -> list[str]:
    about = json.loads(inputs).get("properties")
    return list(about) if isinstance(about, dict) else []


NAMES_OF_THE_WEB = {"web", "search", "internet", "browser", "google", "exa", "الويب"}
THEIRS = f"address NOT LIKE '{SCHEME}%'"  # the connectors that the person added
USABLE = "connectors.enabled AND confirmed_at IS NOT NULL AND tools.enabled AND NOT gone AND confirmed = print"


def is_the_web(name: str) -> bool:
    """Whether a connector with this name searches there."""
    return not NAMES_OF_THE_WEB.isdisjoint(re.findall(r"[^\W_]+", plain(name)))


def is_built_in(row: sqlite3.Row) -> bool:
    return str(row["address"]).startswith(SCHEME)


def tidy(address: str) -> str:
    """An address as we use it. Only safe ones: others on the way could read what is sent, and change the answers."""
    address = address.strip()
    if "://" not in address:
        address = ("http://" if re.match(r"(localhost|127\.|\[::1\])", address) else "https://") + address
    try:
        parts = urlsplit(address)
        host, _ = parts.hostname, parts.port
    except ValueError as error:
        raise CantConnect("no_address") from error
    if parts.scheme not in ("http", "https") or not host or parts.username or re.search(r"[\s\\]", address):
        raise CantConnect("no_address")
    if parts.scheme == "http" and not is_this_computer(address):
        raise CantConnect("not_safe")
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, parts.query, ""))


def _brief(row: sqlite3.Row, counts: sqlite3.Row | None) -> dict[str, Any]:
    server = json.loads(row["server"])
    unseen = counts["unseen"] if counts else 0
    if row["problem"]:
        state = "sign_in" if row["problem"] in SIGN_IN_PROBLEMS else "problem"
    elif row["confirmed_at"] is None or unseen:
        state = "unseen"  # tools the person hasn't looked at yet
    else:
        state = "ready"
    return {
        "id": row["id"],
        "name": row["name"],
        "address": row["address"],
        "on": bool(row["enabled"]),
        "local_only": bool(row["local_only"]),
        "only_asked": bool(row["only_asked"]),
        "state": state,
        "problem": row["problem"],
        "confirmed": row["confirmed_at"] is not None,
        "signed": "token" if row["token"] else "yes" if row["signed"] else "no",
        "own_id": bool(row["client_id"]),
        "server": server.get("title") or server.get("name") or "",
        "built_in": row["id"].removeprefix(BUILT_IN) if row["id"] in IDS else None,
        "mail": _is_mail(row, counts["names"] if counts else ""),
        "count": counts["tools"] if counts else 0,
        "changing": counts["changes"] if counts else 0,
        "unseen": unseen,
        "created": row["created_at"],
        "used": row["used_at"],
    }


def _is_mail(row: sqlite3.Row, tools: str) -> bool:
    """Whether a connector looks like one for mail."""
    server = json.loads(row["server"]).get("name", "")
    return bool(toolbox.MAIL.search(f"{row['name']} {row['address']} {server} {tools}"))


def _tool(row: sqlite3.Row) -> dict[str, Any]:
    claims = json.loads(row["claims"])
    return {
        "name": row["name"],
        "title": row["title"],
        "description": row["description"],
        "inputs": json.loads(row["inputs"]),
        "print": row["print"],
        "changes": bool(row["changes"]),
        "on": bool(row["enabled"]),
        "state": "new" if row["confirmed"] is None else "ok" if row["confirmed"] == row["print"] else "changed",
        # It says that it only reads, but its name says otherwise.
        "doubtful": claims.get("readOnlyHint") is True and toolbox.seems_to_change(row["name"], claims),
    }


def _usable(row: sqlite3.Row) -> Usable:
    return Usable(
        row["connector"], row["connector_name"], row["name"], row["title"], row["description"],
        json.loads(row["inputs"]), row["print"], bool(row["changes"]), bool(row["local_only"]), bool(row["only_asked"]),
    )  # fmt: skip
