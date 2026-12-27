"""The engine's own texts in every language."""

import re
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import Check, World
from l_ai import languages
from l_ai.desktop import WORDS
from l_ai.mainfile import OUTLINES, outline

Live = Callable[[Check], None]
ROOT = Path(__file__).parents[2]


def test_no_text_is_missing_or_left_in_english() -> None:
    for name, texts in languages.TEXTS.items():
        assert len(texts) == len(languages.LANGUAGES) and all(text.strip() for text in texts), name
        english, arabic, german = texts
        assert re.search(r"[ء-ي]", arabic), name
        assert not re.search(r"[ء-ي]", english + german), name
        assert german != english or len(english.split()) == 1, name  # "Web" and "Chat" are the same in both
        for text in (arabic, german):
            assert re.findall(r"\{\w+\}", english) == re.findall(r"\{\w+\}", text), name
    assert {f"tray.{name}" for name in WORDS} <= set(languages.TEXTS)
    # Every sentence that a person could get to see comes from the table.
    for file in (ROOT / "engine/src/l_ai").glob("*.py"):
        found = re.search(r"(?:PlainText|HTML)Response\(\s*f?\"[A-Z]", file.read_text("utf-8"))
        assert not found, f"{file.name}: {found and found.group()}"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows says it in another way")
@pytest.mark.parametrize(
    ("surroundings", "language"),
    [
        ({}, "en"),
        ({"LANG": "ar_IQ.UTF-8"}, "ar"),
        ({"LANG": "de_DE.UTF-8"}, "de"),
        ({"LANG": "de_AT.UTF-8", "LANGUAGE": "de_AT:en"}, "de"),
        ({"LANG": "fr_FR.UTF-8"}, "en"),
        ({"LANG": "fr_FR.UTF-8", "LANGUAGE": "fr:ar:en"}, "ar"),
        ({"LANG": "en_US.UTF-8", "LC_MESSAGES": "ar_EG.UTF-8"}, "ar"),
        ({"LANG": "ar_IQ.UTF-8", "LC_ALL": "C"}, "en"),
        ({"LANG": "C.UTF-8", "LANGUAGE": ""}, "en"),
    ],
)
def test_the_system_is_followed(monkeypatch: pytest.MonkeyPatch, surroundings: dict[str, str], language: str) -> None:
    for name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        monkeypatch.delenv(name, raising=False)
    for name, value in surroundings.items():
        monkeypatch.setenv(name, value)
    assert languages.of_the_system() == language


def test_another_language_reaches_the_tray_the_page_and_an_empty_main_file(live: Live) -> None:
    async def check(here: World) -> None:
        async def speak(language: str) -> None:
            (await here.http.patch("/api/settings", json={"language": language})).raise_for_status()

        await speak("ar")
        words = [told["desktop"]["words"] for told in here.shell if "desktop" in told][-1]
        assert words["quit"] == "إنهاء L-Ai" and set(words) == set(WORDS)
        start = await here.http.get("/")
        assert 'data-language="ar"' in start.text
        main = here.engine.main
        assert main.text == main.path.read_text("utf-8") == outline(here.engine.settings.say)
        assert main.text.startswith("# عنّي") and main.for_models() == ""
        # What somebody wrote stays in the language it was written in.
        main.save(main.text.replace("## ما أحبه", "## ما أحبه\n\nالشاي"), main.base)
        assert "الشاي" in main.for_models() and "اكتب هنا" not in main.for_models()
        await speak("en")
        assert "الشاي" in main.text
        assert (await here.http.patch("/api/settings", json={"language": "xx"})).status_code == 400

    live(check)


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows says it so")
def test_windows_is_followed(monkeypatch: pytest.MonkeyPatch) -> None:
    for code, language in ((0x0409, "en"), (0x0401, "ar"), (0x0407, "de"), (0x0C07, "de"), (0x040C, "en")):
        monkeypatch.setattr("ctypes.windll.kernel32.GetUserDefaultUILanguage", lambda code=code: code)
        assert languages.of_the_system() == language


def test_outlines_differ() -> None:
    assert len(set(OUTLINES)) == len(languages.LANGUAGES)
