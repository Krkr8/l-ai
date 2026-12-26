"""Projects: groups of chats with instructions, files, a model and connectors of their own."""

import json
import time
from typing import Any

from .chats import NotFound
from .files import Files
from .hub import Hub
from .store import Store, new_id

MOST_FILES = 20  # in one project


class CantAdd(Exception):
    """This file can't belong to a project. The page has the words for [code]."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Projects:
    def __init__(self, store: Store, hub: Hub, files: Files) -> None:
        self.store = store
        self.hub = hub
        self.files = files

    def all(self) -> list[dict[str, Any]]:
        rows = self.store.all(
            "SELECT * FROM projects WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE, created_at"
        )
        return [self._project(row) for row in rows]

    def find(self, id: str | None) -> dict[str, Any] | None:
        row = self.store.one("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", id) if id else None
        return self._project(row) if row else None

    def get(self, id: str) -> dict[str, Any]:
        if found := self.find(id):
            return found
        raise NotFound(id)

    def tell(self, id: str) -> None:
        self.hub.tell("project", project=self.get(id))

    def create(self, name: str) -> dict[str, Any]:
        id, now = new_id(), time.time()
        self.store.run(
            "INSERT INTO projects (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)", id, name, now, now
        )
        self.tell(id)
        return self.get(id)

    def change(self, id: str, **values: Any) -> None:
        self.get(id)
        assert values and values.keys() <= {"name", "instructions", "model", "connectors"}, values
        if values.get("connectors") is not None:
            values["connectors"] = json.dumps(values["connectors"])
        names = ", ".join(f"{name} = ?" for name in values)
        self.store.run(f"UPDATE projects SET {names}, updated_at = ? WHERE id = ?", *values.values(), time.time(), id)
        self.tell(id)

    def delete(self, id: str) -> None:
        """Its chats stay. They know where they belong, in case the project is taken back."""
        self.get(id)
        self.store.run("UPDATE projects SET deleted_at = ? WHERE id = ?", time.time(), id)
        self.hub.tell("project_gone", project=id)

    def restore(self, id: str) -> None:
        self.store.run("UPDATE projects SET deleted_at = NULL WHERE id = ?", id)
        self.tell(id)

    # --- its files

    def add_file(self, id: str, file: str) -> None:
        self.take_file(id, file)
        self.tell(id)

    def take_file(self, id: str, file: str) -> None:
        self.get(id)
        row = self.files.row(file)
        if not row["text"].strip():
            raise CantAdd("no_words")  # models see pictures only next to a message
        there = self._files(id)
        if any(one["hash"] == row["hash"] for one in there):
            return  # the same file once more
        if len(there) >= MOST_FILES:
            raise CantAdd("too_many_files")
        self.store.run("INSERT INTO project_files (project, file, added_at) VALUES (?, ?, ?)", id, file, time.time())

    def remove_file(self, id: str, file: str) -> None:
        self.get(id)
        self.store.run("DELETE FROM project_files WHERE project = ? AND file = ?", id, file)
        self.files.let_go(file)
        self.tell(id)

    def _files(self, id: str) -> list[Any]:
        return self.store.all(
            "SELECT file, hash FROM project_files JOIN files ON files.id = file WHERE project = ? "
            "ORDER BY added_at, project_files.rowid",
            id,
        )

    def _project(self, row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "instructions": row["instructions"],
            "model": row["model"],
            "connectors": json.loads(row["connectors"]) if row["connectors"] else None,  # None: all of them
            "files": [self.files.brief(one["file"]) for one in self._files(row["id"])],
        }
