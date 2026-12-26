"""Reading aloud: which language a text is in, what is said of it, and the process that says it."""

import array
import asyncio
import io
import math
import stat
import sys
import wave
from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import Check, World
from l_ai.own import voice
from l_ai.own.sound import PACKED, packed, unpacked
from l_ai.own.tongue import tongue
from l_ai.own.voice import LANGUAGES, sayable

Live = Callable[[Check], None]
SENTENCES = {
    "en": "The bread is ready when it sounds hollow.",
    "ar": "يكون الخبز جاهزا عندما يصبح لونه ذهبيا.",
    "de": "Das Brot ist fertig, wenn es hohl klingt.",
    "fr": "Le pain est prêt quand il sonne creux.",
    "es": "El pan está listo cuando suena hueco.",
    "it": "Il pane è pronto quando suona vuoto.",
    "pt": "O pão está pronto quando soa oco, e não antes.",
    "nl": "Het brood is klaar als het hol klinkt.",
    "sv": "Brödet är klart när det låter ihåligt.",
    "da": "Brødet er færdigt, når det lyder hult.",
    "pl": "Chleb jest gotowy, kiedy brzmi głucho.",
    "cs": "Chléb je hotový, když zní dutě.",
    "sk": "Chlieb je hotový, keď znie duto.",
    "sl": "Kruh je pečen, ko zveni votlo.",
    "hr": "Kruh je gotov kada zvuči šuplje.",
    "hu": "A kenyér akkor van kész, ha üregesen kong.",
    "ro": "Pâinea este gata când sună a gol.",
    "tr": "Ekmek, içi boş gibi ses çıkardığında hazır olur ve bir saat bekler.",
    "id": "Roti sudah matang jika bunyinya kosong saat diketuk.",
    "vi": "Bánh mì đã chín khi nghe tiếng rỗng.",
    "fi": "Leipä on valmis, kun se kumisee ontosti.",
    "et": "Leib on valmis, kui see kõlab õõnsalt.",
    "lv": "Maize ir gatava, kad tā skan dobji.",
    "lt": "Duona yra iškepusi, kai ji skamba tuščiai.",
    "ru": "Хлеб готов, когда он звучит глухо.",
    "uk": "Хліб готовий, коли він звучить глухо.",
    "bg": "Хлябът е готов, когато звучи кухо.",
    "el": "Το ψωμί είναι έτοιμο όταν ακούγεται κούφιο.",
    "hi": "रोटी तब तैयार होती है जब वह खोखली लगती है।",
    "ja": "パンは、たたくと軽い音がしたら焼き上がりです。",
    "ko": "빵은 두드렸을 때 속이 빈 소리가 나면 다 된 것입니다.",
}


@pytest.mark.parametrize("language", SENTENCES)
def test_the_language_of_a_text(language: str) -> None:
    assert tongue(SENTENCES[language]) == language


def test_every_language_of_the_voice_has_a_sentence() -> None:
    assert set(SENTENCES) == set(LANGUAGES)


def test_what_it_cannot_say_is_noticed() -> None:
    assert tongue("面包敲起来有空洞的声音就好了。") == "zh"
    assert tongue("نان وقتی آماده است که صدای توخالی بدهد. این کار یک ساعت طول می‌کشد") == "fa"
    assert tongue("הלחם מוכן כשהוא נשמע חלול") == "other"
    # A dialect of Arabic borrows letters, and is still Arabic.
    assert tongue("شگد يحتاج الخبز حتى يصير جاهز؟ باچر أسويه") == "ar"


def test_a_short_text_goes_by_what_stands_around_it() -> None:
    german = SENTENCES["de"]
    assert tongue("Basel", around=german) == tongue("12:30, 40 %", around=german) == "de"
    assert tongue("OpenAI", around=SENTENCES["ar"]) == "en", "those letters aren't read in Arabic"
    assert tongue("خبز", around=german) == "ar"
    assert tongue(SENTENCES["fr"], around=german) == "fr"
    assert tongue("Basel", usual="de") == tongue("40 %", around="Basel", usual="de") == "de"
    assert tongue("40 %", usual="ar") == "ar"
    assert tongue("Basel", usual="ar") == "en"


def test_only_what_can_be_said_is_said() -> None:
    assert sayable("Hello 👋🏽 there! ✅") == "Hello there!"
    assert sayable("A → B, 3 × 4 = 12") == "A, B, 3 × 4 = 12"
    assert sayable("See https://www.example.org/a/long?way=1#x.") == "See example.org."
    assert sayable("يوم **الاثنين**\n\nالساعة 8") == "يوم الاثنين\nالساعة 8"
    assert sayable("— 🎉 … *") == ""
    assert sayable("50 % off, 3.40 €, $5 and 12:30") == "50 % off, 3.40 €, $5 and 12:30"


