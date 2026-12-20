"""The database: one SQLite file, changed step by step through numbered migrations."""

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path
from typing import Any

from .words import plain

KEEP_BACKUPS = 3


class MadeByNewerVersion(Exception):
    """The data was last used by a newer L-Ai. Opening it could damage it."""


def new_id() -> str:
    return secrets.token_hex(8)


def migrations() -> list[str]:
    folder = resources.files(__package__).joinpath("migrations")
    files = sorted(entry.name for entry in folder.iterdir() if entry.name.endswith(".sql"))
    assert files == [f"{number:04}.sql" for number in range(1, len(files) + 1)], files
    return [folder.joinpath(name).read_text("utf-8") for name in files]


class Store:
    """Used from one thread only. Every write is on the disk before anyone is told about it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.path = folder / "l-ai.db"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("plain", 1, plain, deterministic=True)
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute("PRAGMA synchronous = NORMAL")
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.execute("PRAGMA busy_timeout = 5000")
        self._migrate(migrations())

    def _migrate(self, steps: list[str]) -> None:
        version: int = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > len(steps):
            self.db.close()
            raise MadeByNewerVersion(f"data version {version}, this L-Ai knows {len(steps)}")
        for number in range(version + 1, len(steps) + 1):
            if version:
                self._back_up(f"before-{number:04}.db")
            self.db.execute("PRAGMA foreign_keys = OFF")
            try:
                self.db.executescript(f"BEGIN;\n{steps[number - 1]}\nPRAGMA user_version = {number};\nCOMMIT;")
            except sqlite3.Error:
                if self.db.in_transaction:
                    self.db.execute("ROLLBACK")
                raise
            finally:
                self.db.execute("PRAGMA foreign_keys = ON")

    def _back_up(self, name: str) -> None:
        folder = self.folder / "before-updates"
        folder.mkdir(exist_ok=True)
        unfinished = folder / f"{name}.part"
        unfinished.unlink(missing_ok=True)
        copy = sqlite3.connect(unfinished)
        try:
            self.db.backup(copy)
        finally:
            copy.close()
        unfinished.replace(folder / name)
        for old in sorted(folder.glob("before-*.db"))[:-KEEP_BACKUPS]:
            old.unlink()

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def together(self) -> Iterator[None]:
        """Everything inside happens, or nothing does."""
        if self.db.in_transaction:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.db.execute("COMMIT")

    def run(self, sql: str, *values: Any) -> sqlite3.Cursor:
        return self.db.execute(sql, values)

    def run_surely(self, sql: str, *values: Any) -> sqlite3.Cursor:
        """Also survives a power cut right after it. That takes a moment longer."""
        self.db.execute("PRAGMA synchronous = FULL")
        try:
            return self.run(sql, *values)
        finally:
            self.db.execute("PRAGMA synchronous = NORMAL")

    def one(self, sql: str, *values: Any) -> sqlite3.Row | None:
        row: sqlite3.Row | None = self.db.execute(sql, values).fetchone()
        return row

    def all(self, sql: str, *values: Any) -> list[sqlite3.Row]:
        return self.db.execute(sql, values).fetchall()

    def setting(self, name: str, default: Any = None) -> Any:
        row = self.one("SELECT value FROM settings WHERE name = ?", name)
        return json.loads(row["value"]) if row else default

    def set(self, name: str, value: Any) -> None:
        self.run("INSERT OR REPLACE INTO settings (name, value) VALUES (?, ?)", name, json.dumps(value))
