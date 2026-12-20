"""What L-Ai can fetch: a few models that were tried with it, and the program that runs model files.

Every file is pinned: the exact version, its size and its SHA-256.
"""

import platform
import sys
from dataclasses import dataclass
from typing import Any

from .computer import GB, Computer


@dataclass(frozen=True)
class File:
    name: str
    url: str
    size: int
    sha256: str


# --- models


@dataclass(frozen=True)
class Offer:
    id: str
    name: str
    maker: str
    licence: str
    page: str
    model: File
    eyes: File  # lets the model see pictures

    @property
    def size(self) -> int:
        return self.model.size + self.eyes.size

    @property
    def needs(self) -> int:
        """Memory while it runs, with a chat of normal length."""
        return self.size + 5 * GB // 4


def _qwen(size: str, commit: str, model: tuple[int, str], eyes: tuple[int, str]) -> Offer:
    page = f"https://huggingface.co/unsloth/Qwen3.5-{size}-GGUF"
    name = f"Qwen3.5-{size}"
    return Offer(
        name.lower(), name.replace("-", " "), "Alibaba Cloud", "Apache 2.0", page,
        File(f"{name}-Q4_K_M.gguf", f"{page}/resolve/{commit}/{name}-Q4_K_M.gguf", *model),
        File(f"mmproj-{name}-F16.gguf", f"{page}/resolve/{commit}/mmproj-F16.gguf", *eyes),
    )  # fmt: skip


OFFERS = (
    _qwen(
        "2B", "f6d5376be1edb4d416d56da11e5397a961aca8ae",
        (1280835840, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223"),
        (668227264, "7035e9cb8d7c6a9681d07eef9a364783e86ea4cd73faab2eabb4f43a101830c7"),
    ),
    _qwen(
        "4B", "e87f176479d0855a907a41277aca2f8ee7a09523",
        (2740937888, "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"),
        (672423616, "cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864"),
    ),
    _qwen(
        "9B", "3885219b6810b007914f3a7950a8d1b469d598a5",
        (5680522464, "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8"),
        (918166080, "f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f"),
    ),
)  # fmt: skip


def offer(id: str) -> Offer | None:
    return next((one for one in OFFERS if one.id == id), None)


def fit(one: Offer, computer: Computer) -> str:
    """`card`: runs fast on the graphics card. `memory`: runs, but slower. `no`: too large."""
    card = computer.best_card
    if card and card.memory >= one.needs:
        return "card"
    return "memory" if computer.memory >= one.needs + 4 * GB else "no"


def suggestion(computer: Computer, disk_free: int) -> Offer | None:
    """The largest one that still feels quick here."""
    room = [one for one in OFFERS if one.size + GB < disk_free]
    fast = [one for one in room if fit(one, computer) == "card"]
    if fast:
        return fast[-1]
    # Without a card of its own, a larger model would fit into the memory but write too slowly.
    slower = [one for one in room if fit(one, computer) == "memory" and one.id != "qwen3.5-9b"]
    return slower[-1] if slower else None


def offers(computer: Computer, disk_free: int) -> dict[str, Any]:
    best = suggestion(computer, disk_free)
    fits = {one.id: fit(one, computer) for one in OFFERS}
    for one in OFFERS:
        if best and one.size > best.size and fits[one.id] == "memory":
            fits[one.id] = "slow"
    return {
        "suggested": best.id if best else None,
        "offers": [
            {
                "id": one.id, "name": one.name, "maker": one.maker, "licence": one.licence, "page": one.page,
                "size": one.size, "fits": fits[one.id],
            }
            for one in OFFERS
        ],
    }  # fmt: skip


# --- llama.cpp, the program that runs model files

BUILD = "b13368"  # the build behind their stable release 1.2.0
RELEASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/"


def _program(name: str, size: int, sha256: str) -> File:
    return File(name, RELEASE + name, size, sha256)


PROGRAMS: dict[tuple[str, str], tuple[File, ...]] = {
    ("linux", "vulkan"): (
        _program(f"llama-{BUILD}-bin-ubuntu-vulkan-x64.tar.gz", 29003767,
                 "cf3808175fe69d93f2b5283a9585638603cb61a7b4e6bb7e03fc2f8994ebddd5"),
    ),
    ("linux", "cpu"): (
        _program(f"llama-{BUILD}-bin-ubuntu-x64.tar.gz", 24501903,
                 "20bc773e5520fd593df1cd7f51d9845f4b7e565296fbda940db739727358ba83"),
    ),
    ("linux", "cuda"): (
        _program(f"llama-{BUILD}-bin-ubuntu-cuda-12.8-x64.tar.gz", 242645820,
                 "ded84158a9ea5af84349398dee449a17ab266584a2aa77ddfd1cf8dd7729cf82"),
        _program(f"cudart-llama-{BUILD}-bin-ubuntu-cuda-12.8-x64.tar.gz", 594379620,
                 "c9bd3c9415eecbd5295e160845264d153e6715977be83b3469130d2900f5bc22"),
    ),
    ("win32", "vulkan"): (
        _program(f"llama-{BUILD}-bin-win-vulkan-x64.zip", 30696248,
                 "77549767d85ad0fa04d8c5823394baad7b24ee032e2f444b065c65d51e125a07"),
    ),
    ("win32", "cpu"): (
        _program(f"llama-{BUILD}-bin-win-cpu-x64.zip", 27446602,
                 "6ddc1b22f4d41c191097cb1474e6ccc64d76f006c2b178cb04c61e64cddc103f"),
    ),
    ("win32", "cuda"): (
        _program(f"llama-{BUILD}-bin-win-cuda-12.4-x64.zip", 389543210,
                 "3295675782a69300436556f588fc56c3bd09200c6c9a259aca1114c0bcd56654"),
        _program("cudart-llama-bin-win-cuda-12.4-x64.zip", 391443627,
                 "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6"),
    ),
}  # fmt: skip


def programs(variant: str) -> tuple[File, ...]:
    if platform.machine().lower() not in ("x86_64", "amd64"):
        return ()
    return PROGRAMS[("win32" if sys.platform == "win32" else "linux", variant)]
