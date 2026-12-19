"""Where keys are kept."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from l_ai.store import Store
from l_ai.vault import NoKeyring, Vault

linux = pytest.mark.skipif(sys.platform == "win32", reason="Windows always has a safe place")


@linux
def test_without_a_keyring_the_person_is_asked_first(tmp_path: Path) -> None:
    import asyncio

    store = Store(tmp_path)
    vault = Vault(store)
    with pytest.raises(NoKeyring):
        asyncio.run(vault.keep("a", "secret-key"))
    store.set("keys_in_file", True)
    asyncio.run(vault.keep("a", "secret-key"))
    assert asyncio.run(Vault(store).get("a")) == "secret-key"
    assert (tmp_path / "secrets.key").stat().st_mode & 0o777 == 0o600
    store.close()
    assert b"secret-key" not in b"".join(one.read_bytes() for one in tmp_path.iterdir() if one.is_file())


IN_KEYRING = """
import asyncio, sys
from pathlib import Path
from l_ai.store import Store
from l_ai.vault import Vault
store = Store(Path(sys.argv[1]))
asyncio.run(Vault(store).keep("a", "secret-key"))
assert asyncio.run(Vault(store).get("a")) == "secret-key"
assert store.one("SELECT box FROM secrets")["box"] == "keyring"
store.run("UPDATE settings SET value = '\\"another\\"' WHERE name = 'install'")
assert asyncio.run(Vault(store).get("a")) is None, "another data folder has a key of its own"
"""


@linux
@pytest.mark.skipif(not shutil.which("gnome-keyring-daemon"), reason="needs a keyring to try it with")
def test_a_keyring_protects_the_keys(tmp_path: Path) -> None:
    """With a keyring and a session bus of its own."""
    start = 'printf pass | gnome-keyring-daemon --unlock --components=secrets >/dev/null && exec "$@"'
    environment = {
        **{name: value for name, value in os.environ.items() if not name.startswith("DBUS")},
        **{name: str(tmp_path / "home") for name in ("HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME")},
    }
    (tmp_path / "home").mkdir(mode=0o700)
    (tmp_path / "data").mkdir()
    done = subprocess.run(
        ["dbus-run-session", "--", "sh", "-c", start, "sh", sys.executable, "-c", IN_KEYRING, str(tmp_path / "data")],
        env=environment, capture_output=True, text=True, timeout=30, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows")
def test_the_windows_account_protects_the_keys(tmp_path: Path) -> None:
    import asyncio

    store = Store(tmp_path)
    asyncio.run(Vault(store).keep("a", "secret-key"))
    assert asyncio.run(Vault(store).get("a")) == "secret-key"
    row = store.one("SELECT value FROM secrets")
    assert row
    assert b"secret-key" not in bytes(row["value"])
    store.close()
