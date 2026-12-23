"""A chat as a Markdown file, to read or keep anywhere."""

import json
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
    name = " ".join(FORBIDDEN.sub(" ", title).split()).strip(". ")[:80] or fallback
    return f"{name}.md"


def _line(text: str) -> str:
    return " ".join(text.split())
