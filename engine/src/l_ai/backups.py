"""Making backups, by hand and every week, and restoring them. What is in the file is in backup.py."""

import asyncio
import contextlib
import errno
import json
import logging
import secrets
import shutil
import time
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

from . import __version__, dates, places
from .backup import SETTINGS, Damaged, Foreign, NoRoom, Plan, check_room, copy_into, read, write
from .builtin import IDS
from .chats import Chats
from .files import Files
from .hub import Hub
from .locked import Broken, WrongPassword, is_locked, unlock
from .mainfile import CantSave, MainFile
from .models import ToolCall, Turn
from .own.reminders import MOST as MOST_REMINDERS
from .own.reminders import following, written
from .projects import CantAdd, Projects
from .prompts import MOST as MOST_PROMPTS
from .settings import Settings
from .sources import Sources
from .store import Store, new_id
from .toolbox import name_for
from .turns import Turns, wrapped
from .vault import NoKeyring, Vault

log = logging.getLogger(__name__)

WEEK = 7 * 24 * 60 * 60
KEEP = {"weekly": 4, "before": 3}  # the newest of each kind stay
NAMES = {"now": "L-Ai backup", "weekly": "L-Ai weekly backup", "before": "L-Ai before restoring"}
UPLOAD_LARGEST = 64_000_000_000  # bytes
UPLOADS_KEPT = 60 * 60  # seconds
SECRET = "backup:password"  # noqa: S105 - only what it is called in the vault
SHORTEST = 8  # letters of a password
LOOKED = ("done", "unsure", "not_sent", "refused")  # how a lookup ended that was really tried


