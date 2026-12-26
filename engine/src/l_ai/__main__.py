"""Starts the engine.

With `--shell`, the desktop shell is in charge. Both sides then talk in lines of JSON: the engine writes to
standard output, the shell to the engine's standard input. When that input closes, the shell is gone and the
engine ends.
"""

import argparse
import asyncio
import contextlib
import json
import logging
import os
import secrets
import socket
import sys
import threading
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import uvicorn

from . import __version__, places, report
from .engine import Engine
from .guard import Keys
from .lock import AlreadyRunning, lock
from .server import DEFAULT_PORT, listen
from .store import MadeByNewerVersion

log = logging.getLogger("l_ai")


def tell(**message: Any) -> None:
    """Says something to the shell."""
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def secret_of(folder: Path) -> str:
    """The secret of this install, made on the first start. Only this user can read it."""
    path = folder / "session.key"
    try:
        if found := path.read_text("ascii").strip():
            return found
    except FileNotFoundError:
        pass
    made = secrets.token_urlsafe(32)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(made)
    return made


def listen_to_shell(loop: asyncio.AbstractEventLoop, server: "Server", keys: Keys, address: str) -> None:
    """Follows the shell's wishes until it is gone."""

    def give_ticket(to: object) -> None:
        tell(ticket=f"{address}/login?ticket={keys.ticket()}", to=to)

    for line in sys.stdin:
        try:
            wish = json.loads(line)
        except json.JSONDecodeError:
            continue
        loop.call_soon_threadsafe(server.engine.desktop.hear, wish)
        if wish.get("want") == "ticket":
            loop.call_soon_threadsafe(give_ticket, wish.get("for"))
    server.should_exit = True
    # A request that hangs must not keep the engine alive.
    ending = threading.Timer(5, lambda: os._exit(0))
    ending.daemon = True
    ending.start()


class Server(uvicorn.Server):
    """Ends the replies and the event streams first. The server would wait for them forever."""

    def __init__(self, config: uvicorn.Config, engine: Engine) -> None:
        super().__init__(config)
        self.engine = engine

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        await self.engine.end()
        await super().shutdown(sockets)


async def run(options: argparse.Namespace, folder: Path) -> None:

    def open_page(address: str) -> None:
        if options.shell:
            tell(open=address)
        else:
            webbrowser.open(address)

    def notify(title: str, text: str, chat: str) -> None:
        if options.shell:
            tell(notify={"title": title, "text": text[:300], "chat": chat})

    addresses = json.loads(os.environ.get("L_AI_PROVIDERS", "{}"))  # for tests
    engine = Engine(folder, addresses, open_page, notify, tell if options.shell else None)
    sock = listen(options.port)
    port = sock.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    keys = Keys(secret_of(folder))
    server = Server(
        uvicorn.Config(
            engine.app(keys, port, places.page_folder()),
            log_config=None,
            access_log=False,
            server_header=False,
            proxy_headers=False,
            lifespan="on",
            timeout_graceful_shutdown=2,
        ),
        engine,
    )
    ready = f"{address}/login?ticket={keys.ticket()}"
    log.info("L-Ai %s listens on port %s", __version__, port)
    if options.shell:
        loop = asyncio.get_running_loop()
        threading.Thread(target=listen_to_shell, args=(loop, server, keys, address), daemon=True).start()
        engine.desktop.tell()
        tell(ready=ready, version=__version__)  # the socket already listens, so the window can open
    else:
        print(f"L-Ai is running. Open {ready}", flush=True)
        if options.open:
            webbrowser.open(ready)
    try:
        await server.serve([sock])
    finally:
        engine.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="l-ai-engine", description="The engine of L-Ai.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="open L-Ai in the browser")
    parser.add_argument("--shell", action="store_true", help="used by the desktop app")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args()

    if not (places.page_folder() / "index.html").is_file():
        print("The page isn't built yet. Run `npm run build` first.", file=sys.stderr)
        return 2
    folder = places.data_folder()
    if sys.platform != "win32":
        os.umask(0o077)  # chats, logs and backups are for nobody else on this computer
    try:
        held = lock(folder)
    except AlreadyRunning:
        if options.shell:
            tell(failed="in-use")
        else:
            print("L-Ai is already running with this data folder.", file=sys.stderr)
        return 3
    if sys.platform != "win32":
        with contextlib.suppress(OSError):  # some disks know no permissions
            folder.chmod(0o700)
    (folder / "logs").mkdir(exist_ok=True)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(folder / "logs" / "engine.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
        report.noting(folder / "logs"),  # it keeps its own form
    ]
    if not options.shell:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    # It would write down every address that is asked, and some of them let others in. People also share this file.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    with held:
        try:
            asyncio.run(run(options, folder))
        except MadeByNewerVersion as error:
            log.error("%s", error)
            if options.shell:
                tell(failed="newer-data")
            else:
                print("A newer L-Ai used this data. Install the newest version.", file=sys.stderr)
            return 4
    log.info("L-Ai ended")
    return 0


if __name__ == "__main__":
    sys.exit(main())