def test_a_small_sound_is_the_same_again() -> None:
    tone = array.array("h", (int(9000 * math.sin(one / 9)) for one in range(4000))).tobytes()
    again = memoryview(unpacked(packed(tone))[44:]).cast("h")
    said = memoryview(tone).cast("h")
    assert packed(tone).startswith(PACKED)
    assert len(packed(tone)) == len(PACKED) + 2000
    assert sum(abs(one - other) for one, other in zip(again, said, strict=True)) / len(said) < 300


SAYS = """
import json, struct, sys, time
for line in sys.stdin.buffer:
    said = json.loads(line)
    if "ends" in said["text"]:
        sys.exit(3)
    answer = json.dumps({**said, "asked": sys.argv[1:]}).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(answer)) + answer)
    sys.stdout.flush()
"""


def stand_in(world: World, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = folder / "voice"
    program.write_text(f"#!{sys.executable}\n{SAYS}")
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("L_AI_VOICE", str(program))
    for path in (world.engine.voice.library, world.engine.voice.model):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_a_text_is_said(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(here: World) -> None:
        async def say(text: str, **more: object) -> dict[str, object]:
            answer = await here.http.post("/api/voice", json={"text": text, **more})
            return dict(answer.json()) if answer.content else {}

        state = (await here.http.get("/api/state")).json()["voice"]
        assert state["can"] and not state["ready"] and state["size"] > 130_000_000
        assert (await say("Hello"))["problem"] == "voice_missing"
        stand_in(here, tmp_path, monkeypatch)
        assert (await here.http.get("/api/state")).json()["voice"]["ready"]
        said = await say("The bread is ready 🍞")
        assert (said["text"], said["language"], said["voice"], said["small"]) == ("The bread is ready", "en", 0, False)
        await here.http.patch("/api/settings", json={"voice": 7})
        said = await say("Basel", around=SENTENCES["de"], small=True)
        assert (said["language"], said["voice"], said["small"]) == ("de", 7, True)
        assert (await say("Basel"))["language"] == here.engine.settings.language
        assert await say("🍞") == {}, "there is nothing to say"
        assert (await say("面包敲起来有空洞的声音就好了。"))["problem"] == "voice_language"
        assert (await say("a" * 2000))["problem"] == "too_big"
        assert (await say(3))["problem"] == "not_understood"  # type: ignore[arg-type]

        # It stays for the next sentence, ends when nobody needs it, and comes back after a mistake.
        first = here.engine.voice._process
        await say("Once more")
        assert first and here.engine.voice._process is first
        assert (await say("It ends here"))["problem"] == "voice_failed"
        assert first.returncode is not None
        monkeypatch.setattr(voice, "RESTS", 0.2)
        assert (await say("And again"))["text"] == "And again"
        second = here.engine.voice._process
        assert second and second is not first
        await asyncio.wait_for(second.wait(), 5)
        assert (await say("And again"))["text"] == "And again"

        await here.http.delete("/api/voice")
        assert not here.engine.voice.folder.exists()

    live(run)


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
def test_nobody_waits_for_what_nobody_wants_any_more(
    live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run(here: World) -> None:
        stand_in(here, tmp_path, monkeypatch)
        async with here.engine.voice._turn:  # it is still saying something else
            left = asyncio.create_task(here.http.post("/api/voice", json={"text": "Not this"}))
            await asyncio.sleep(0.2)
            left.cancel()
            await asyncio.sleep(0.1)
        await here.http.post("/api/voice", json={"text": "This"})
        assert here.engine.voice.said == 1

    live(run)


@pytest.mark.skipif(sys.platform != "linux", reason="only the window on Linux needs it")
def test_the_loudspeakers_of_this_computer(live: Live, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def run(here: World) -> None:
        assert not here.engine.speaker.can(), "tests never make a noise"
        out = io.BytesIO()
        with wave.open(out, "wb") as file:
            file.setnchannels(1)
            file.setsampwidth(2)
            file.setframerate(44_100)
            file.writeframes(b"ab" * 1000)
        assert (await here.http.post("/api/speaker", content=out.getvalue())).json()["problem"] == "no_speaker"
        player, heard = tmp_path / "player", tmp_path / "heard"
        player.write_text(
            f"#!{sys.executable}\nimport sys, time\nfrom pathlib import Path\n"
            f"Path({str(heard)!r}).write_text(' '.join(sys.argv[1:]) + ' ' + str(len(sys.stdin.buffer.read())))\n"
            f"time.sleep(60 if Path({str(tmp_path / 'long')!r}).exists() else 0)\n"
        )
        player.chmod(0o755)
        monkeypatch.setenv("L_AI_SPEAKER", str(player))
        assert (await here.http.post("/api/speaker", content=out.getvalue())).json() == {}
        assert heard.read_text() == "44100 2000"
        assert (await here.http.post("/api/speaker", content=b"noise")).json()["problem"] == "not_understood"
        (tmp_path / "long").touch()
        playing = asyncio.create_task(here.http.post("/api/speaker", content=out.getvalue()))
        await asyncio.sleep(0.3)
        assert not playing.done()
        await here.http.delete("/api/speaker")
        assert (await asyncio.wait_for(playing, 3)).json() == {}

    live(run)
