"""What a person can choose for the whole app, and what each choice may be."""

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import languages
from .hub import Hub
from .own.voicing import VOICES
from .store import Store

STYLES = ("graphite", "onyx", "emerald", "burgundy", "petrol", "cognac")
MODES = ("system", "light", "dark")


def _one_of(*allowed: str | int) -> Callable[[Any], bool]:
    # 1 is True and 0 is False in Python, but not for a person.
    return lambda value: any(value == one and type(value) is type(one) for one in allowed)


def _name(value: Any) -> bool:
    return isinstance(value, str) and value == value.strip() and 0 < len(value) <= 40 and value.isprintable()


def _text_or_nothing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and 0 < len(value) <= 300)


def _keys_or_nothing(value: Any) -> bool:
    """Keys that other programs don't need for typing: Ctrl, Alt or Super with one more."""
    return value is None or (isinstance(value, str) and KEYS.fullmatch(value) is not None)


def _folder_or_nothing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and Path(value).is_absolute() and Path(value).is_dir())


KEYS = re.compile(
    r"(?=.*(?:Ctrl|Alt|Super))(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:Super\+)?"
    r"(?:[A-Z0-9]|Space|F[1-9]|F1[0-2]|Home|End|Insert|Period|Comma|Slash|Semicolon|Quote|Minus|Equal)"
)
# Of those that the model for speech hears well enough.
SPOKEN = (
    "en",
    "ar",
    "de",
    "es",
    "fr",
    "it",
    "pt",
    "nl",
    "tr",
    "fa",
    "ur",
    "hi",
    "ru",
    "uk",
    "pl",
    "sv",
    "zh",
    "ja",
    "ko",
)
CHOICES: dict[str, tuple[Any, Callable[[Any], bool]]] = {
    "language": ("system", _one_of("system", *languages.LANGUAGES)),
    "style": ("graphite", _one_of(*STYLES)),
    "mode": ("system", _one_of(*MODES)),
    "zoom": (100, _one_of(80, 90, 100, 110, 125, 150, 175, 200)),  # how large the window of the desktop app shows all
    "name": ("L-Ai", _name),
    "welcomed": (False, _one_of(True, False)),
    "model": (None, _text_or_nothing),
    "speech": ("auto", _one_of("auto", *SPOKEN)),  # what the person speaks into the microphone
    "voice": (0, _one_of(*range(VOICES))),  # which one reads aloud
    "graphics": ("auto", _one_of("auto", "vulkan", "cuda", "cpu")),
    "rest_after": (15, _one_of(0, 5, 15, 30, 60)),  # minutes until an unused model leaves the memory; 0: never
    # How many tokens of a chat a model on this computer holds; 0: as many as fit well
    "room": (0, _one_of(0, 8192, 16_384, 32_768, 65_536, 131_072)),
    "models_folder": (None, _folder_or_nothing),
    "cloud_known": (False, _one_of(True, False)),  # whether the person was told what a cloud model means
    "main_to_clouds": (False, _one_of(True, False)),  # whether cloud models get the main file too
    "notify": (True, _one_of(True, False)),  # whether scheduled messages show up on the desktop
    "shortcut": ("Ctrl+Alt+Space", _keys_or_nothing),  # brings the quick box
    "keep_running": (True, _one_of(True, False)),  # when the window is closed
    "start_with_system": (False, _one_of(True, False)),
    "look_for_updates": (True, _one_of(True, False)),
    "keys_in_file": (False, _one_of(True, False)),
    "backup_folder": (None, _folder_or_nothing),  # None: "L-Ai backups" in the documents of the person
    "weekly_backups": (False, _one_of(True, False)),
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
        look = {"data-style": self["style"], "data-mode": self["mode"], "data-language": self["language"]}
        return look if self["welcomed"] else {**look, "data-first": "yes"}

    @property
    def language(self) -> str:
        chosen = self["language"]
        return languages.of_the_system() if chosen == "system" else str(chosen)

    def say(self, name: str, /, **values: str) -> str:
        """One of the engine's own texts, in the language of the person."""
        return languages.text(self.language, name, **values)

    def change(self, values: dict[str, Any]) -> None:
        for name, value in values.items():
            if name not in CHOICES or not CHOICES[name][1](value):
                raise NotAChoice(name)
        with self.store.together():
            for name, value in values.items():
                self.store.set(name, value)
        self.hub.tell("settings", settings=self.all())
