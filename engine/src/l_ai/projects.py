"""Projects: groups of chats with instructions, a model and connectors of their own."""

import json
import time
from typing import Any

from .chats import KEEP_DELETED, NotFound
from .hub import Hub
from .store import Store, new_id


class Projects:
    def __init__(self, store: Store, hub: Hub) -> None:
        self.store = store
        self.hub = hub

    def all(self) -> list[dict[str, Any]]:
        rows = self.store.all(
            "SELECT * FROM projects WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE, created_at"
        )
        return [_project(row) for row in rows]

    def find(self, id: str | None) -> dict[str, Any] | None:
        row = self.store.one("SELECT * FROM projects WHERE id = ? AND deleted_at IS NULL", id) if id else None
        return _project(row) if row else None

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

    def clear_deleted(self) -> None:
        self.store.run("DELETE FROM projects WHERE deleted_at < ?", time.time() - KEEP_DELETED)


def _project(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "instructions": row["instructions"],
        "model": row["model"],
        "connectors": json.loads(row["connectors"]) if row["connectors"] else None,  # None: all of them
    }
