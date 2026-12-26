"""Small model files that say what they are, and nothing else."""

import struct
from pathlib import Path


def _text(value: str) -> bytes:
    return struct.pack("<Q", len(value.encode())) + value.encode()


def gguf(
    path: Path,
    name: str = "Tiny",
    limit: int = 40_000,
    kind: str = "tiny",
    size: int = 0,
    tools: bool = False,
    tables: tuple[tuple[str, int], ...] = (),
    more: dict[str, int | list[int]] | None = None,
) -> Path:
    """[tables] are the parts of the model with their sizes. They lie one after the other at the end. [more] says how
    it is built."""
    template = "{% if enable_thinking %}<think>{% endif %}" + ("{% if tools %}{% endif %}" if tools else "")
    facts = [
        _text("general.architecture") + struct.pack("<I", 8) + _text(kind),
        _text("general.tags") + struct.pack("<IIQ", 9, 8, 2) + _text("a") + _text("b"),
        _text("general.sizes") + struct.pack("<IIQ", 9, 4, 3) + bytes(12),
        _text("general.name") + struct.pack("<I", 8) + _text(name),
        _text(f"{kind}.context_length") + struct.pack("<II", 4, limit),
        _text("tokenizer.ggml.tokens") + struct.pack("<IIQ", 9, 8, 3) + _text("x") * 3,
        _text("tokenizer.chat_template") + struct.pack("<I", 8) + _text(template),
    ]
    for fact, value in (more or {}).items():
        if isinstance(value, int):
            facts.append(_text(f"{kind}.{fact}") + struct.pack("<II", 4, value))
        else:
            facts.append(_text(f"{kind}.{fact}") + struct.pack(f"<IIQ{len(value)}I", 9, 4, len(value), *value))
    list_, at = b"", 0
    for table, long in tables:
        list_ += _text(table) + struct.pack("<IQIQ", 1, long, 24, at)
        at += long
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, len(tables), len(facts)) + b"".join(facts) + list_ + bytes(size))
    if at:
        with path.open("r+b") as file:
            file.truncate(path.stat().st_size + at)  # nothing is written, it only counts as so large
    return path
