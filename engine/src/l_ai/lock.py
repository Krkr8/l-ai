"""Makes sure only one engine uses a data folder. The system lets go of the lock when the engine ends."""

import sys
from pathlib import Path
from typing import IO


class AlreadyRunning(Exception):
    """Another engine is using this data folder."""


def lock(folder: Path) -> IO[bytes]:
    """Locks [folder] for as long as the returned file stays open."""
    folder.mkdir(parents=True, exist_ok=True)
    file = open(folder / ".lock", "a+b")  # noqa: SIM115 (it has to stay open)
    try:
        if sys.platform == "win32":
            import msvcrt

            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        file.close()
        raise AlreadyRunning(str(folder)) from error
    return file
