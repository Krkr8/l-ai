"""A chat as a Markdown file, to read or keep anywhere."""

import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

FORBIDDEN = re.compile(r'[\\/:*?"<>|\x00-\x1f]')  # in file names, on Windows and elsewhere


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
            elif part["kind"] in ("text", "facts") and part["text"].strip():
                said.append(part["text"].strip())
            elif part["kind"] == "suggestion":
                said.append(f"> {_line(part['text'])}")
        if said:
            lines += [f"## {_line(who)}", "", f"<sub>{when}</sub>", "", "\n\n".join(said), ""]
    lines += ["---", "", f"<sub>{say('export.made', when=datetime.now().strftime('%Y-%m-%d %H:%M'))}"]
    if versions:
        lines[-1] += f" {say('export.versions')}"
    lines[-1] += "</sub>"
    return "\n".join(lines) + "\n"


def file_name(title: str, fallback: str) -> str:
    name = " ".join(FORBIDDEN.sub(" ", title).split()).strip(". ")[:80] or fallback
    return f"{name}.md"


def _line(text: str) -> str:
    return " ".join(text.split())
