"""Reading model files, finding them, and what is suggested for which computer."""

import sys
from pathlib import Path

import pytest

from files import gguf
from l_ai import catalog
from l_ai.computer import GB, Card, Computer
from l_ai.gguf import NotAModel, eyes_for, for_the_card, is_first, note, read
from l_ai.sources import drives, look_into


def test_a_model_file_says_what_it_is(tmp_path: Path) -> None:
    about = read(gguf(tmp_path / "a.gguf", "Small Thing", 4096))
    assert (about.name, about.limit, about.eyes, about.thinks) == ("Small Thing", 4096, False, True)
    assert read(gguf(tmp_path / "b.gguf", kind="clip")).eyes


@pytest.mark.parametrize("content", [b"", b"GGUF", b"PK\3\4" + bytes(100), b"GGUF" + b"\xff" * 100])
def test_other_files_are_no_models(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "a.gguf"
    path.write_bytes(content)
    with pytest.raises(NotAModel):
        read(path)


def test_the_part_that_sees_is_found_next_to_the_model(tmp_path: Path) -> None:
    model, eyes = gguf(tmp_path / "Robin-4B-Q4_K_M.gguf"), gguf(tmp_path / "mmproj-F16.gguf", kind="clip")
    assert eyes_for(model) == eyes
    other = gguf(tmp_path / "Wren-2B-Q4_K_M.gguf")
    assert eyes_for(model) is None  # whose is it?
    named = gguf(tmp_path / "mmproj-Wren-2B-F16.gguf", kind="clip")
    assert (eyes_for(other), eyes_for(model)) == (named, None)


def test_only_the_first_part_counts() -> None:
    assert is_first(Path("a.gguf"))
    assert is_first(Path("a-00001-of-00003.gguf"))
    assert not is_first(Path("a-00002-of-00003.gguf"))


def test_a_folder_shows_folders_and_models(tmp_path: Path) -> None:
    (tmp_path / "More").mkdir()
    (tmp_path / ".hidden").mkdir()
    (tmp_path / "notes.txt").write_text("no model")
    gguf(tmp_path / "a.gguf")
    found = look_into(str(tmp_path))
    assert [one["name"] for one in found["folders"]] == ["More"]
    assert [one["name"] for one in found["files"]] == ["a.gguf"]
    assert found["parent"] == str(tmp_path.parent)


@pytest.mark.parametrize(
    ("memory", "card", "disk", "expected"),
    [
        (32, 24, 500, "gemma-4-26b"),
        (32, 16, 500, "qwen3.5-9b"),  # the largest only just fits there
        (32, 24, 10, "qwen3.5-9b"),
        (32, 12, 500, "qwen3.5-9b"),
        (16, 6, 500, "gemma-4-e4b"),  # a third of it never lies on the card
        (16, 4, 500, "qwen3.5-2b"),
        (16, 0, 500, "gemma-4-e4b"),
        (64, 0, 500, "gemma-4-e4b"),  # larger ones would fit, but write too slowly without a card
        (8, 0, 500, "qwen3.5-2b"),
        (8, 0, 2, None),
        (4, 0, 500, None),
    ],
)
def test_one_model_is_suggested_that_fits(memory: int, card: int, disk: int, expected: str | None) -> None:
    computer = Computer(memory * GB, memory * GB, (Card("Card", card * GB, "other"),))
    found = catalog.suggestion(computer, disk * GB)
    assert (found and found.id) == expected


def test_the_others_say_how_they_would_run() -> None:
    def runs(memory: int, card: int) -> list[str]:
        computer = Computer(memory * GB, memory * GB, (Card("Card", card * GB, "other"),))
        return [one["fits"] for one in catalog.offers(computer, 500 * GB)["offers"]]

    assert [one.name for one in catalog.OFFERS] == [
        "Qwen3.5 2B", "Qwen3.5 4B", "Gemma 4 E4B", "Qwen3.5 9B", "Gemma 4 26B",
    ]  # fmt: skip
    assert runs(64, 24) == ["card"] * 5
    assert runs(16, 6) == ["card", "card", "card", "slow", "no"]
    assert runs(32, 0) == ["memory", "memory", "memory", "slow", "slow"]
    assert runs(8, 0) == ["memory", "no", "no", "no", "no"]


def test_everything_that_can_be_fetched_is_pinned() -> None:
    files = [file for one in catalog.OFFERS for file in (one.model, one.eyes)]
    files += [file for group in catalog.PROGRAMS.values() for file in group]
    for file in files:
        assert file.url.startswith("https://")
        assert len(file.sha256) == 64
        assert file.size > 1_000_000
        assert "/main/" not in file.url


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has letters for them")
def test_other_drives_are_found(tmp_path: Path) -> None:
    mounts = tmp_path / "mounts"
    mounts.write_text(
        "/dev/sda1 / btrfs rw 0 0\n/dev/sdb1 /run/media/robin/Big\\040disk exfat rw 0 0\n"
        "tmpfs /run tmpfs rw 0 0\n/dev/sdc1 /mnt/models ext4 rw 0 0\n"
    )
    assert [(one["name"], one["path"]) for one in drives(mounts)] == [
        ("models", "/mnt/models"),
        ("Big disk", "/run/media/robin/Big disk"),
    ]


def test_word_tables_need_no_room_on_a_card(tmp_path: Path) -> None:
    layers, words = ("blk.0.ffn_up.weight", 5000), ("token_embd.weight", 700)
    whole = gguf(tmp_path / "a.gguf", tables=(words, layers, ("per_layer_token_embd.weight", 3000)))
    assert whole.stat().st_size - for_the_card(whole) == 3000, "the words are needed on the card for the way back"
    apart = gguf(tmp_path / "b.gguf", tables=(words, layers, ("output.weight", 700)))
    assert apart.stat().st_size - for_the_card(apart) == 700
    broken = tmp_path / "c.gguf"
    broken.write_bytes(whole.read_bytes()[:150])
    assert for_the_card(broken) == 150


def test_how_much_a_model_needs_for_its_notes(tmp_path: Path) -> None:
    """Measured with llama.cpp: Qwen3.5 4B takes 256 MiB for 8192 tokens and 1 GiB for 32768, Gemma 4 E4B 256 MiB for
    16384 and 1 GiB for 65536."""
    qwen: dict[str, int | list[int]] = {
        "block_count": 32, "embedding_length": 2560, "attention.head_count": 16, "attention.head_count_kv": 4,
        "attention.key_length": 256, "attention.value_length": 256, "full_attention_interval": 4,
    }  # fmt: skip
    assert note(gguf(tmp_path / "a.gguf", more=qwen)) * 8192 == 256 * 1024**2
    plain: dict[str, int | list[int]] = {"block_count": 2, "embedding_length": 64, "attention.head_count": 8}
    assert note(gguf(tmp_path / "b.gguf", more=plain)) == 2 * 8 * (8 + 8) * 2
    apart: dict[str, int | list[int]] = {**plain, "attention.head_count_kv": [4, 0]}
    assert note(gguf(tmp_path / "c.gguf", more=apart)) == 4 * (8 + 8) * 2, "some parts keep no notes"
    # Most layers of Gemma 4 look only a little way back, and the last ones use what earlier ones noted.
    e4b: dict[str, int | list[int]] = {
        "block_count": 42, "embedding_length": 2560, "attention.head_count": 8, "attention.head_count_kv": 2,
        "attention.key_length": 512, "attention.value_length": 512, "attention.sliding_window": 512,
        "attention.sliding_window_pattern": [1, 1, 1, 1, 1, 0] * 7, "attention.shared_kv_layers": 18,
    }  # fmt: skip
    assert note(gguf(tmp_path / "f.gguf", more=e4b)) * 65536 == 1024**3
    larger: dict[str, int | list[int]] = {
        **e4b, "block_count": 30, "attention.head_count_kv": [8, 8, 8, 8, 8, 2] * 5,
        "attention.sliding_window_pattern": [1, 1, 1, 1, 1, 0] * 5, "attention.shared_kv_layers": 0,
    }  # fmt: skip
    assert note(gguf(tmp_path / "g.gguf", more=larger)) == 5 * 2 * (512 + 512) * 2
    assert note(gguf(tmp_path / "d.gguf")) == 0, "it doesn't say"
    broken = tmp_path / "e.gguf"
    broken.write_bytes(b"GGUF")
    assert note(broken) == 0
