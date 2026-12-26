"""Where models come from: files on this computer, programs that run models, and clouds.

A chat names its model as `source/model`. Model files belong to the source `here`.
"""

import asyncio
import contextlib
import os
import sys
import time
from collections.abc import AsyncGenerator, AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2

from . import catalog, gguf, providers
from .computer import GB
from .downloads import Download, Downloads
from .hub import Hub
from .local import LocalModel, LocalServer, ModelFile, Step, parts_of
from .models import Answering, Model, ModelProblem, Piece, Request
from .models.anthropic import Anthropic
from .models.base import client, is_this_computer
from .models.ollama import Ollama
from .models.openai import OpenAI
from .models.responses import Responses
from .providers import PLACES
from .replies import NoModel
from .settings import Settings
from .store import Store, new_id
from .vault import NoKeyring, Vault

HERE = "here"
FEW = 12  # so many models are shown without asking which ones


class CantAdd(Exception):
    """[code] says why, in a word the page knows."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Sources:
    def __init__(
        self,
        store: Store,
        hub: Hub,
        settings: Settings,
        vault: Vault,
        server: LocalServer,
        downloads: Downloads,
        addresses: dict[str, str],
    ) -> None:
        self.store = store
        self.hub = hub
        self.settings = settings
        self.vault = vault
        self.server = server
        self.downloads = downloads
        self.addresses = {kind: place.address for kind, place in PLACES.items()} | addresses
        self.used_here: set[str] = set()  # models we asked Ollama or LM Studio to load
        self._work: set[asyncio.Task[Any]] = set()
        self.server.moved = lambda: self.hub.tell("sources", sources=self.as_data())

    # --- what there is

    def all(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = self.store.setting("sources", [])
        return found

    def as_data(self) -> list[dict[str, Any]]:
        sources = self.all()
        for source in sources:
            for one in source["models"]:
                one["thinks"] = providers.thinks(source["kind"], one)
                if path := one.get("path"):
                    one["missing"] = not Path(path).is_file()
                    one["fetched"] = catalog.offer(one["name"]) is not None
        return sources

    def _save(self, sources: list[dict[str, Any]]) -> None:
        with self.store.together():
            self.store.set("sources", sources)
            # A model on this computer comes first, so that nothing leaves it without being chosen.
            all = [
                (one.get("away", True), f"{source['id']}/{one['name']}")
                for source in sources
                for one in source["models"]
            ]
            names = [name for _, name in sorted(all, key=lambda one: one[0])]
            if self.settings["model"] not in names:
                self.settings.change({"model": names[0] if names else None})
        self.hub.tell("sources", sources=self.as_data())

    def _pick(self, name: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
        wanted = name or self.settings["model"]
        if not wanted:
            raise NoModel
        source_id, _, model_name = wanted.partition("/")
        for source in self.all():
            if source["id"] == source_id:
                for one in source["models"]:
                    if one["name"] == model_name:
                        return source, one
        raise NoModel(wanted)

    def knows(self, name: str) -> bool:
        """Whether this model can be used here."""
        try:
            self._pick(name)
        except NoModel:
            return False
        return True

    def called(self, name: str | None) -> str:
        """What the person knows this model by."""
        _, one = self._pick(name)
        return str(one.get("label") or one["name"])

    def is_away(self, name: str | None) -> bool:
        """Whether what is said to this model leaves the computer. When in doubt, it does."""
        try:
            source, one = self._pick(name)
        except NoModel:
            return True
        if source["id"] == HERE:
            return False
        away = providers.is_cloud(source["kind"]) or not is_this_computer(source["address"])
        return away or bool(one.get("away", True))

    def is_surely_away(self, name: str | None) -> bool:
        """The opposite doubt: only true for a cloud that is still known."""
        try:
            self._pick(name)
        except NoModel:
            return False
        return bool(name) and self.is_away(name)

    def at_hand(self, name: str | None) -> str | None:
        """[name], or the model that is in the memory instead of it. Small work isn't worth loading another one."""
        source, _ = self._pick(name)
        loaded = self.server.file
        return f"{HERE}/{loaded.id}" if source["id"] == HERE and loaded else name

    def find(self, name: str | None) -> Model:
        source, one = self._pick(name)
        if source["id"] == HERE:
            return LocalModel(self.server, _file(one))
        return Remote(self, source, one, self.is_away(name))

    def soon(self, name: str) -> None:
        """Someone chose this model and will ask it something."""
        source, one = self._pick(name)
        if source["id"] == HERE:
            self.server.soon(_file(one))

    # --- other programs and clouds

    async def connect(self, kind: str, address: str | None, key: str | None, name: str | None) -> dict[str, Any]:
        """Adds a place after asking it what it has."""
        place = PLACES.get(kind)
        if place is None:
            raise CantAdd("not_understood")
        where = tidy(address) if kind == "address" else self.addresses[kind]
        if place.needs_key and not key:
            raise CantAdd("needs_key")
        models = await providers.models_at(kind, where, key or "")
        if not models:
            raise CantAdd("no_models_there")
        sources = [one for one in self.all() if one["kind"] != kind or kind == "address"]
        known = next((one for one in self.all() if one["kind"] == kind and kind != "address"), None)
        source = {
            "id": known["id"] if known else new_id()[:8],
            "kind": kind,
            "name": name or place.name or urlsplit(where).hostname or where,
            "address": where,
            "models": models if len(models) <= FEW else [],
            "has_key": bool(key),
        }
        if key:
            await self.vault.keep(f"source:{source['id']}", key)
        self._save([*sources, source])
        return {"source": source, "available": models}

    async def available(self, id: str) -> list[dict[str, Any]]:
        source = self._source(id)
        key = await self.vault.get(f"source:{id}") or ""
        found = await providers.models_at(source["kind"], source["address"], key)
        now = {one["name"]: one for one in found}
        models = [now.get(one["name"], one) for one in self._source(id)["models"]]
        if models != source["models"]:  # what is known about them changes, and L-Ai learns to ask for more
            self._change(id, models=models)
        return found

    async def choose(self, id: str, names: list[str]) -> None:
        """Which of its models the person wants to see."""
        known = {one["name"]: one for one in self._source(id)["models"]}
        if any(name not in known for name in names):
            known = {one["name"]: one for one in await self.available(id)} | known
        self._change(id, models=[known[name] for name in names if name in known])

    async def change_key(self, id: str, key: str) -> None:
        source = self._source(id)
        await providers.models_at(source["kind"], source["address"], key)  # complains when it's wrong
        await self.vault.keep(f"source:{id}", key)
        self._change(id, has_key=True)

    def rename(self, id: str, name: str) -> None:
        self._change(id, name=name)

    def remove(self, id: str) -> None:
        self._source(id)
        self.vault.forget(f"source:{id}")
        self._save([one for one in self.all() if one["id"] != id])

    def _source(self, id: str) -> dict[str, Any]:
        for source in self.all():
            if source["id"] == id:
                return source
        raise NoModel(id)

    def _change(self, id: str, **values: Any) -> None:
        self._source(id)
        self._save([one | values if one["id"] == id else one for one in self.all()])

    # --- model files

    async def add_file(self, path: Path, eyes: Path | None = None, id: str = "", name: str = "") -> str:
        """Uses a model file where it is. It is never copied."""
        try:
            about = await asyncio.to_thread(gguf.read, path)
        except gguf.NotAModel as error:
            raise CantAdd("not_a_model") from error
        except OSError as error:
            raise CantAdd("cant_read") from error
        if about.eyes:
            raise CantAdd("only_eyes")
        if not gguf.is_first(path):
            raise CantAdd("not_the_first_part")
        eyes = eyes or gguf.eyes_for(path)
        sources = self.all()
        here = next((one for one in sources if one["id"] == HERE), None)
        if here is None:
            here = {"id": HERE, "kind": "file", "name": "", "address": "", "models": []}
            sources.insert(0, here)
        for one in here["models"]:
            if one["path"] == str(path):
                return f"{HERE}/{one['name']}"
        entry = {
            "name": id or new_id()[:8],
            "label": name or about.name.replace("-", " ").replace("_", " "),
            "limit": about.limit,
            "sees": eyes is not None,
            "thinks": about.thinks,
            "tools": about.tools,
            "away": False,
            "path": str(path),
            "eyes": str(eyes) if eyes else None,
            "size": sum(part.stat().st_size for part in parts_of(path)),
        }
        here["models"] = [one for one in here["models"] if one["name"] != entry["name"]] + [entry]
        self._save(sources)
        return f"{HERE}/{entry['name']}"

    async def remove_file(self, id: str, delete: bool) -> None:
        """Takes a model out of the list. The file goes too if L-Ai fetched it and [delete] says so."""
        here = self._source(HERE)
        entry = next((one for one in here["models"] if one["name"] == id), None)
        if entry is None:
            raise NoModel(id)
        if self.server.file and self.server.file.id == id:
            await self.server.end()
        left = [one for one in here["models"] if one is not entry]
        others = [one for one in self.all() if one["id"] != HERE]
        self._save([here | {"models": left}, *others] if left else others)
        if delete and catalog.offer(id):
            for path in (entry["path"], entry["eyes"]):
                if path:
                    await asyncio.to_thread(Path(path).unlink, True)

    def models_folder(self) -> Path:
        return Path(self.settings["models_folder"] or self.store.folder / "models")

    def fetch(self, id: str, start: bool = True, folder: Path | None = None) -> None:
        """Downloads one of the suggested models, and what runs it."""
        offer = catalog.offer(id)
        if offer is None:
            raise CantAdd("not_understood")
        folder = folder or self.models_folder()

        async def ready(_: Download) -> None:
            self._remember(id, None)
            await self.add_file(folder / offer.model.name, folder / offer.eyes.name, offer.id, offer.name)

        if start:
            work = asyncio.create_task(self._fetch_program())
            self._work.add(work)
            work.add_done_callback(self._work.discard)
        self._remember(id, folder)
        self.downloads.add(Download(id, offer.name, (offer.model, offer.eyes), folder, ready), start)

    async def _fetch_program(self) -> None:
        with contextlib.suppress(ModelProblem):  # it is tried again, and complained about, at the first use
            await self.server.program()

    def _remember(self, id: str, folder: Path | None) -> None:
        """So that a download can go on after L-Ai was closed."""
        fetching: dict[str, str] = self.store.setting("fetching", {})
        fetching.pop(id, None)
        if folder:
            fetching[id] = str(folder)
        self.store.set("fetching", fetching)

    async def drop_download(self, id: str) -> None:
        self._remember(id, None)
        await self.downloads.drop(id)

    async def pause(self) -> None:
        """Frees the memory and the graphics card."""
        await asyncio.gather(self.server.pause(), self.let_go())

    def unfinished(self) -> None:
        """Shows the downloads that were on their way last time. They wait for the person."""
        for id, folder in list(self.store.setting("fetching", {}).items()):
            if catalog.offer(id):
                self.fetch(id, start=False, folder=Path(folder))

    # --- freeing the memory

    async def let_go(self) -> None:
        """Ollama and LM Studio keep a model for a while. This asks them to end it now."""
        for source in self.all():
            names = [one["name"] for one in source["models"] if f"{source['id']}/{one['name']}" in self.used_here]
            key = None
            if names and source.get("has_key"):
                with contextlib.suppress(NoKeyring):
                    key = await self.vault.get(f"source:{source['id']}")
            for name in names:
                with contextlib.suppress(httpx2.HTTPError):
                    async with client(source["address"], providers.bearer(key or ""), patience=10) as http:
                        if source["kind"] == "ollama":
                            await http.post("api/generate", json={"model": name, "keep_alive": 0})
                        elif source["kind"] == "lmstudio":
                            await http.post("api/v1/models/unload", json={"instance_id": name})
        self.used_here.clear()


