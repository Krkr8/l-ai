"""Fills a new data folder for the page tests. Everything in it is invented."""

import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from l_ai.chats import Chats
from l_ai.hub import Hub
from l_ai.own.programs import PYTHON
from l_ai.own.speech import BUILD, PROGRAM
from l_ai.own.speech import MODEL as SPEECH
from l_ai.own.voice import BUILD as VOICE
from l_ai.own.voicing import FILES, LIBRARY
from l_ai.store import Store

KINDS = ["echo", "slow", "steady", "fast", "bursts", "rich", "thinking", "waits", "patient", "tools", "suggests", "doer", "speaks", "plays", "broken-json", "cut-off",
         "error-inside", "too-short", "empty", "wrong-key", "no-credit", "rate-limit", "overloaded"]  # fmt: skip
QUESTIONS = ["What should I plant on a shady balcony?", "Can you explain how tides work?", "كيف أتعلم الطبخ بسرعة؟",
             "Write a short note to thank a neighbour.", "Which of these two routes is shorter?"]  # fmt: skip
ANSWERS = [
    "Ferns, hostas and ivy do well without much sun.\n\n- **Ferns** like it moist\n- **Ivy** forgives almost "
    "everything\n\nWater them in the morning, and feed them once a month.",
    "The Moon pulls on the oceans, and the Earth turns below the bulge.\n\n1. High tide faces the Moon\n2. Another "
    "one is on the far side\n\n```python\nfor hour in range(0, 24, 6):\n    print(hour, 'high' if hour % 12 else 'low')\n```",
    "ابدأ بثلاث وصفات بسيطة وكررها حتى تتقنها.\n\nثم أضف وصفة جديدة كل أسبوع.",
    "| Route | Length | Time |\n|---|---|---|\n| Along the river | 4 km | 50 min |\n| Over the hill | 3 km | 55 min |",
]
TITLES = ["Plants for a shady balcony", "How tides work", "تعلم الطبخ", "A note for the neighbour", "Two routes",
          "Packing for a weekend", "Names for a sailing boat", "Why bread rises", "Learning the guitar"]  # fmt: skip

# Keys of nobody: the program between devices takes only what can be a key.
DEVICES = ["3b6a27bcceb6a42d62a3a8d02a6f0d73653215771de243a63ac048a18b59da29", "58" + "66" * 31]


def main() -> None:
    folder, address, plan = Path(sys.argv[1]), sys.argv[2], json.loads(sys.argv[3])
    folder.mkdir(parents=True, exist_ok=True)
    store = Store(folder)
    chats = Chats(store, Hub())
    if plan.get("fresh"):
        return  # as on the very first start

    def model(name: str, limit: int = 1_000_000) -> dict[str, object]:
        return {
            "name": name,
            "label": plan.get("labels", {}).get(name, name),
            "limit": limit,
            "sees": True,
            "away": False,
            "thinks": name == "thinking",
        }

    models = [*map(model, KINDS), model("small", 4096)]
    store.set(
        "sources", [{"id": "test", "kind": "address", "name": "Test", "address": f"{address}/v1", "models": models}]
    )
    store.set("welcomed", True)
    store.set("keys_in_file", True)
    if plan.get("model"):
        store.set("model", f"test/{plan['model']}")
    for name, value in plan.get("settings", {}).items():
        store.set(name, value)
    with store.together():
        for number, count in enumerate(plan.get("chats", [])):
            chat = chats.create(f"test/{plan['model']}")
            parent = None
            for index in range(count):
                person = index % 2 == 0
                text = (QUESTIONS if person else ANSWERS)[(index // 2 + number) % (5 if person else 4)]
                if person:
                    text = f"{text} ({index // 2 + 1})"
                parent = chats.add(chat, parent, "person" if person else "assistant", "done", [("text", text, None)])
            when = time.time() - (len(plan["chats"]) - number) * 3600
            store.run("UPDATE chats SET title = ?, updated_at = ? WHERE id = ?", TITLES[number % 9], when, chat)
    for text, seconds in plan.get("reminders", []):
        store.run(
            "INSERT INTO reminders (text, at, again, chat, created_at) VALUES (?, ?, '', NULL, ?)",
            text, f"{datetime.now() + timedelta(seconds=seconds):%Y-%m-%d %H:%M:%S}", time.time(),
        )  # fmt: skip
    for number, (name, ago) in enumerate(plan.get("devices", [])):
        now = time.time()
        store.run("INSERT INTO devices VALUES (?, ?, ?, ?)", DEVICES[number], name, now - 90_000, now - ago)
    if plan.get("programs"):  # as if what runs them had been downloaded. It isn't started
        there = folder / "programs" / PYTHON.name.removesuffix(".zip")
        there.mkdir(parents=True)
        (there / "python.wasm").touch()
    if said := plan.get("speech"):  # a stand-in for the program that hears words, which always hears these
        home = folder / "speech" / f"whisper-{BUILD}"
        home.mkdir(parents=True)
        (home.parent / SPEECH.name).touch()
        script = f"#!{sys.executable}\nimport sys, time\nsize = len(sys.stdin.buffer.read())\ntime.sleep(0.6)\n"
        (home / PROGRAM).write_text(f"{script}print({said!r} if size > 20_000 else '')\n", "utf-8")
        (home / PROGRAM).chmod(0o755)
    if plan.get("voice"):
        voice(folder / "voice", plan["voice"])
    store.close()


def voice(folder: Path, least: float) -> None:
    """A stand-in for what reads aloud. It hums for as long as the text would take, or for so many seconds when
    something is looked at meanwhile, and writes down what it got."""
    for path in (folder / f"sherpa-onnx-{VOICE}" / LIBRARY, folder / "supertonic-3" / FILES["vocoder"]):
        path.parent.mkdir(parents=True)
        path.touch()
    program = folder / "stand-in"
    program.write_text(f"""#!{sys.executable}
import array, io, json, math, struct, sys, wave
for line in sys.stdin.buffer:
    with open({str(folder / "asked")!r}, "a", encoding="utf-8") as asked:
        asked.write(line.decode())
    said = json.loads(line)
    seconds = max({least if least is not True else 0}, 0.2 + len(said["text"]) / 60)
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setparams((1, 2, 44100, 0, "NONE", ""))
        file.writeframes(array.array("h", (int(900 * math.sin(at / 40)) for at in range(int(44100 * seconds)))).tobytes())
    sound = b"L-AiADP1" + bytes(int(11025 * seconds)) if said["small"] else out.getvalue()
    sys.stdout.buffer.write(struct.pack("<I", len(sound)) + sound)
    sys.stdout.flush()
""", "utf-8")
    program.chmod(0o755)


main()
