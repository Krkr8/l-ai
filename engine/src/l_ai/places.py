"""Where L-Ai keeps its things."""

import os
import sys
from pathlib import Path


def data_folder() -> Path:
    """The one folder with everything that belongs to the person."""
    if chosen := os.environ.get("L_AI_DATA"):
        return Path(chosen)
    if sys.platform == "win32":
        # Not "L-Ai": that is where the installer puts the program itself.
        return Path(os.environ["LOCALAPPDATA"]) / "L-Ai Data"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "l-ai"


def page_folder() -> Path:
    """The built page: inside the package when installed, in `web/dist` when run from the source."""
    if chosen := os.environ.get("L_AI_PAGE"):
        return Path(chosen)
    inside = Path(__file__).parent / "page"
    return inside if inside.is_dir() else Path(__file__).parents[3] / "web" / "dist"


def documents() -> Path:
    """Where the person keeps their own files."""
    return _known("DOCUMENTS", "L_AI_DOCUMENTS", "Documents")


def downloads() -> Path:
    """Where saved things go, as in a browser."""
    return _known("DOWNLOAD", "L_AI_DOWNLOADS", "Downloads")


def _known(kind: str, variable: str, usual: str) -> Path:
    if chosen := os.environ.get(variable):
        return Path(chosen)
    if test := os.environ.get("L_AI_DATA"):  # tests and trials never write into the person's own folders
        return Path(test) / usual
    if sys.platform == "win32":
        from .windows import known_folder

        if found := known_folder(kind):
            return found
    else:
        found = _user_dirs().get(f"XDG_{kind}_DIR")
        if found and found.is_dir():
            return found
    plain = Path.home() / usual
    return plain if plain.is_dir() else Path.home()


def _user_dirs() -> dict[str, Path]:
    """The folders as the desktop names them, in the language of the person."""
    path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "user-dirs.dirs"
    found: dict[str, Path] = {}
    try:
        lines = path.read_text("utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return found
    for line in lines:
        name, _, value = line.strip().partition("=")
        if name.startswith("XDG_") and value.startswith('"') and value.endswith('"'):
            value = value[1:-1].replace("$HOME", str(Path.home()))
            if Path(value).is_absolute():
                found[name] = Path(value)
    return found


def show(path: Path) -> None:
    """Opens the folder of a file in the file manager, with the file chosen where that is possible."""
    import subprocess

    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{path}"], close_fds=True)  # noqa: S607
        else:
            subprocess.Popen(
                ["xdg-open", str(path.parent)],  # noqa: S607
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, start_new_session=True,
            )  # fmt: skip
    except OSError:
        pass