class CantBackUp(Exception):
    """The page has the words for [code]."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


class Backups:
    def __init__(
        self, store: Store, hub: Hub, settings: Settings, chats: Chats, main: MainFile, files: Files,
        projects: Projects, sources: Sources, vault: Vault, data: Path,
    ) -> None:  # fmt: skip
        self.store = store
        self.hub = hub
        self.settings = settings
        self.chats = chats
        self.main = main
        self.files = files
        self.projects = projects
        self.sources = sources
        self.vault = vault
        self.data = data
        self.uploads = data / "restoring"
        self.busy = False
        self._typed: dict[str, str] = {}  # upload: the password that opened it, until it is restored
        shutil.rmtree(self.uploads, ignore_errors=True)  # from before the last start

    def folder(self) -> Path:
        chosen = self.settings["backup_folder"]
        return Path(chosen) if chosen else places.documents() / "L-Ai backups"

    def as_data(self) -> dict[str, Any]:
        return {
            "folder": str(self.folder()),
            "last": self.store.setting("backup_last"),
            "problem": self.store.setting("backup_problem"),
            "busy": self.busy,
            "protected": self.protected,
        }

    def tell(self) -> None:
        self.hub.tell("backup", backup=self.as_data())

    # --- the password

    @property
    def protected(self) -> bool:
        return bool(self.store.setting("backup_protected", False))

    async def protect(self, password: str | None) -> dict[str, Any]:
        """From now on, backups open only with this password. It is kept for those that are made every week."""
        if password is None:
            self.vault.forget(SECRET)
        elif len(password) < SHORTEST:
            raise CantBackUp("password_short")
        else:
            await self.vault.keep(SECRET, password)
        self.store.set("backup_protected", password is not None)
        self.tell()
        return {}

    async def _password(self) -> str | None:
        if not self.protected:
            return None
        password = await self.vault.get(SECRET)
        if password is None:
            raise CantBackUp("password_gone")  # an open backup would be worse than none
        return password

    # --- making one

    async def make(self, kind: str = "now") -> dict[str, Any]:
        """Writes a backup into the folder for backups. Says where it is."""
        folder = self.folder()
        stamp = datetime.now().strftime("%Y-%m-%d %H.%M" if kind != "weekly" else "%Y-%m-%d")
        settings = {name: self.settings[name] for name in SETTINGS}
        password = await self._password()
        self.busy = True
        self.tell()
        try:
            await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
            path = _free(folder, f"{NAMES[kind]} {stamp}", ".zip.age" if password else ".zip")
            await asyncio.to_thread(check_room, folder, await asyncio.to_thread(self._size))
            counts = await asyncio.to_thread(
                write, self.data, path, self.main.text, settings, f"L-Ai {__version__}", password
            )
            if kind != "before":
                self.store.set("backup_last", time.time())
            self.store.set("backup_problem", None)
            await asyncio.to_thread(_tidy, folder, kind)
            return {"path": str(path), "name": path.name, "size": path.stat().st_size, "counts": counts}
        except NoRoom as error:
            raise CantBackUp("no_room") from error
        except OSError as error:
            raise CantBackUp("no_room" if error.errno == errno.ENOSPC else "cant_write", str(error)) from error
        finally:
            self.busy = False
            self.tell()

    def _size(self) -> int:
        """About as much as a backup takes, at most."""
        size = (self.data / "l-ai.db").stat().st_size
        with contextlib.suppress(OSError):
            size += sum(one.stat().st_size for one in self.files.folder.iterdir())
        return size

    async def watch(self) -> None:
        """A backup every week, when that is wanted. A computer that was off makes it soon after it starts."""
        await asyncio.sleep(120)
        while True:
            if self.settings["weekly_backups"] and time.time() - self.store.setting("backup_weekly", 0) > WEEK:
                try:
                    await self.make("weekly")
                    self.store.set("backup_weekly", time.time())
                except CantBackUp as problem:
                    log.warning("the weekly backup failed: %s %s", problem.code, problem.detail)
                    self.store.set("backup_problem", problem.code)
                    self.tell()
                except Exception:
                    log.exception("the weekly backup failed")
            await asyncio.sleep(3600)

    def show(self, path: str) -> None:
        """Only what L-Ai itself saved, in its own folders."""
        wanted = Path(path)
        if wanted.parent not in (self.folder(), places.downloads()) or not wanted.is_file():
            raise CantBackUp("gone")
        places.show(wanted)

    # --- restoring

    async def receive(self, content: AsyncIterator[bytes]) -> str:
        """Keeps a file from the page until the person decided about it. The answer names it from then on."""
        await asyncio.to_thread(self.uploads.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(self._forget_old)
        token = secrets.token_hex(12)
        path = self.upload(token)
        unfinished = path.with_suffix(".part")
        size = 0
        try:
            with unfinished.open("wb") as file:
                async for part in content:
                    size += len(part)
                    if size > UPLOAD_LARGEST:
                        raise CantBackUp("too_big")
                    await asyncio.to_thread(file.write, part)
            unfinished.replace(path)
        except OSError as error:
            raise CantBackUp("no_room" if error.errno == errno.ENOSPC else "cant_write", str(error)) from error
        finally:
            unfinished.unlink(missing_ok=True)
        return token

    async def take(self, content: AsyncIterator[bytes]) -> dict[str, Any]:
        """Takes in a file that may be a backup, and says what is in it, or that it is locked. Nothing is restored
        yet."""
        token = await self.receive(content)
        if not await asyncio.to_thread(is_locked, self.upload(token)):
            return await self._look(token)
        self.upload(token).replace(self._locked(token))
        known = await self.vault.get(SECRET) if self.protected else None
        if known:
            try:
                return await self.open(token, known)
            except CantBackUp as problem:
                if problem.code != "wrong_password":  # it may have another one
                    raise
        return {"token": token, "locked": True}

    async def open(self, token: str, password: str) -> dict[str, Any]:
        """Says what is in a locked file. With a wrong password, the person can try once more."""
        path, locked = self.upload(token), self._locked(token)
        if not locked.is_file():
            raise CantBackUp("gone")

        def unlocked() -> None:
            check_room(self.data, locked.stat().st_size)
            with locked.open("rb") as file, path.open("wb") as out:
                unlock(file, password, out)

        try:
            await asyncio.to_thread(unlocked)
        except WrongPassword as error:
            path.unlink(missing_ok=True)
            raise CantBackUp("wrong_password") from error
        except Broken as error:
            self.forget(token)
            raise CantBackUp("backup_damaged", str(error)) from error
        except NoRoom as error:
            self.forget(token)
            raise CantBackUp("no_room") from error
        except OSError as error:
            self.forget(token)
            raise CantBackUp("no_room" if error.errno == errno.ENOSPC else "cant_write", str(error)) from error
        except BaseException:
            self.forget(token)
            raise
        locked.unlink(missing_ok=True)
        self._typed[token] = password
        return await self._look(token)

    async def _look(self, token: str) -> dict[str, Any]:
        try:
            plan = await asyncio.to_thread(read, self.upload(token))
        except Damaged as error:
            self.forget(token)
            log.info("not restored: %s", error)
            # Where the mistake is helps whoever wrote the file, but not somebody who picked a wrong one.
            raise CantBackUp("backup_damaged", "" if isinstance(error, Foreign) else str(error)) from error
        except OSError as error:
            self.forget(token)
            raise CantBackUp("cant_write", str(error)) from error
        except BaseException:
            self.forget(token)
            raise
        return {"token": token, **plan.about(), "main": self._main_choice(plan)}

    def _main_choice(self, plan: Plan) -> str:
        """none: the backup has no main file. same: as it is here. take: the one here is empty. ask: both differ."""
        if plan.main is None or not plan.main.strip():
            return "none"
        if plan.main.strip() == self.main.text.strip():
            return "same"
        return "take" if self.main.unfilled else "ask"

    def _forget_old(self) -> None:
        for one in [*self.uploads.glob("*.zip"), *self.uploads.glob("*.age")]:
            with contextlib.suppress(OSError):
                if time.time() - one.stat().st_mtime > UPLOADS_KEPT:
                    one.unlink()
                    self._typed.pop(one.stem, None)

    def forget(self, token: str) -> None:
        self.upload(token).unlink(missing_ok=True)
        self._locked(token).unlink(missing_ok=True)
        self._typed.pop(token, None)

    def upload(self, token: str) -> Path:
        if not token.isalnum() or len(token) != 24:
            raise CantBackUp("gone")
        return self.uploads / f"{token}.zip"

    def _locked(self, token: str) -> Path:
        return self.upload(token).with_suffix(".age")

    async def restore(self, token: str, take_main: bool | None) -> dict[str, Any]:
        """Saves how everything is now, then adds what is in the backup. [take_main]: the main file of the backup is
        used. None: only when the one here is still empty."""
        path = self.upload(token)
        if not path.is_file():
            raise CantBackUp("gone")
        if self.busy:
            raise CantBackUp("backup_busy")
        try:
            plan = await asyncio.to_thread(read, path)
            await asyncio.to_thread(check_room, self.data, sum(plan.contents.values()))
            before = await self.make("before")
            self.busy = True
            plan = await asyncio.to_thread(read, path, copy_into(self.files.folder))
            added = Restoring(self, plan).run()
        except Damaged as error:
            raise CantBackUp("backup_damaged", str(error)) from error
        except NoRoom as error:
            raise CantBackUp("no_room") from error
        except OSError as error:
            raise CantBackUp("no_room" if error.errno == errno.ENOSPC else "cant_write", str(error)) from error
        finally:
            self.busy = False
            password = self._typed.get(token)
            self.forget(token)  # to try again, the person chooses the file again
        main = False
        if plan.main is not None and plan.main.strip() and plan.main.strip() != self.main.text.strip():
            use = self.main.unfilled if take_main is None else take_main
            with contextlib.suppress(CantSave):
                self.main.from_backup(plan.main, use)
                main = use
        if password and not self.protected:
            # On another computer, the next backups must not lie there open: nobody would notice.
            with contextlib.suppress(NoKeyring, CantBackUp):
                await self.protect(password)
        self.hub.tell("settings", settings=self.settings.all())
        self.hub.tell("anew")  # every page loads everything again
        self.tell()
        return {
            "added": added, "main": main, "before": before, "protected": self.protected if password else None,
        }  # fmt: skip


def _free(folder: Path, name: str, ending: str) -> Path:
    """A name that isn't taken yet."""
    path = folder / f"{name}{ending}"
    number = 2
    while path.exists():
        path = folder / f"{name} ({number}){ending}"
        number += 1
    return path


