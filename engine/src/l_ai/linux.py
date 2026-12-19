"""What only Linux has: the keyring, and ending our children with us."""

import sys

if sys.platform == "linux":
    import ctypes
    import os
    import signal
    from contextlib import closing
    from pathlib import Path

    import secretstorage
    from cryptography.fernet import Fernet
    from jeepney import DBusErrorResponse  # type: ignore[import-untyped]
    from secretstorage.exceptions import SecretStorageException

    from .vault import NoKeyring

    APP = "io.github.krkr8.l-ai"
    PATIENCE = 120  # seconds for the person to type the password of the keyring

    class Sealed:
        def __init__(self, name: str, key: bytes) -> None:
            self.name = name
            self._fernet = Fernet(key)

        def seal(self, secret: bytes) -> bytes:
            return self._fernet.encrypt(secret)

        def open(self, sealed: bytes) -> bytes:
            return self._fernet.decrypt(sealed)

    def keyring_box(install: str) -> Sealed:
        """One key in the keyring protects everything. The keyring itself stays small that way."""
        try:
            with closing(secretstorage.dbus_init()) as bus:
                keyring = secretstorage.get_default_collection(bus)
                if keyring.is_locked() and keyring.unlock(PATIENCE):
                    raise NoKeyring("the person didn't unlock the keyring")
                about = {"application": APP, "install": install}
                for item in keyring.search_items(about):
                    return Sealed("keyring", bytes(item.get_secret()))
                key = Fernet.generate_key()
                keyring.create_item("L-Ai", about, key)
                return Sealed("keyring", key)
        except (SecretStorageException, DBusErrorResponse, OSError, ValueError) as error:
            raise NoKeyring(str(error)) from error

    def file_box(path: Path) -> Sealed:
        try:
            return Sealed("file", path.read_bytes())
        except FileNotFoundError:
            key = Fernet.generate_key()
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
                file.write(key)
            return Sealed("file", key)

    _libc = ctypes.CDLL(None)

    def end_with_parent() -> None:
        """Runs in the new process, before its program starts: it gets a signal when the engine is gone."""
        _libc.prctl(1, signal.SIGKILL)
