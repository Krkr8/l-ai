"""Reads a PDF. Runs as a program of its own, so that a broken or hostile file can't harm the engine.

`python -m l_ai.pdf file folder` writes one line of JSON for each page, and pictures of scanned pages into the folder.
"""

import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

import pypdfium2  # type: ignore[import-untyped]

MOST_PAGES = 3000
MOST_PICTURES = 10  # a model can't look at more of them in one go anyway
LONG_SIDE = 1400  # pixels
FEW = 25  # letters on a page that is really a picture


def png(pixels: bytes, width: int, height: int, stride: int, channels: int) -> bytes:
    """Writes a picture without a library for pictures."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + pixels[row * stride : row * stride + width * channels] for row in range(height))
    head = struct.pack(">IIBBBBB", width, height, 8, 0 if channels == 1 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b"")


def say(**what: Any) -> None:
    sys.stdout.buffer.write(json.dumps(what).encode() + b"\n")
    sys.stdout.buffer.flush()


def limit_memory() -> None:
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (3 << 30, 3 << 30))


def read(path: Path, folder: Path) -> None:
    try:
        document = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        say(problem="locked" if "password" in str(error).lower() else "broken")
        return
    say(pages=len(document))
    pictures = 0
    for number in range(min(len(document), MOST_PAGES)):
        try:
            page = document[number]
            words = page.get_textpage()
            text = words.get_text_bounded().replace("\r\n", "\n").replace("\r", "\n").replace("\x02", "")
            words.close()
        except pypdfium2.PdfiumError:
            say(text="")
            continue
        picture = None
        if len("".join(text.split())) < FEW and pictures < MOST_PICTURES:
            scale = min(LONG_SIDE / max(page.get_width(), page.get_height(), 1), 4)
            image = page.render(scale=scale, grayscale=True)
            picture = f"{number}.png"
            (folder / picture).write_bytes(png(bytes(image.buffer), image.width, image.height, image.stride, 1))
            image.close()
            pictures += 1
        page.close()
        say(text=text, picture=picture)


if __name__ == "__main__":
    limit_memory()
    read(Path(sys.argv[1]), Path(sys.argv[2]))