class Remote:
    """A model that another program or a cloud runs."""

    def __init__(self, sources: Sources, source: dict[str, Any], about: dict[str, Any], away: bool) -> None:
        self.sources = sources
        self.source = source
        self.about = about
        self.away = away
        self.name = f"{source['id']}/{about['name']}"
        self.thinking = providers.thinking(source["kind"], about)
        self.limit: int = about["limit"] - self.thinking.room
        if chosen := "made_for" in about and sources.settings["room"]:  # Ollama and LM Studio do what we ask for
            self.limit = min(about["made_for"], chosen)
        self.sees: bool = about.get("sees", True)
        self.tools: bool = about.get("tools", True)
        self._inner: Answering | None = None

    async def prepare(self, step: Step) -> None:
        source, about = self.source, self.about
        if not self.away:
            if self.sources.server.paused:
                raise ModelProblem("paused")
            self.sources.used_here.add(self.name)
        key = ""
        if source.get("has_key"):
            found = await self.sources.vault.get(f"source:{source['id']}")
            if found is None:
                raise ModelProblem("no_key")
            key = found
        address, name = source["address"], about["name"]
        if source["kind"] == "anthropic":
            self._inner = Anthropic(
                name, self.limit, key, about.get("most", 32_000), about.get("thinks", True), address, self.thinking.room
            )
        elif source["kind"] == "ollama":
            self._inner = Ollama(address, name, self.limit, about.get("thinks", False))
        elif source["kind"] == "lmstudio":
            self._inner = OpenAI(f"{address}/v1", name, await self._load(step, key), key)
            self.limit = self._inner.limit
        elif source["kind"] == "google":
            self._inner = OpenAI(f"{address}/openai", name, self.limit, key, thinking=self.thinking)
        elif source["kind"] == "openai":
            self._inner = Responses(address, name, self.limit, key, self.thinking)
        else:
            self._inner = OpenAI(address, name, self.limit, key, about.get("most"), self.thinking)

    @contextlib.asynccontextmanager
    async def held(self, step: Step) -> AsyncIterator[None]:
        await self.prepare(step)
        yield

    async def _load(self, step: Step, key: str) -> int:
        """Makes LM Studio hold more than the little it holds by itself."""
        name = self.about["name"]
        with contextlib.suppress(httpx2.HTTPError, ValueError, KeyError, RecursionError):
            async with client(self.source["address"], providers.bearer(key)) as http:
                found = (await http.get("api/v1/models")).json()
                entry = next(one for one in found["models"] if one["key"] == name)
                for instance in entry["loaded_instances"]:
                    return int(instance["config"]["context_length"])
                await step("starting_model")
                await http.post("api/v1/models/load", json={"model": name, "context_length": self.limit})
        return self.limit

    async def answer(self, request: Request) -> AsyncGenerator[Piece]:
        if self._inner is None:
            await self.prepare(_quietly)
        assert self._inner is not None
        async with contextlib.aclosing(self._inner.answer(request)) as pieces:
            async for piece in pieces:
                yield piece


