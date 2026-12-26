"""Turns words into sound, in a process of its own: the library and the voice take 300 MB of memory, and nobody else
should wait while it speaks.

Used as `python -m l_ai.own.voicing <folder of the library> <folder of the voice>`. Each line of the input is one text,
as {"text", "language", "voice", "small"}. For each comes its length in four bytes, and a sound of that length.
"""

import array
import ctypes
import json
import os
import struct
import sys
from ctypes import POINTER, byref, c_char_p, c_float, c_int32, c_void_p
from pathlib import Path
from typing import Any

from .sound import SMALL_RATE, as_wave, packed

LIBRARY = Path("lib/sherpa-onnx-c-api.dll" if sys.platform == "win32" else "lib/libsherpa-onnx-c-api.so")
BESIDE = "onnxruntime.dll" if sys.platform == "win32" else "libonnxruntime.so"
VOICES = 10  # that come with it: five high ones, then five low ones
STEPS = 5  # with more it takes longer, and nobody hears a difference


def _structure(name: str, **fields: Any) -> type[ctypes.Structure]:
    return type(name, (ctypes.Structure,), {"_fields_": list(fields.items())})


def _others(name: str, kinds: str) -> type[ctypes.Structure]:
    """Of another kind of voice, which stays empty. Only its size matters: texts and numbers in the right order."""
    kind = {"t": c_char_p, "n": c_float, "i": c_int32}
    return _structure(name, **{f"of_{at}": kind[one] for at, one in enumerate(kinds)})


# As in `c-api.h` of sherpa-onnx 2.0.4.
FILES = {
    "duration_predictor": "duration_predictor.int8.onnx",
    "text_encoder": "text_encoder.int8.onnx",
    "vector_estimator": "vector_estimator.int8.onnx",
    "vocoder": "vocoder.int8.onnx",
    "tts_json": "tts.json",
    "unicode_indexer": "unicode_indexer.bin",
    "voice_style": "voice.bin",
}
Supertonic = _structure("Supertonic", **dict.fromkeys(FILES, c_char_p))
Model = _structure(
    "Model", vits=_others("Vits", "ttttnnnt"), num_threads=c_int32, debug=c_int32, provider=c_char_p,
    matcha=_others("Matcha", "tttttnnt"), kokoro=_others("Kokoro", "ttttnttt"), kitten=_others("Kitten", "ttttnt"),
    zipvoice=_others("Zipvoice", "ttttttnnnn"), pocket=_others("Pocket", "ttttttti"), supertonic=Supertonic,
)  # fmt: skip
Config = _structure(
    "Config", model=Model, rule_fsts=c_char_p, max_num_sentences=c_int32, rule_fars=c_char_p, silence_scale=c_float,
)  # fmt: skip
How = _structure(
    "How", silence_scale=c_float, speed=c_float, sid=c_int32, reference_audio=c_void_p, reference_audio_len=c_int32,
    reference_sample_rate=c_int32, reference_text=c_char_p, num_steps=c_int32, extra=c_char_p,
    phoneme_codepoints=c_void_p, phoneme_codepoints_lens=c_void_p, phoneme_codepoints_num_sentences=c_int32,
    tokens=c_void_p, tokens_lens=c_void_p, tokens_num_sentences=c_int32,
)  # fmt: skip
Audio = _structure("Audio", samples=POINTER(c_float), n=c_int32, sample_rate=c_int32)


class Voicing:
    def __init__(self, library: Path, voice: Path) -> None:
        # By its whole path and before the other one: Windows has an old one of the same name in its own folder.
        ctypes.CDLL(str((library / LIBRARY).with_name(BESIDE)), mode=ctypes.RTLD_GLOBAL)
        self.library = found = ctypes.CDLL(str(library / LIBRARY))
        found.SherpaOnnxCreateOfflineTts.restype = c_void_p
        found.SherpaOnnxCreateOfflineTts.argtypes = [POINTER(Config)]
        found.SherpaOnnxOfflineTtsGenerateWithConfig.restype = POINTER(Audio)
        found.SherpaOnnxOfflineTtsGenerateWithConfig.argtypes = [c_void_p, c_char_p, POINTER(How), c_void_p, c_void_p]
        found.SherpaOnnxDestroyOfflineTtsGeneratedAudio.argtypes = [POINTER(Audio)]
        config: Any = Config()
        for name, file in FILES.items():
            setattr(config.model.supertonic, name, file.encode())
        config.model.num_threads = min(4, max(2, (os.cpu_count() or 4) // 2))  # with more, a laptop only gets slower
        config.model.provider = b"cpu"
        config.max_num_sentences = 1
        os.chdir(voice)  # it can't open a path with letters that aren't English on Windows
        self.voice = found.SherpaOnnxCreateOfflineTts(byref(config))
        if not self.voice:
            raise SystemExit(4)

    def say(self, text: str, language: str, voice: int, small: bool) -> bytes:
        how: Any = How(silence_scale=0.2, speed=1.0, sid=voice, num_steps=STEPS)
        how.extra = json.dumps({"lang": language}).encode()
        audio = self.library.SherpaOnnxOfflineTtsGenerateWithConfig(
            self.voice, text.encode(errors="ignore"), byref(how), None, None
        )
        if not audio:  # nothing in it can be said
            return b""
        rate, heard = audio.contents.sample_rate, audio.contents.samples[: audio.contents.n]
        self.library.SherpaOnnxDestroyOfflineTtsGeneratedAudio(audio)
        if small:
            step = rate // SMALL_RATE
            heard = [sum(heard[at : at + step]) / step for at in range(0, len(heard) - step + 1, step)]
        samples = array.array("h", (int(max(-1.0, min(1.0, one)) * 32767) for one in heard)).tobytes()
        return packed(samples) if small else as_wave(samples, rate)


def main() -> None:
    voicing = Voicing(Path(sys.argv[1]), Path(sys.argv[2]))
    out = sys.stdout.buffer
    for line in sys.stdin.buffer:
        sound = voicing.say(**json.loads(line))
        out.write(struct.pack("<I", len(sound)) + sound)
        out.flush()


if __name__ == "__main__":
    main()
