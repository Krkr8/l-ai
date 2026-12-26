import sqlite3
from pathlib import Path

import pytest

from l_ai.chats import PATH
from l_ai.hub import Hub
from l_ai.store import MadeByNewerVersion, Store, migrations


def test_a_migration_makes_a_backup_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = Store(tmp_path)
    store.set("color", "green")
    store.close()
    steps = [*migrations(), "CREATE TABLE more (id INTEGER);"]
    monkeypatch.setattr("l_ai.store.migrations", lambda: steps)
    store = Store(tmp_path)
    store.run("INSERT INTO more VALUES (1)")
    assert store.setting("color") == "green"
    store.close()
    backup = sqlite3.connect(tmp_path / "before-updates" / f"before-{len(steps):04}.db")
    assert backup.execute("SELECT value FROM settings").fetchone() == ('"green"',)
    backup.close()


def test_a_migration_that_fails_changes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    Store(tmp_path).close()
    good = migrations()
    monkeypatch.setattr(
        "l_ai.store.migrations", lambda: [*good, "CREATE TABLE more (id INTEGER); SELECT * FROM nothing;"]
    )
    with pytest.raises(sqlite3.Error):
        Store(tmp_path)
    monkeypatch.setattr("l_ai.store.migrations", lambda: good)
    store = Store(tmp_path)
    assert store.one("SELECT 1 FROM sqlite_master WHERE name = 'more'") is None
    store.close()


def test_newer_data_is_left_alone(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.run("PRAGMA user_version = 999")
    store.close()
    with pytest.raises(MadeByNewerVersion):
        Store(tmp_path)


def test_the_hub_knows_when_it_cannot_catch_up() -> None:
    hub = Hub()
    for number in range(6000):
        hub.tell("test", number=number)
    assert hub._missed(hub.now) == []
    assert hub._missed(f"{hub.run}-5990") is not None
    assert len(hub._missed(f"{hub.run}-5990") or []) == 10
    assert hub._missed(f"{hub.run}-10") is None
    assert hub._missed("other-5990") is None
    assert hub._missed("") is None
    assert hub._missed(f"{hub.run}-6001") is None


def test_a_chat_is_read_without_going_through_all_the_others(tmp_path: Path) -> None:
    store = Store(tmp_path)
    steps = [row["detail"] for row in store.all(f"EXPLAIN QUERY PLAN {PATH} SELECT id FROM path", "x")]
    assert not [step for step in steps if "AUTOMATIC" in step], "an index is made for this one question each time"
    # Deleting a message looks for those below it in the same way.
    assert store.one("SELECT 1 FROM pragma_index_list('messages') WHERE name = 'messages_by_parent'")
    store.close()
