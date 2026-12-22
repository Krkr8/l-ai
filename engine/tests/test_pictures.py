"""Where a picture stands in what a model gets."""

import pytest

from l_ai.models import Image, Turn, anthropic, ollama, openai
from l_ai.models.base import PICTURE, in_order

CAT, DOG = Image("image/png", "Y2F0"), Image("image/png", "ZG9n")


@pytest.mark.parametrize(
    ("text", "images", "expected"),
    [
        ("Hello", (), ["Hello"]),
        (f"{PICTURE}\n\nWhat is this?", (CAT,), [CAT, "What is this?"]),
        (f"a\n{PICTURE}\nb\n{PICTURE}\nc", (CAT, DOG), ["a", CAT, "b", DOG, "c"]),
        (f"{PICTURE}{PICTURE}", (CAT, DOG), [CAT, DOG]),
        ("Its place was cut out.", (CAT,), [CAT, "Its place was cut out."]),
        (f"The sign {PICTURE}itself", (), ["The sign itself"]),
    ],
)
def test_pictures_stand_at_their_place(text: str, images: tuple[Image, ...], expected: list[str | Image]) -> None:
    assert in_order(Turn("person", text, images=images)) == expected


def test_each_connection_keeps_the_order() -> None:
    turn = Turn("person", f"first\n{PICTURE}\nlast", images=(CAT,))
    for parts in (openai._message(turn)["content"], anthropic._messages((turn,))[0]["content"]):
        assert [part["type"] == "text" and part["text"] for part in parts] == ["first", False, "last"]
        assert CAT.data in str(parts[1])
    assert ollama._messages((turn,)) == [{"role": "user", "content": "first\n[img]\nlast", "images": [CAT.data]}]
