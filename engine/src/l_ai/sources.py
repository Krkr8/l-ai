"""Where models come from. A chat names its model as `source/model`."""

from typing import Any

from .models import Model
from .models.anthropic import Anthropic
from .models.openai import OpenAI
from .replies import NoModel
from .store import Store


class Sources:
    def __init__(self, store: Store) -> None:
        self.store = store

    def all(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = self.store.setting("sources", [])
        return found

    def find(self, name: str | None) -> Model:
        wanted = name or self.store.setting("model")
        if not wanted:
            raise NoModel
        source_id, _, model_name = wanted.partition("/")
        for source in self.all():
            if source["id"] != source_id:
                continue
            limit = next((one["limit"] for one in source["models"] if one["name"] == model_name), None)
            if limit is None:
                break
            if source["kind"] == "anthropic":
                return Anthropic(model_name, limit, "", address=source["address"])
            return OpenAI(source["address"], model_name, limit)
        raise NoModel(wanted)
