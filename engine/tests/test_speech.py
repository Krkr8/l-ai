"""Speaking instead of typing: what is heard, and what is refused before anything is made up."""

import array
import asyncio
import math
import stat
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import Check, World
from l_ai.own import speech
from l_ai.own.sound import PACKED, RATE, as_wave, unpacked
from l_ai.own.speech import MODEL, PROGRAM, CantHear, check, tidy

Live = Callable[[Check], None]


PACKED_TONE = (  # what the page makes of the first samples of tone(1). It has the same in a test
    "707777770501808090989abbbcbcbccbbabbbbab9a88214435444334334432322323120199bccdbcccbbbcbc"
    "bbacabab9a09104235443434432433332422120190bacdbcbdbccbcbbbbbacaba98918314553533334343334"
)


def tone(seconds: float, loud: float = 0.3) -> bytes:
    count = int(seconds * RATE)
    return array.array("h", (int(32767 * loud * math.sin(at / 9)) for at in range(count))).tobytes()


def program(path: Path, lines: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\nimport sys\n{lines}\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_what_isnt_words_is_left_out() -> None:
    assert tidy(" Hello there.\n [BLANK_AUDIO] (music playing)\n How are you?\n") == "Hello there. How are you?"
    assert tidy("♪ la la ♪ *sighs*") == ""
    assert tidy(" مرحبًا، كيف الحال؟ ") == "مرحبًا، كيف الحال؟"


def test_silence_and_other_files_are_refused() -> None:
    check(as_wave(tone(1)))
    check(as_wave(bytes(4 * RATE) + tone(0.3)))
    check(as_wave(tone(0.5, 0.0003) + tone(1, 0.002)))  # a quiet voice in a quiet room
    for quiet in (b"", bytes(RATE), tone(2, 0.002), tone(1, 0.0004)):
        with pytest.raises(CantHear, match="speech_silent"):
            check(as_wave(quiet))
    with pytest.raises(CantHear, match="not_understood"):
        check(b"not a recording")


def test_a_recording_from_a_slow_way_is_the_same_again() -> None:
    made = bytes.fromhex(PACKED_TONE)
    samples = memoryview(unpacked(PACKED + made)[44:]).cast("h")
    said = memoryview(tone(1)).cast("h")
    assert len(samples) == 2 * len(made)
    assert max(abs(one - other) for one, other in list(zip(samples, said, strict=False))[40:]) < 600
    check(unpacked(PACKED + made * 40))
    with pytest.raises(CantHear, match="speech_silent"):
        check(unpacked(PACKED))


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_a_recording_becomes_words(live: Live) -> None:
    async def run(here: World) -> None:
        async def said(content: bytes) -> str:
            answer = (await here.http.post("/api/speech", content=content)).json()
            return str(answer.get("text") or answer["problem"])

        state = (await here.http.get("/api/state")).json()["speech"]
        assert state["can"] and not state["ready"] and state["size"] > 250_000_000
        assert await said(as_wave(tone(1))) == "speech_missing"
        hears = "print(len(sys.stdin.buffer.read()), 'bytes', 'auto' in sys.argv, '[MUSIC]')"
        program(here.engine.speech.home / PROGRAM, hears)
        (here.engine.speech.folder / MODEL.name).touch()
        assert (await here.http.get("/api/state")).json()["speech"]["ready"]
        assert await said(as_wave(tone(1))) == f"{2 * RATE + 44} bytes True"
        assert await said(as_wave(bytes(RATE))) == "speech_silent"
        assert await said(bytes(11_000_000)) == "too_big"
        program(here.engine.speech.home / PROGRAM, "sys.exit(3)")
        assert await said(as_wave(tone(1))) == "speech_failed"
        program(here.engine.speech.home / PROGRAM, "print(sys.argv[sys.argv.index('--language') + 1])")
        await here.http.patch("/api/settings", json={"speech": "ar"})
        assert await said(as_wave(tone(1))) == "ar"
        # On Windows it can't open a path with letters that the system isn't set up for, so it gets no whole path.
        model = "import os; model = sys.argv[sys.argv.index('--model') + 1]; print(model, os.path.isfile(model))"
        program(here.engine.speech.home / PROGRAM, model)
        assert await said(as_wave(tone(1))) == f"../{MODEL.name} True"
        await here.http.delete("/api/speech")
        assert not here.engine.speech.folder.exists()

    live(run)


@pytest.mark.skipif(sys.platform != "linux", reason="only the window on Linux needs it")
def test_the_microphone_of_this_computer(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(here: World) -> None:
        async def ask(on: bool) -> bytes:
            return (await here.http.post("/api/microphone", json={"on": on})).content

        assert b"no_microphone" in await ask(True)
        recorder = tmp_path / "recorder"
        monkeypatch.setenv("L_AI_MICROPHONE", str(recorder))
        program(recorder, "import time\nsys.stdout.buffer.write(b'ab' * 5000)\nsys.stdout.flush()\ntime.sleep(60)")
        assert await ask(True) == b"{}"
        heard = here.engine.microphone._process
        await asyncio.sleep(0.2)
        level = (await here.http.get("/api/microphone")).json()["level"]
        assert 0.7 < level < 0.8, "how loud 0x6261 is"
        assert await ask(False) == as_wave(b"ab" * 5000)
        assert heard and heard.returncode is not None, "nothing listens any more"
        assert await ask(False) == as_wave(b"")
        program(recorder, "sys.exit(1)")
        assert b"no_microphone" in await ask(True)
        monkeypatch.setattr(speech, "LONGEST", 1)
        program(recorder, "import time\ntime.sleep(60)")
        await ask(True)
        heard = here.engine.microphone._process
        assert heard
        await asyncio.wait_for(heard.wait(), 5)
        monkeypatch.setattr(speech, "LONGEST", 60)
        monkeypatch.setattr(speech, "FORGOTTEN", 1)  # the window was closed
        await ask(True)
        heard = here.engine.microphone._process
        assert heard
        await asyncio.wait_for(heard.wait(), 5)

    live(run)