async def _quietly(_: str) -> None:
    pass


def _file(one: dict[str, Any]) -> ModelFile:
    eyes = one.get("eyes")
    return ModelFile(
        one["name"],
        one["label"],
        Path(one["path"]),
        Path(eyes) if eyes else None,
        one["limit"],
        one.get("tools", True),
    )


def tidy(address: str | None) -> str:
    """What a person types as an address, as one that can be used."""
    text = (address or "").strip()
    if not text:
        raise CantAdd("needs_address")
    if "://" not in text:
        text = f"http://{text}"
    text = text.rstrip("/")
    try:
        parts = urlsplit(text)
        good = parts.scheme in ("http", "https") and parts.hostname and (parts.port is None or parts.port > 0)
    except ValueError:
        good = False
    if not good or parts.username or parts.query:
        raise CantAdd("bad_address")
    text = text.removesuffix("/chat/completions").removesuffix("/models")
    return text if urlsplit(text).path else f"{text}/v1"


# --- looking for model files


def model_files() -> list[dict[str, Any]]:
    """Model files in the places where they usually lie. Takes a few seconds at most."""
    home = Path.home()
    places = [
        home / ".lmstudio/models", home / ".cache/lm-studio/models", home / ".cache/huggingface/hub",
        home / "models", home / "Models", home / "Downloads", home / "Documents",
    ]  # fmt: skip
    deadline = time.monotonic() + 3
    found: dict[str, dict[str, Any]] = {}
    for place in places:
        for folder, folders, names in os.walk(place):
            if time.monotonic() > deadline:
                break
            if len(Path(folder).relative_to(place).parts) >= 6:
                folders.clear()
            folders[:] = [name for name in folders if not name.startswith(".") and name != "node_modules"]
            for name in names:
                if name.lower().endswith(".gguf") and "mmproj" not in name.lower():
                    path = Path(folder) / name
                    with contextlib.suppress(OSError):
                        if gguf.is_first(path) and (size := sum(p.stat().st_size for p in parts_of(path))) > GB // 10:
                            found[str(path.resolve())] = {"path": str(path), "name": name, "size": size}
    return sorted(found.values(), key=lambda one: one["name"].lower())


