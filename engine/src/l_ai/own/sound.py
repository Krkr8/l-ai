"""Sound on its way between the page and this computer: as a plain file, or a quarter as large for a slow way."""

import array
import io
import wave

RATE = 16_000  # samples in a second of what is spoken into the microphone
SMALL_RATE = 22_050  # of what is read aloud on a slow way. The page counts on it
PACKED = b"L-AiADP1"
_TURNS = (-1, -1, -1, -1, 2, 4, 6, 8)


def _steps() -> list[int]:
    steps = [7]
    while len(steps) < 89:
        steps.append(min(32767, steps[-1] * 11 // 10 + 1))
    return steps


def _moved(four: int, last: int, at: int, steps: list[int]) -> tuple[int, int]:
    moved = (2 * (four & 7) + 1) * steps[at] // 8
    last = max(-32768, last - moved) if four & 8 else min(32767, last + moved)
    return last, min(88, max(0, at + _TURNS[four & 7]))


def packed(samples: bytes) -> bytes:
    """Each half byte says how far the next sample is away, in steps that grow and shrink with the sound (ADPCM). The
    page has the same two in `sound.ts`."""
    steps, last, at, fours = _steps(), 0, 0, bytearray()
    for sample in memoryview(samples[: len(samples) // 2 * 2]).cast("h"):
        away = sample - last
        four = min(7, abs(away) * 4 // steps[at]) | (8 if away < 0 else 0)
        last, at = _moved(four, last, at, steps)
        fours.append(four)
    if len(fours) % 2:
        fours.append(0)
    return PACKED + bytes(one | other << 4 for one, other in zip(fours[::2], fours[1::2], strict=True))


def unpacked(small: bytes, rate: int = RATE) -> bytes:
    steps, last, at, samples = _steps(), 0, 0, array.array("h")
    for two in small[len(PACKED) :]:
        for four in (two & 15, two >> 4):
            last, at = _moved(four, last, at, steps)
            samples.append(last)
    return as_wave(samples.tobytes(), rate)


def as_wave(samples: bytes, rate: int = RATE) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(samples[: len(samples) // 2 * 2])
    return out.getvalue()
