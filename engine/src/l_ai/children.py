"""How other programs are started."""

import os
import subprocess
import sys
from typing import Any


def dependent() -> dict[str, Any]:
    """The program ends with the engine, also when the engine is killed."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    elif sys.platform == "linux":
        from .linux import end_with_parent

        return {"preexec_fn": end_with_parent}
    else:  # only for the tests on a Mac
        return {}


def limit_memory() -> None:
    """For a program of ours that reads what somebody else made."""
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))


def environment() -> dict[str, str]:
    """What other programs get to know from us. An AppImage puts its own folders everywhere, where they would find
    libraries that don't fit this computer."""
    inside = os.environ.get("APPDIR")
    if not inside:
        return dict(os.environ)
    found = {}
    for name, value in os.environ.items():
        parts = value.split(":")
        others = [part for part in parts if not part.startswith(inside)]
        if len(others) == len(parts):
            found[name] = value
        elif any(others):
            found[name] = ":".join(part for part in others if part)
    return found
