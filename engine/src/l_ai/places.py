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
