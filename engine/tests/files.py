"""Small model files that say what they are, and nothing else."""

import struct
from pathlib import Path


def _text(value: str) -> bytes:
    return struct.pack("<Q", len(value.encode())) + value.encode()


def gguf(
    path: Path, name: str = "Tiny", limit: int = 40_000, kind: str = "tiny", size: int = 0, tools: bool = False
) -> Path:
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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + struct.pack("<IQQ", 3, 0, len(facts)) + b"".join(facts) + bytes(size))
    return path
