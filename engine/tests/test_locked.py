"""Files that open only with a password: like other programs write and read them, and broken ones."""

import base64
import hashlib
import io
import json
import zlib
from pathlib import Path
from typing import Any

import pytest

from l_ai import locked
from l_ai.locked import CHUNK, Broken, Lock, WrongPassword, is_locked, unlock

FIXTURES: dict[str, Any] = json.loads(
    (Path(__file__).parents[2] / "tests" / "fixtures" / "age.json").read_text("utf-8")
)


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(locked, "WORK", 8)  # as in real files, trying a password takes a second


def lock(data: bytes, password: str = "correct horse") -> bytes:
    out = io.BytesIO()
    with Lock(out, password) as box:
        box.write(data)
    return out.getvalue()


def opened(data: bytes, password: str = "correct horse") -> bytes:
    out = io.BytesIO()
    unlock(io.BytesIO(data), password, out)
    return out.getvalue()


@pytest.mark.parametrize("name", FIXTURES["files"])
def test_the_official_files_of_the_format(name: str) -> None:
    one = FIXTURES["files"][name]
    data = base64.b64decode(one["file"])
    if one["expect"] == "success":
        assert hashlib.sha256(opened(data, one["passphrase"])).hexdigest() == one["payload"]
        return
    with pytest.raises((Broken, WrongPassword) if one["expect"] == "no match" else Broken):
        opened(data, one["passphrase"])


@pytest.mark.parametrize("name", FIXTURES["pieces"])
def test_the_official_files_for_the_pieces(name: str) -> None:
    """They are locked for a key and not with a password, so only what comes after their beginning is read here."""
    one = FIXTURES["pieces"][name]
    data = zlib.decompress(base64.b64decode(one["file"]))
    file, out = io.BytesIO(data), io.BytesIO()
    file.seek(data.index(b"\n", data.index(b"\n---") + 1) + 1)
    if one["expect"] == "success":
        locked._open(file, bytes.fromhex(one["key"]), out)
        assert hashlib.sha256(out.getvalue()).hexdigest() == one["payload"]
        return
    with pytest.raises(Broken):
        locked._open(file, bytes.fromhex(one["key"]), out)


@pytest.mark.parametrize("size", [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK])
def test_every_length_comes_back(size: int) -> None:
    data = bytes(range(256)) * (size // 256 + 1)
    sealed = lock(data[:size])
    assert opened(sealed) == data[:size]
    assert data[:32] not in sealed


def test_many_small_pieces_are_one_file() -> None:
    out = io.BytesIO()
    with Lock(out, "correct horse") as box:
        for number in range(30_000):
            assert box.write(b"%06d" % number) == 6
    assert opened(out.getvalue()) == b"".join(b"%06d" % number for number in range(30_000))


def test_two_files_have_nothing_in_common() -> None:
    first, second = lock(b"the same"), lock(b"the same")
    assert first.splitlines()[1:] != second.splitlines()[1:] and first[-24:] != second[-24:]


def test_a_changed_or_shortened_file_is_noticed() -> None:
    data = lock(b"x" * (2 * CHUNK + 100))
    with pytest.raises(WrongPassword):
        opened(data, "correct Horse")
    payload = data.index(b"\n", data.index(b"---")) + 1 + 16
    piece = CHUNK + 16
    for broken in (
        data[:-1],
        data[:-116],  # without the last piece
        data[: payload + piece],
        data[:payload],
        data[: payload - 3],
        data + b"more",
        data[: payload + 5] + bytes([data[payload + 5] ^ 1]) + data[payload + 6 :],
        data[:payload] + data[payload + piece : payload + 2 * piece] + data[payload : payload + piece],
        data.replace(b"-> scrypt", b"-> screpy"),
        b"",
    ):
        with pytest.raises(Broken):
            opened(broken)


def test_the_same_letters_typed_on_another_computer_open_it() -> None:
    assert opened(lock(b"hello", "Gr\u00fc\u00dfe 12"), "Gru\u0308\u00dfe 12") == b"hello"


def test_only_such_files_are_taken_for_locked(tmp_path: Path) -> None:
    path = tmp_path / "a"
    for content, expected in ((lock(b"x"), True), (b"PK\3\4", False), (b"", False)):
        path.write_bytes(content)
        assert is_locked(path) is expected
