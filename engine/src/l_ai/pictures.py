"""Pictures that somebody else made, as a connector sends them: turned into small PNG or JPEG pictures that every page
and every model can show.

A picture can be built to break the program that opens it, so this happens in a process of its own, without anything it
could reach.
"""

import asyncio
import contextlib
import io
import sys
from typing import TYPE_CHECKING

from .children import dependent, limit_memory

if TYPE_CHECKING:
    from PIL import Image

LARGEST_SIDE = 1600  # dots. Enough to read the text on it, and small enough for a model
MOST = 4  # in one answer
MOST_DOTS = 60_000_000
SECONDS = 20
KINDS = ("PNG", "JPEG", "WEBP", "GIF", "BMP")  # the others are rare, and their readers are less tried


async def safe(data: bytes) -> bytes | None:
    """The same picture, or nothing when it can't be opened."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-m", "l_ai.pictures",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        **dependent(),
    )  # fmt: skip
    out = b""
    try:
        with contextlib.suppress(TimeoutError, ConnectionError):
            async with asyncio.timeout(SECONDS):
                out, _ = await process.communicate(data)
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()
    return out or None


def smaller(picture: "Image.Image") -> bytes:
    from PIL import Image

    if picture.has_transparency_data:  # drawn for a white page, as most of them are
        picture = picture.convert("RGBA")
        picture = Image.alpha_composite(Image.new("RGBA", picture.size, "white"), picture)
    picture = picture.convert("RGB")
    picture.thumbnail((LARGEST_SIDE, LARGEST_SIDE))
    out = io.BytesIO()
    picture.save(out, "PNG", optimize=True)
    if out.tell() > 2_000_000:  # a photo
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=88)
    return out.getvalue()


if __name__ == "__main__":
    limit_memory()
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(sys.stdin.buffer.read()), formats=KINDS) as found:
        if found.width * found.height > MOST_DOTS:
            sys.exit(1)
        sys.stdout.buffer.write(smaller(ImageOps.exif_transpose(found)))