def drives(mounts: Path = Path("/proc/mounts")) -> list[dict[str, str]]:
    """Other drives of this computer, where large model files often are."""
    if sys.platform == "win32":
        found = [f"{letter}:\\" for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{letter}:\\").exists()]
        return [{"name": drive, "path": drive} for drive in found]
    else:
        try:
            lines = mounts.read_text("utf-8", "replace").splitlines()
        except OSError:
            return []
        places = [line.split(" ")[1].replace("\\040", " ") for line in lines if line.count(" ") >= 3]
        own = [one for one in places if one.startswith(("/run/media/", "/media/", "/mnt/"))]
        return [{"name": Path(one).name, "path": one} for one in sorted(set(own))]


def look_into(folder: str | None) -> dict[str, Any]:
    """A folder as the page shows it, to choose a model file or a place for models."""
    if folder is None:
        here = Path.home()
    elif folder == "" and sys.platform == "win32":
        return {"path": "", "parent": None, "folders": drives(), "files": [], "drives": []}
    else:
        here = Path(folder or "/")
    if not here.is_absolute():
        raise CantAdd("cant_read")
    folders, files = [], []
    try:
        for entry in sorted(here.iterdir(), key=lambda one: one.name.lower()):
            if entry.name.startswith((".", "$")):
                continue
            with contextlib.suppress(OSError):
                if entry.is_dir():
                    folders.append({"name": entry.name, "path": str(entry)})
                elif entry.suffix.lower() == ".gguf":
                    files.append({"name": entry.name, "path": str(entry), "size": entry.stat().st_size})
    except OSError as error:
        raise CantAdd("cant_read") from error
    parent: str | None = str(here.parent) if here.parent != here else ("" if sys.platform == "win32" else None)
    return {"path": str(here), "parent": parent, "folders": folders, "files": files, "drives": drives()}
