"""What a person can choose for the whole app, and what each choice may be."""

from collections.abc import Callable
from typing import Any

from .hub import Hub
from .store import Store

STYLES = ("graphite", "onyx", "emerald", "burgundy", "petrol", "cognac")
MODES = ("system", "light", "dark")


def _one_of(*allowed: str) -> Callable[[Any], bool]:
    return lambda value: value in allowed


def _name(value: Any) -> bool:
    return isinstance(value, str) and value == value.strip() and 0 < len(value) <= 40 and value.isprintable()


CHOICES: dict[str, tuple[Any, Callable[[Any], bool]]] = {
    "style": ("graphite", _one_of(*STYLES)),
    "mode": ("system", _one_of(*MODES)),
    "name": ("L-Ai", _name),
}


class NotAChoice(Exception):
    pass


class Settings:
    def __init__(self, store: Store, hub: Hub) -> None:
        self.store = store
        self.hub = hub

    def __getitem__(self, name: str) -> Any:
        default, fits = CHOICES[name]
        value = self.store.setting(name, default)
        return value if fits(value) else default

    def all(self) -> dict[str, Any]:
        return {name: self[name] for name in CHOICES}

    def look(self) -> dict[str, str]:
        """What the page has to know before it shows anything."""
        return {"data-style": self["style"], "data-mode": self["mode"]}

    def change(self, values: dict[str, Any]) -> None:
        for name, value in values.items():
            if name not in CHOICES or not CHOICES[name][1](value):
                raise NotAChoice(name)
        with self.store.together():
            for name, value in values.items():
                self.store.set(name, value)
        self.hub.tell("settings", settings=self.all())
