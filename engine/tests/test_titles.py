"""What becomes of a title that a model wrote."""

import pytest

from l_ai.titles import claims_a_change, clean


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


def test_a_title_can_claim_a_change() -> None:
    for title in ("Tax papers task deleted", "Dentist verschoben", "تم حذف مهمة", "Added Milk to Tasks"):
        assert claims_a_change(title), title
    for title in ("Dentist task not deleted", "Delete the dentist task", "Tasks in January", "Tax papers"):
        assert not claims_a_change(title), title
