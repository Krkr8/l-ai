"""Saves a text as a file of the person, after a yes. It never writes over anything, and never makes a program."""

import re
from pathlib import Path

from .. import places
from . import NotThere

LARGEST = 200_000  # letters
FOLDER = "L-Ai"
# Texts and code. Not what a double click would start on Windows or Linux.
KINDS = frozenset(
    [
        "txt",
        "md",
        "csv",
        "tsv",
        "json",
        "yaml",
        "yml",
        "xml",
        "html",
        "htm",
        "css",
        "tex",
        "srt",
        "vtt",
        "ics",
        "svg",
        "log",
        "ini",
        "toml",
        "sql",
        "c",
        "h",
        "cpp",
        "hpp",
        "cs",
        "java",
        "kt",
        "go",
        "rs",
        "ts",
        "tsx",
        "jsx",
        "swift",
        "rb",
        "php",
        "lua",
        "r",
        "tf",
        "diff",
        "patch",
    ]
)
STARTS = frozenset(
    [
        "exe",
        "com",
        "scr",
        "bat",
        "cmd",
        "ps1",
        "psm1",
        "vbs",
        "vbe",
        "js",
        "jse",
        "wsf",
        "wsh",
        "hta",
        "msi",
        "msp",
        "reg",
        "lnk",
        "url",
        "inf",
        "cpl",
        "jar",
        "sh",
        "bash",
        "zsh",
        "fish",
        "desktop",
        "appimage",
        "run",
        "py",
        "pyw",
        "pl",
        "app",
        "command",
        "scf",
        "pif",
        "gadget",
        "application",
        "chm",
        "hlp",
        "docm",
        "xlsm",
        "pptm",
    ]
)
RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.I)


def folder(chosen: Path | None) -> Path:
    return chosen or places.documents() / FOLDER


def tidy(name: str) -> str:
    """A name that every system takes, without a path. A kind that would run gets a harmless one behind it."""
    name = re.split(r"[\\/]", name.strip())[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", name).strip(" .")
    if not name or RESERVED.match(name):
        raise NotThere("This name can't be used for a file. Take another one, such as notes.md.")
    stem, dot, kind = name.rpartition(".")
    if not dot or not re.fullmatch(r"[A-Za-z0-9]{1,8}", kind):
        stem, kind = name, "md"
    if kind.lower() in STARTS or kind.lower() not in KINDS:
        kind = f"{kind}.txt"
    return f"{stem[:100].rstrip(' .')}.{kind}"


def save(where: Path, name: str, text: str) -> str:
    if len(text) > LARGEST:
        raise NotThere("The text is too long for one file.")
    name = tidy(name)
    stem, kind = name.rsplit(".", 1)
    try:
        where.mkdir(parents=True, exist_ok=True)
        for number in range(1, 1000):
            path = where / (name if number == 1 else f"{stem} ({number}).{kind}")
            try:
                with path.open("x", encoding="utf-8", newline="") as file:
                    file.write(text if text.endswith("\n") else f"{text}\n")
                return f"Saved as {path.name} in the folder {path.parent}"
            except FileExistsError:
                continue
    except OSError as error:
        raise NotThere(
            "The file couldn't be written there. The person can choose another folder in the settings."
        ) from error
    raise NotThere("There are too many files with this name.")
