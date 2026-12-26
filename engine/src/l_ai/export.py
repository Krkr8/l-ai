"""A chat as a Markdown file, to read or keep anywhere, and all of them in one ZIP."""

import asyncio
import json
import re
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from .chats import Chats
from .projects import Projects

FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # in file names, on Windows and elsewhere
TAKEN = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(?=\.|$)", re.I)  # by Windows, for something else
LONGEST = 180  # bytes of a name. Systems take 255, and something is added to some
FIRST = 366 * 24 * 60 * 60 * 11  # a ZIP knows no earlier day than one in 1980


def markdown(chat: dict[str, Any], messages: list[dict[str, Any]], name: str, say: Callable[..., str]) -> str:
    """The messages that are shown, as the person sees them. Thoughts, steps and lookups stay out."""
    title = chat["title"] or say("export.untitled")
    lines = [f"# {_line(title)}", ""]
    versions = False
    for message in messages:
        versions = versions or len(message["versions"]) > 1
        who = say("export.you") if message["role"] == "person" else name
        when = datetime.fromtimestamp(message["created"]).strftime("%Y-%m-%d %H:%M")
        said = []
        for part in message["parts"]:
            if part["kind"] == "file":
                said.append(f"*{say('export.file', name=_line(part['text']))}*")
            elif part["kind"] == "quote":
                said.append("\n".join(f"> {line}".rstrip() for line in part["text"].strip().split("\n")))
            elif part["kind"] in ("text", "facts") and part["text"].strip():
                said.append(part["text"].strip())
            elif part["kind"] == "suggestion":
                said.append(f"> {_line(part['text'])}")
            elif part["kind"] == "action" and part["data"].get("changes"):
                said.append(_change(part["data"], say))
        if said:
            lines += [f"## {_line(who)}", "", f"<sub>{when}</sub>", "", "\n\n".join(said), ""]
    lines += ["---", "", f"<sub>{say('export.made', when=datetime.now().strftime('%Y-%m-%d %H:%M'))}"]
    if versions:
        lines[-1] += f" {say('export.versions')}"
    lines[-1] += "</sub>"
    return "\n".join(lines) + "\n"


def _change(data: dict[str, Any], say: Callable[..., str]) -> str:
    """What the assistant wanted to change, and what became of it."""
    values, meant = data.get("input"), data.get("meant") or {}
    lines = [f"**{_line(str(data.get('where') or ''))}: {_words(data.get('title') or data.get('tool') or '')}**"]
    for name, value in values.items() if isinstance(values, dict) else ():
        shown = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        what = say("export.entry") if name.lower() == "id" and meant.get(name) else _words(name)
        lines.append(f"{what}: {_line(str(meant.get(name) or shown))}")
    ends = {"done": "done", "no": "no", "asking": "asking", "running": "unsure", "unsure": "unsure"}
    lines.append(f"*{say('export.' + ends.get(data.get('state') or '', 'not_done'))}*")
    return "  \n".join(f"> {line}" for line in lines)


def _words(name: str) -> str:
    """`due_date` becomes "Due date"."""
    words = _line(re.sub(r"[_\-.]+", " ", name))
    return words[:1].upper() + words[1:]


def file_name(title: str, fallback: str) -> str:
    return f"{safe(title, fallback, 80)}.md"


def safe(title: str, fallback: str, most: int) -> str:
    """A name for a file or a folder that every system takes."""
    name = " ".join(FORBIDDEN.sub(" ", title).split()).strip(". ")[:most]
    name = name.encode()[:LONGEST].decode(errors="ignore").strip(". ")
    return TAKEN.sub(r"\1_", name) or fallback


class _Names:
    """Gives each name once. Windows sees no difference between capitals and others."""

    def __init__(self) -> None:
        self._given: set[str] = set()

    def new(self, name: str, ending: str = "") -> str:
        found, number = f"{name}{ending}", 1
        while found.casefold() in self._given:
            number += 1
            found = f"{name} ({number}){ending}"
        self._given.add(found.casefold())
        return found


async def write_all(path: Path, chats: Chats, projects: Projects, assistant: str, say: Callable[..., str]) -> int:
    """Writes a ZIP with every chat in it, in a folder for each project. Says how many there are."""
    rows = chats.store.all(
        "SELECT * FROM chats WHERE deleted_at IS NULL AND EXISTS (SELECT 1 FROM messages WHERE chat = chats.id) "
        "ORDER BY created_at, rowid"
    )
    if not rows:
        return 0
    names, used = _Names(), {row["project"] for row in rows}
    top = path.stem  # one folder around everything, so that nothing is strewn about when somebody unpacks it
    folders = {
        project["id"]: f"{top}/{names.new(safe(project['name'], say('export.project'), 60))}"
        for project in projects.all()
        if project["id"] in used
    }
    unfinished = path.with_name(f"{path.name}.part")
    try:
        with zipfile.ZipFile(unfinished, "w", zipfile.ZIP_DEFLATED) as file:
            for row in rows:
                day = datetime.fromtimestamp(row["created_at"]).strftime("%Y-%m-%d")
                title = safe(row["title"] or "", say("export.untitled"), 60)
                name = names.new(f"{folders.get(row['project'], top)}/{day} {title}", ".md")
                info = zipfile.ZipInfo(name, datetime.fromtimestamp(max(row["updated_at"], FIRST)).timetuple()[:6])
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                text = markdown({"title": row["title"]}, chats.path(row["id"]), assistant, say)
                await asyncio.to_thread(file.writestr, info, text)  # and other requests get their turn in between
        unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)
    return len(rows)


def _line(text: str) -> str:
    return " ".join(text.split())
