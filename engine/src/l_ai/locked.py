"""Files that open only with a password, in the format of age (https://age-encryption.org/v1). Other programs open them
as well, so nobody needs L-Ai to get at their own chats: `age --decrypt -o backup.zip "L-Ai backup.zip.age"`.

What is here is the part of the format that works with a password. The password is made into a key slowly, so that
trying many of them takes long. That key opens the key of the file, and the file is locked in pieces, so that it never
has to fit into the memory and a piece that is changed, missing or moved is noticed.
"""

import base64
import hmac
import io
import os
import re
import unicodedata
from pathlib import Path
from typing import BinaryIO

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

KIND = b"age-encryption.org/"
WORK = 18  # 2 ** 18 rounds and 256 MB of memory: about a second, as other programs do it
MOST_WORK = 21  # a file can't make L-Ai take more than 2 GB
CHUNK = 64 * 1024
TAG = 16
HEAD = re.compile(
    rb"age-encryption\.org/v1\n"
    rb"(-> scrypt ([A-Za-z0-9+/]{22}) ([1-9][0-9]?)\n([A-Za-z0-9+/]{43})\n---) ([A-Za-z0-9+/]{43})\n"
)


class WrongPassword(Exception):
    pass


class Broken(Exception):
    """It isn't such a file, or something in it was changed."""


def is_locked(path: Path) -> bool:
    with path.open("rb") as file:
        return file.read(len(KIND)) == KIND


class Lock(io.RawIOBase):
    """Whatever is written to it lands in [out], locked. Only closing it makes the file whole."""

    def __init__(self, out: BinaryIO, password: str) -> None:
        super().__init__()
        self._out = out
        self._waiting = bytearray()
        salt, key, start = os.urandom(16), os.urandom(16), os.urandom(16)
        body = ChaCha20Poly1305(_slowly(password, salt, WORK)).encrypt(bytes(12), key, None)
        head = b"%sv1\n-> scrypt %s %d\n%s\n---" % (KIND, _text(salt), WORK, _text(body))
        out.write(b"%s %s\n%s" % (head, _text(_proof(key, head)), start))
        self._pieces = _Pieces(key, start)

    def writable(self) -> bool:
        return True

    def write(self, data: bytes | bytearray | memoryview) -> int:  # type: ignore[override]
        self._waiting += data
        # The last piece is marked, so a full one waits until more comes.
        while len(self._waiting) > CHUNK:
            self._out.write(self._pieces.lock(bytes(self._waiting[:CHUNK]), last=False))
            del self._waiting[:CHUNK]
        return len(data)

    def close(self) -> None:
        try:
            if not self.closed:
                self._out.write(self._pieces.lock(bytes(self._waiting), last=True))
        finally:
            super().close()


def unlock(file: BinaryIO, password: str, out: BinaryIO) -> None:
    """Writes what is in [file] to [out]. When it raises, what was written so far is no use."""
    head = file.read(1024)
    found = HEAD.match(head)
    if not found:
        raise Broken("it isn't locked with a password, or its beginning is damaged")
    salt, body, proof = (_bytes(found[number]) for number in (2, 4, 5))
    if int(found[3]) > MOST_WORK:
        raise Broken("opening it would take too much memory")
    try:
        key = ChaCha20Poly1305(_slowly(password, salt, int(found[3]))).decrypt(bytes(12), body, None)
    except InvalidTag as error:
        raise WrongPassword from error
    if not hmac.compare_digest(proof, _proof(key, head[: found.end(1)])):
        raise Broken("its beginning was changed")
    file.seek(found.end())
    _open(file, key, out)


def _open(file: BinaryIO, key: bytes, out: BinaryIO) -> None:
    start = file.read(16)
    if len(start) < 16:
        raise Broken("the end is missing")
    pieces = _Pieces(key, start)
    now = file.read(CHUNK + TAG)
    while True:
        after = file.read(CHUNK + TAG)
        try:
            data = pieces.open(now, last=not after)
        except InvalidTag as error:
            raise Broken("something in it was changed, or the end is missing") from error
        if not data and pieces.count > 1:
            raise Broken("it ends in a way that no program writes")
        out.write(data)
        if not after:
            return
        now = after


class _Pieces:
    def __init__(self, key: bytes, start: bytes) -> None:
        self._cipher = ChaCha20Poly1305(_derived(key, start, b"payload"))
        self.count = 0

    def _next(self, last: bool) -> bytes:
        """A number that is used only once with this key."""
        number = self.count.to_bytes(11) + bytes([last])
        self.count += 1
        return number

    def lock(self, data: bytes, last: bool) -> bytes:
        return self._cipher.encrypt(self._next(last), data, None)

    def open(self, data: bytes, last: bool) -> bytes:
        return self._cipher.decrypt(self._next(last), data, None)


def _slowly(password: str, salt: bytes, work: int) -> bytes:
    # The same letter can be written in two ways, and which one comes depends on the keyboard.
    typed = unicodedata.normalize("NFC", password).encode()
    label = b"age-encryption.org/v1/scrypt"
    return Scrypt(salt=label + salt, length=32, n=2**work, r=8, p=1).derive(typed)


def _derived(key: bytes, salt: bytes, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=purpose).derive(key)


def _proof(key: bytes, head: bytes) -> bytes:
    return hmac.digest(_derived(key, b"", b"header"), head, "sha256")


def _text(data: bytes) -> bytes:
    return base64.b64encode(data).rstrip(b"=")


def _bytes(text: bytes) -> bytes:
    data = base64.b64decode(text + b"=" * (-len(text) % 4))
    if _text(data) != text:
        raise Broken("its beginning is damaged")
    return data