def _tidy(folder: Path, kind: str) -> None:
    if kind not in KEEP:
        return
    made = [one for ending in (".zip", ".zip.age") for one in folder.glob(f"{NAMES[kind]} *{ending}")]
    found = sorted(made, key=lambda one: one.stat().st_mtime)
    for old in found[: -KEEP[kind]]:
        with contextlib.suppress(OSError):
            old.unlink()


class Restoring:
    """Adds what a backup holds, all of it in one step: when anything is wrong, nothing at all changes."""

    def __init__(self, backups: Backups, plan: Plan) -> None:
        self.store = backups.store
        self.chats = backups.chats
        self.files = backups.files
        self.projects = backups.projects
        self.sources = backups.sources
        self.settings = backups.settings
        self.turns = Turns(self.store)
        self.plan = plan
        self.connectors: dict[str, str] = {id: id for id in IDS}  # id in the backup: id here
        self.added = dict.fromkeys(
            ("chats", "messages", "projects", "connectors", "scheduled", "reminders", "prompts", "files"), 0
        )

    def run(self) -> dict[str, int]:
        with self.store.together():
            for one in self.plan.connectors:
                self._connector(one)
            for one in self.plan.projects:
                self._project(one)
            for one in self.plan.files:
                self.file(one)
            for one in self.plan.projects:
                self._project_files(one)
            today = self.store.one("SELECT id FROM chats WHERE kind = 'today' AND deleted_at IS NULL")
            today_id = today["id"] if today else None
            for one in self.plan.chats:
                if one["today"] and today_id not in (None, one["id"]):
                    one["today"] = False  # there is one chat for today, and it is the one here
                elif one["today"]:
                    today_id = one["id"]
                self.chat(one)
            for one in self.plan.scheduled:
                self._scheduled(one)
            for one in self.plan.reminders:
                self._reminder(one)
            for one in self.plan.prompts:
                self._prompt(one)
            for name, value in self.plan.settings.items():
                wanted = value if name == "welcomed" else self.store.setting(name) is None
                if wanted:  # what somebody chose here stays as it is
                    self.store.set(name, value)
        return self.added

    def _model(self, name: str | None) -> str | None:
        return name if name and self.sources.knows(name) else None

    def _connector(self, one: dict[str, Any]) -> None:
        same = self.store.one("SELECT id FROM connectors WHERE address = ?", one["address"])
        if same:
            self.connectors[one["id"]] = same["id"]
            return
        id = one["id"] if not self.store.one("SELECT 1 FROM connectors WHERE id = ?", one["id"]) else new_id()
        name, number = one["name"], 2
        while self.store.one("SELECT 1 FROM connectors WHERE name = ? COLLATE NOCASE", name):
            name = f"{one['name'][:34]} ({number})"
            number += 1
        # Without its sign-in and without its tools: those are asked for anew, and the person looks through them.
        self.store.run(
            "INSERT INTO connectors (id, name, address, enabled, local_only, only_asked, client_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            id, name, one["address"], one["enabled"], one["local_only"], one["only_asked"], one["client_id"],
            one["created"],
        )  # fmt: skip
        self.connectors[one["id"]] = id
        self.added["connectors"] += 1

    def _project(self, one: dict[str, Any]) -> None:
        here = self.store.one("SELECT deleted_at FROM projects WHERE id = ?", one["id"])
        if here:
            if here["deleted_at"] is not None:
                self.store.run("UPDATE projects SET deleted_at = NULL WHERE id = ?", one["id"])
                self.added["projects"] += 1
            return
        connectors = one["connectors"]
        if connectors is not None:
            connectors = json.dumps([self.connectors[id] for id in connectors if id in self.connectors])
        self.store.run(
            "INSERT INTO projects (id, name, instructions, model, connectors, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            one["id"], one["name"], one["instructions"], self._model(one["model"]), connectors, one["created"],
            one["updated"],
        )  # fmt: skip
        self.added["projects"] += 1

    def _project_files(self, one: dict[str, Any]) -> None:
        # When there are as many as a project can have, those that are here stay.
        for file in one["files"]:
            with contextlib.suppress(CantAdd):
                self.projects.take_file(one["id"], file)

    def _reminder(self, one: dict[str, Any]) -> None:
        now = datetime.now()
        at = datetime.fromisoformat(one["at"])
        if at <= now:
            if not one["again"]:
                return  # it is over
            at = following(at, now, one["again"])
        same = self.store.one(
            "SELECT 1 FROM reminders WHERE text = ? AND again = ? AND told IS NULL AND (again != '' OR at = ?)",
            one["text"], one["again"], written(at),
        )  # fmt: skip
        count = self.store.one("SELECT count(*) AS count FROM reminders")
        if same or (count and count["count"] >= MOST_REMINDERS):
            return
        chat = one["chat"]
        if chat and not self.store.one("SELECT 1 FROM chats WHERE id = ?", chat):
            chat = None
        self.store.run(
            "INSERT INTO reminders (text, at, again, chat, created_at) VALUES (?, ?, ?, ?, ?)",
            one["text"], written(at), one["again"], chat, one["created"],
        )  # fmt: skip
        self.added["reminders"] += 1

    def _prompt(self, one: dict[str, Any]) -> None:
        same = self.store.one("SELECT 1 FROM prompts WHERE name = ? AND text = ?", one["name"], one["text"])
        count = self.store.one("SELECT count(*) AS count FROM prompts")
        if same or (count and count["count"] >= MOST_PROMPTS):
            return
        self.store.run(
            "INSERT INTO prompts (id, name, text, created_at) VALUES (?, ?, ?, ?)",
            new_id(), one["name"], one["text"], one["created"],
        )  # fmt: skip
        self.added["prompts"] += 1

    def file(self, one: dict[str, Any]) -> None:
        if self.store.one("SELECT 1 FROM files WHERE id = ?", one["id"]):
            return
        self.store.run(
            "INSERT INTO files (id, name, type, size, hash, text, about, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            one["id"], one["name"], one["type"], one["size"], one["sha256"], one["text"], json.dumps(one["about"]),
            one["created"],
        )  # fmt: skip
        for _ in self.files.indexing(one["id"]):
            pass
        self.added["files"] += 1

    def chat(self, one: dict[str, Any]) -> None:
        id = one["id"]
        here = self.store.one("SELECT deleted_at FROM chats WHERE id = ?", id)
        project = one["project"]
        if project and not self.store.one("SELECT 1 FROM projects WHERE id = ?", project):
            project = None
        if here is None:
            self.store.run(
                "INSERT INTO chats (id, title, titled_by, project, model, think, kind, pinned_at, archived_at, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                id, one["title"], "person" if one["title"] else "nobody", project, self._model(one["model"]),
                one["think"], "today" if one["today"] else None, one["updated"] if one["pinned"] else None,
                one["updated"] if one["archived"] and not one["pinned"] else None,
                one["created"], one["updated"],
            )  # fmt: skip
            self.added["chats"] += 1
        elif here["deleted_at"] is not None:
            self.store.run("UPDATE chats SET deleted_at = NULL WHERE id = ?", id)
            self.added["chats"] += 1
        groups: dict[str | None, str | None] = {}  # parent: the version the backup shows
        added = []
        for message in one["messages"]:
            known = self.store.one("SELECT chat FROM messages WHERE id = ?", message["id"])
            if known:
                if known["chat"] != id:
                    raise Damaged(message["where"], "has the id of a message in another chat")
                continue
            parent = message["parent"]
            if parent is not None:
                above = self.store.one("SELECT chat FROM messages WHERE id = ?", parent)
                if above is None or above["chat"] != id:
                    raise Damaged(message["where"], f'names the parent "{parent}", which must come before it')
            self._message(id, message)
            added.append(message["id"])
            if message["shown"] or parent not in groups:
                groups[parent] = message["id"] if message["shown"] else groups.get(parent)
        for parent, chosen in groups.items():
            if self.store.one("SELECT 1 FROM messages WHERE chat = ? AND parent IS ? AND shown", id, parent):
                continue  # what is shown here stays shown; the others are versions to go to
            if chosen is None:
                newest = self.store.one(
                    "SELECT id FROM messages WHERE chat = ? AND parent IS ? ORDER BY created_at DESC, rowid DESC",
                    id, parent,
                )  # fmt: skip
                chosen = newest["id"] if newest else None
            self.store.run("UPDATE messages SET shown = 1 WHERE id = ?", chosen)
        for message in added:
            self.chats.index(message)
        self.store.run("UPDATE chats SET updated_at = max(updated_at, ?) WHERE id = ?", one["updated"], id)
        self.added["messages"] += len(added)

    def _message(self, chat: str, one: dict[str, Any]) -> None:
        state = {"writing": "interrupted", "waiting": "done"}.get(one["state"], one["state"])
        self.store.run(
            "INSERT INTO messages (id, chat, parent, shown, role, state, problem, model, private, created_at, "
            "finished_at, usage) VALUES (?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)",
            one["id"], chat, one["parent"], one["role"], state,
            json.dumps(one["problem"]) if one["problem"] else None, one["model"], one["private"], one["created"],
            one["finished"], json.dumps(one["usage"]) if one["usage"] else None,
        )  # fmt: skip
        self._dealt(chat, one)
        for position, part in enumerate(one["parts"]):
            text, data = part["text"], part["data"]
            if part["kind"] == "file":
                data = self.files.brief(part["file"])
                text = data["name"]
            row = self.store.run(
                "INSERT INTO parts (message, position, kind, text, data) VALUES (?, ?, ?, ?, ?)",
                one["id"], position, part["kind"], text, None if data is None else json.dumps(data),
            )  # fmt: skip
            if part["kind"] == "action":
                self.store.run("UPDATE actions SET part = ? WHERE id = ?", row.lastrowid, data["action"])

    def _dealt(self, chat: str, one: dict[str, Any]) -> None:
        """What a reply looked up and changed, as the replies after it need to know it: without this they take a change
        that the person refused for one that was made, and an old list for a new one."""
        if not any(part["kind"] == "action" for part in one["parts"]):
            return
        said = ""
        calls: list[ToolCall] = []
        answers: list[tuple[Turn, str]] = []

        def next_round() -> None:
            nonlocal said, calls, answers
            if said or calls:
                self.turns.keep(one["id"], Turn("assistant", said, calls=tuple(calls)))
            for turn, connector in answers:
                self.turns.keep(one["id"], turn, connector, one["private"])
            said, calls, answers = "", [], []

        for part in one["parts"]:
            if part["kind"] in ("text", "facts"):
                if calls:
                    next_round()
                said = f"{said}\n\n{part['text']}".strip()
            elif part["kind"] == "action":
                data = part["data"]
                data["connector"] = connector = self.connectors.get(data["connector"], data["connector"])
                call = ToolCall(new_id(), name_for(data["where"], data["tool"]), json.dumps(data["input"]))
                calls.append(call)
                self._action(chat, one, data, call.id)
                if not data["changes"] and data["state"] in LOOKED:
                    text = wrapped(data["where"], data["tool"], part["text"]) if part["text"] else "Nothing came back."
                    note = dates.weekdays(part["text"], datetime.fromtimestamp(one["created"]).date())
                    text, failed = f"{text}\n{note}".strip(), data["state"] != "done"
                    answers.append((Turn("tool", text, answers=call.id, failed=failed), connector))
        next_round()

    def _action(self, chat: str, one: dict[str, Any], data: dict[str, Any], call: str) -> None:
        data["action"] = new_id()
        asked = data["state"] == "no" or (data["changes"] and data["state"] != "dropped")
        self.store.run(
            "INSERT INTO actions (id, connector, connector_name, tool, title, print, changes, input, chat, message, "
            f"call, state, created_at, decided_at, finished_at, private) VALUES ({', '.join('?' * 16)})",
            data["action"], data["connector"], data["where"], data["tool"], data["title"], "", data["changes"],
            json.dumps(data["input"], ensure_ascii=False), chat, one["id"], call, data["state"], one["created"],
            one["finished"] if asked else None, one["finished"], one["private"],
        )  # fmt: skip

    def _scheduled(self, one: dict[str, Any]) -> None:
        from .scheduled import MOST

        if self.store.one("SELECT 1 FROM scheduled WHERE id = ?", one["id"]):
            return
        if self.store.one("SELECT count(*) AS count FROM scheduled")["count"] >= MOST:  # type: ignore[index]
            return
        lookups = [{**about, "connector": self.connectors.get(about["connector"], about["connector"])}
                   for about in one["lookups"]]  # fmt: skip
        now = time.time()
        self.store.run(
            "INSERT INTO scheduled (id, name, days, time, wish, lookups, ahead, model, useful, enabled, example, "
            "since, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            one["id"], one["name"], json.dumps(one["days"]), one["time"], one["wish"],
            json.dumps(lookups, ensure_ascii=False), one["ahead"], self._model(one["model"]), one["useful"],
            one["enabled"], one["example"], now, one["created"],
        )  # fmt: skip
        self.added["scheduled"] += 1
