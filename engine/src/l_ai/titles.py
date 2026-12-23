"""Short titles that a model gives to chats."""

import re

from .context import shorten
from .models import Ended, Model, Request, Text, Turn

ASK = (
    "You name conversations. Write a title of two to five words that says what the conversation is about, in the "
    "language of the conversation. Write only the title: no quotation marks, no full stop, no explanation."
)


def ask(question: str, answer: str) -> Request:
    said = f"Person: {shorten(question, 400)}\n\nAssistant: {shorten(answer, 300)}\n\nTitle of this conversation:"
    return Request(ASK, (Turn("person", said),), most=300, think=False)


async def make(model: Model, question: str, answer: str) -> str | None:
    text = ""
    pieces = model.answer(ask(question, answer))
    try:
        async for piece in pieces:
            if isinstance(piece, Text):
                text += piece.text
                if "\n" in text.lstrip() or len(text) > 400:
                    break
            elif isinstance(piece, Ended):
                break
    finally:
        await pieces.aclose()
    return clean(text)


def clean(text: str) -> str | None:
    """None when this can't be a title. The first words of the chat are better then."""
    line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    line = line.strip("#*_`\"'“”„«»‘’ ")
    for start in ("title of this conversation:", "title:", "titel:", "titre:", "título:", "العنوان:"):
        if line.lower().startswith(start):
            line = line[len(start) :]
    line = " ".join(line.strip("#*_`\"'“”„«»‘’ ").rstrip(".").split())
    return (
        line
        if re.search(r"[^\W\d_]", line) and len(line) <= 70 and len(line.split()) <= 10 and line.isprintable()
        else None
    )
