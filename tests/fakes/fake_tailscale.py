"""Stands in for the `tailscale` command in tests. Its answers are shaped like the real ones, and it needs no network.

    python fake_tailscale.py <state.json> status --json

The state can be changed by writing the file: `state` as BackendState, `user`, `tags`, `allowed` (whether Serve is
switched on for the network), `peers` (the person's other computers), `denied` (as on Linux without `--operator`), `serve` (the configuration).
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

NET = "tail0000.ts.net"
PEOPLE = {"7": {"LoginName": "kim@example.com"}, "8": {"LoginName": "robin@example.com"}}
FRESH: dict[str, Any] = {
    "state": "Running", "user": 7, "tags": [], "name": "kim-pc", "allowed": True, "denied": False, "serve": {},
    "wait": 0.3, "peers": ["iphone", "old-laptop"],
}  # fmt: skip


def command(folder: Path) -> Path:
    """Something that can be started like the real one, with its state beside it in `tailscale.json`."""
    state = folder / "tailscale.json"
    if sys.platform == "win32":
        made = folder / "tailscale.cmd"
        made.write_text(f'@"{sys.executable}" "{__file__}" "{state}" %*\n')
    else:
        made = folder / "tailscale"
        made.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{__file__}" "{state}" "$@"\n')
        made.chmod(0o755)
    return made


def read(state: Path) -> dict[str, Any]:
    return {**FRESH, **(json.loads(state.read_text()) if state.exists() else {})}


def status(now: dict[str, Any]) -> dict[str, Any]:
    if now["state"] != "Running":
        return {"BackendState": now["state"], "Self": {"DNSName": ""}, "User": None, "Peer": None}
    mine: list[tuple[str, int, list[str]]] = [(name, 7, []) for name in now["peers"]]
    peers = [*mine, ("printer", 7, ["tag:things"]), ("robins-pc", 8, [])]
    return {
        "BackendState": "Running",
        "Self": {"DNSName": f"{now['name']}.{NET}.", "UserID": now["user"], "Tags": now["tags"] or None, "Online": True},
        "User": PEOPLE,
        "Peer": {
            f"nodekey:{name}": {"DNSName": f"{name}.{NET}.", "UserID": user, "Online": True, **({"Tags": tags} if tags else {})}
            for name, user, tags in peers
        },
    }  # fmt: skip


def main(state: Path, ask: list[str]) -> int:
    now = read(state)
    if ask == ["status", "--json"]:
        print(json.dumps(status(now)))
        return 0
    if ask == ["serve", "status", "--json"]:
        print(json.dumps(now["serve"]))
        return 0
    if now["denied"]:
        print(
            "Access denied: serve config denied\n\nUse 'sudo tailscale serve'.\nTo not require root, use",
            file=sys.stderr,
        )
        print("'sudo tailscale set --operator=$USER' once.", file=sys.stderr)
        return 1
    if ask == ["login"]:
        print("\nTo authenticate, visit:\n\n\thttps://login.tailscale.com/a/123abc\n", flush=True)
        time.sleep(now["wait"])
        now["state"] = "Running"
    elif ask == ["up"]:
        now["state"] = "Running"
    elif ask[0] == "serve":
        port = next(one.partition("=")[2] for one in ask if one.startswith("--https="))
        place = f"{now['name']}.{NET}:{port}"
        config = now["serve"]
        if ask[-1] == "off":
            if place not in config.get("Web", {}):
                print("error: failed to remove web serve: handler does not exist", file=sys.stderr)
                return 1
            del config["Web"][place], config["TCP"][port]
        else:
            if not now["allowed"]:
                print("\nServe is not enabled on your tailnet.\nTo enable, visit:\n", flush=True)
                print("         https://login.tailscale.com/f/serve?node=n123CNTRL\n", flush=True)
                time.sleep(now["wait"])
                now = read(state)
                now["allowed"] = True
                config = now["serve"]
            config.setdefault("TCP", {})[port] = {"HTTPS": True}
            config.setdefault("Web", {})[place] = {"Handlers": {"/": {"Proxy": ask[-1]}}}
            print(f"Available within your tailnet:\n\nhttps://{place}/\n|-- proxy {ask[-1]}\n")
    else:
        print(f"unknown: {ask}", file=sys.stderr)
        return 2
    fresh = state.with_name(f"{os.getpid()}.json")
    fresh.write_text(json.dumps(now))
    for _ in range(50):
        try:
            fresh.replace(state)  # in one go: the tests read it while this runs
            break
        except PermissionError:  # Windows replaces no file that is being read
            time.sleep(0.02)
    else:
        fresh.replace(state)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2:]))
