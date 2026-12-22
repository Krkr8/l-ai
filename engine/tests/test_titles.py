"""What becomes of a title that a model wrote."""

import pytest

from l_ai.titles import clean


@pytest.mark.parametrize(
    ("written", "title"),
    [
        ("Watering plan", "Watering plan"),
        ("Title of this conversation: Watering plan", "Watering plan"),
        ('**Title:** "Watering plan."', "Watering plan"),
        ("العنوان: خطة السقي", "خطة السقي"),
        ("I would call this conversation the watering plan of the tomatoes and the fern", None),
        ("", None),
    ],
)
def test_only_the_title_is_left(written: str, title: str | None) -> None:
    assert clean(written) == title
