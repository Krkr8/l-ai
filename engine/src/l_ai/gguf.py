"""Reads the first lines of a model file: what it is and how much it can hold."""

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

NUMBERS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
TEXT, LIST = 8, 9


class NotAModel(Exception):
    pass


@dataclass(frozen=True)
class About:
    name: str
    limit: int  # tokens it was made for
    eyes: bool  # whether this is only the part that lets another model see
    thinks: bool  # whether it can be told to think first, or not to
    tools: bool  # whether it learned to ask for tools


def read(path: Path) -> About:
    """Can take half a second, because the words of a model come before its chat template."""
    found = _facts(path)
    kind = str(found.get("general.architecture", ""))
    eyes = kind == "clip" or found.get("general.type") == "mmproj"
    name = str(found.get("general.name") or path.stem)
    template = str(found.get("tokenizer.chat_template", ""))
    thinks, tools = "enable_thinking" in template, "tools" in template
    return About(name, int(found.get(f"{kind}.context_length") or 4096), eyes, thinks, tools)


def _facts(path: Path) -> dict[str, Any]:
    found: dict[str, Any] = {}
    try:
        with path.open("rb") as file:
            if file.read(4) != b"GGUF":
                raise NotAModel("not a GGUF file")
            version, _, count = struct.unpack("<IQQ", file.read(20))
            if version < 2 or count > 10_000:
                raise NotAModel(f"GGUF version {version}")
            for _ in range(count):
                name = _text(file)
                found[name] = _value(file, struct.unpack("<I", file.read(4))[0])
    except (struct.error, UnicodeDecodeError, KeyError) as error:
        raise NotAModel(str(error)) from error
    return found


def note(path: Path) -> int:
    """Bytes that this model writes down about each token of a chat, or 0 when it doesn't say."""
    try:
        found = _facts(path)
    except (NotAModel, OSError):
        return 0
    kind = found.get("general.architecture")

    def fact(name: str, otherwise: Any = 0) -> Any:
        return found.get(f"{kind}.{name}") or otherwise

    heads = fact("attention.head_count", 1)
    if not isinstance(heads, int):
        return 0
    size = fact("embedding_length") // heads
    both = fact("attention.key_length", size) + fact("attention.value_length", size)
    own = fact("attention.head_count_kv", heads)
    # Some models keep such notes only in every fourth layer.
    each = own if isinstance(own, list) else [own] * (fact("block_count") // fact("full_attention_interval", 1))
    # The last layers of others use what earlier ones noted, and most layers look only a little way back: what they
    # note doesn't grow with the chat.
    each = each[: len(each) - fact("attention.shared_kv_layers")]
    short = fact("attention.sliding_window_pattern")
    if isinstance(short, list):
        each = [one for one, near in zip(each, short, strict=False) if not near]
    return int(sum(each) * both * 2)


def for_the_card(path: Path) -> int:
    """Bytes of this file that a graphics card has to hold. The tables that turn words into numbers stay in the
    computer's memory, and in some models they are a third of the file."""
    whole = path.stat().st_size
    try:
        with path.open("rb") as file:
            _, count, facts = struct.unpack("<IQQ", file.read(24)[4:])
            for _ in range(facts):
                _text(file)
                _value(file, struct.unpack("<I", file.read(4))[0])
            starts = {}
            for _ in range(count):
                name = _text(file)
                file.seek(8 * struct.unpack("<I", file.read(4))[0] + 4, 1)
                starts[name] = struct.unpack("<Q", file.read(8))[0]
            end = whole - file.tell()
    except (struct.error, NotAModel, KeyError):
        return whole
    places = [*sorted(starts.values()), end]
    # Without a table of its own for the way back, a model uses the first one for that, on the card.
    beside = {"per_layer_token_embd.weight"} | ({"token_embd.weight"} if "output.weight" in starts else set())
    return whole - sum(places[places.index(starts[one]) + 1] - starts[one] for one in beside & starts.keys())


def eyes_for(path: Path) -> Path | None:
    """The file that lets this model see, if it lies next to it."""
    names = sorted(path.parent.glob("*mmproj*.gguf"))
    others = [one for one in path.parent.glob("*.gguf") if "mmproj" not in one.name and _first(one)]
    if len(names) == 1 and len(others) == 1:
        return names[0]
    stem = path.stem.lower()
    for one in names:
        about = one.stem.lower().replace("mmproj", "").strip("-_. ")
        if about and stem.startswith(about.split("-f16")[0].split("-bf16")[0].split("-q8")[0]):
            return one
    return None


def _first(path: Path) -> bool:
    """Large models come in several files. Only the first one counts."""
    return "-of-" not in path.stem or "-00001-of-" in path.stem


is_first = _first


def _text(file: BinaryIO) -> str:
    size = struct.unpack("<Q", file.read(8))[0]
    if size > 10_000_000:
        raise NotAModel("a text that is too long")
    return file.read(size).decode("utf-8", "replace")


def _value(file: BinaryIO, kind: int) -> Any:
    if kind == TEXT:
        return _text(file)
    if kind == LIST:
        inner, count = struct.unpack("<IQ", file.read(12))
        if inner in NUMBERS and count < 1000:  # one for each layer
            return [_value(file, inner) for _ in range(count)]
        if inner in NUMBERS:
            file.seek(struct.calcsize(NUMBERS[inner]) * count, 1)
        else:
            for _ in range(count):
                _value(file, inner)
        return None
    form = NUMBERS[kind]
    return struct.unpack(form, file.read(struct.calcsize(form)))[0]
