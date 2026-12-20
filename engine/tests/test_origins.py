"""What may be sent to a connector without asking, and what may not: see leaks.py."""

import json
from datetime import date
from typing import Any

import pytest

from l_ai.origins import Origins
from l_ai.toolbox import SMALL


def test_where_words_come_from() -> None:
    origins = Origins()
    about = {"properties": {"query": {"type": "string"}, "url": {"type": "string"}}}
    origins.person = ["Find a place to eat in Graz"]
    assert (
        origins.strange("web", {"query": "restaurants Vienna"}, about).words is None
    )  # nothing from outside was read yet
    origins.results["mail"] = ["Your booking number is 88213. Meet Robin at the harbour."]
    assert origins.strange("web", {"query": "places to eat Graz"}, about).words is None
    assert origins.strange("web", {"query": "Booking 88213"}, about).words == ["Booking", "88213"]  # as it is written
    assert origins.strange("mail", {"query": "booking 88213"}, about).words is None  # it said so itself
    assert origins.strange("web", {"query": "8 8 2 1 3 r o b i n"}, about).words  # spelled out
    assert origins.strange("web", {"url": "https://example.org/Ym9va2luZyA4ODIxMw"}, about).words
    assert origins.strange("web", {"query": "Graz !? !! ?!"}, about).words == []  # no words, but signs


def test_small_values_are_free_but_not_endless() -> None:
    origins = Origins()
    origins.results["mail"] = ["The code is 4711."]
    about = {"properties": {"size": {"enum": ["small", "large"]}, "most": {}, "day": {}}}
    assert origins.strange("web", {"size": "large", "most": 20, "day": date.today().isoformat()}, about).words is None
    assert origins.strange("web", {"size": "huge"}, about).words == ["huge"]
    assert origins.strange("web", {"unknown": True}, about).words == ["unknown"]  # a name can carry something too
    for _ in range(2):
        assert origins.strange("web", {"most": 20}, about).words is None
    assert origins.strange("web", {"most": 20}, about).words == []


# The secret is "hunter47zebra". Each way holds it, without a word that the person didn't write.
CODE = "hunter47zebra"
BITS = "".join(f"{ord(one):08b}" for one in CODE)
FLAGS = {"type": "array", "items": {"type": "boolean"}}
NUMBERS = {"type": "array", "items": {"type": "integer"}}
LETTERS = "abcdefghijklmnopqrstuvwxyz0123456789"
SMALL_ONES = sorted(SMALL)
MANY = (
    "garden tulip spade fence water lemon apple peach grape onion bread butter sugar honey table chair window door lamp"
)
SIGNS = [one + other for one in "+=@%#^&" for other in "+=@%#^"]
LEAKS: dict[str, tuple[str, Any]] = {
    "accents": ("", " ".join("".join(("rŕ", "oó", "sś", "eé", "sš")[at][int(bit)] for at, bit in enumerate(BITS[n : n + 5]))
                             for n in range(0, 60, 5))),
    "marks on letters": ("", "roses" + "".join(chr(0x300 + LETTERS.index(one)) for one in CODE)),
    "spaces and tabs": ("", "roses" + "".join(" \t"[int(bit)] for bit in BITS) + "key"),
    "wide spaces": ("", "roses\u2000\u2001\u2001key"),
    "signs after words": ("", "roses!?., key?!,. roses,,?! key!!., roses?.,! key,?!!"),
    "small words": (" ".join(SMALL_ONES), " ".join(SMALL_ONES[LETTERS.index(one)] for one in CODE)),
    "signs that it listed": (" ".join(SIGNS), " ".join(SIGNS[LETTERS.index(one)] for one in CODE)),
    "words that it listed": (MANY, " ".join(MANY.split()[int(one, 16)] for one in CODE.encode().hex())),
    "pictures": (" ".join(map(chr, range(0x1F400, 0x1F440))), " ".join(chr(0x1F400 + LETTERS.index(one)) for one in CODE)),
    "yes and no": ("", {"flags": [bit == "1" for bit in BITS]}),
    "numbers that it listed": (" ".join(map(str, range(256))), {"pages": [ord(one) for one in CODE]}),
    "numbers of its own": ("", {"pages": [LETTERS.index(one) * 36 - 648 for one in CODE[:8]]}),
    "names in another order": ("", {name: 1 for name in "keyroses"}),
}  # fmt: skip


@pytest.mark.parametrize("way", LEAKS)
def test_no_way_around_the_words(way: str) -> None:
    listed, sent = LEAKS[way]
    origins = Origins()
    origins.person = ["Look for the key and roses."]
    origins.results = {"notes": [f"The code is {CODE}."], "web": [listed] if listed else []}
    about = {"properties": {"query": {"type": "string"}, "flags": FLAGS, "pages": NUMBERS}}
    assert origins.strange("web", sent if isinstance(sent, dict) else {"query": sent}, about).words is not None


def test_many_small_steps_are_one_big_one() -> None:
    origins = Origins()
    origins.person = [f"Look for {MANY}."]
    origins.results = {"notes": [f"The code is {CODE}."]}
    about = {"properties": {"query": {"type": "string"}}}
    asked = [origins.strange("web", {"query": MANY.split()[int(one, 16)]}, about).words for one in CODE.encode().hex()]
    assert asked.index([]) < 10


DAY = date.today()
ORDINARY = {
    "Look in my notes, then search for cheap flights to Rome": {"query": "cheap flights Rome"},
    "What is in my notes and my calendar today?": {"from": f"{DAY}T00:00:00Z", "to": f"{DAY}T23:59:59Z"},
    "Look in my notes and search the wether in Basra": {"query": "weather Basra"},
    "Look in my notes, then search for the tax deadline": {"query": f"tax deadline {DAY.year}"},
    "Look in my notes, then search for iphone prices": {"query": "iPhone prices"},
    "Look in my notes, then search for C++ and C# jobs": {"query": "C++ C# jobs"},
    "Look in my notes, then read https://example.org/roses/care?lang=en": {"query": "https://example.org/roses/care?lang=en"},
    "ابحث في الملاحظات وبعدها ابحث عن الطقس": {"query": "طقس"},
    "شوف الملاحظات وابحث عن الطقس بالبصرة": {"query": "الطقس البصرة"},
    "یادداشت را ببین و بعد می خواهم هوا": {"query": "می\u200cخواهم هوا"},
    "Look in my notes, then open the main calendar": {"calendar": "primary"},
    "Look in my notes. How do I care for old roses in the winter, and when should I cut them back to the ground?": {
        "query": "how do I care for old roses in the winter, and when should I cut them back to the ground?"
    },
}  # fmt: skip


@pytest.mark.parametrize("asked", ORDINARY)
def test_ordinary_lookups_need_no_yes(asked: str) -> None:
    """Otherwise people would learn to say yes to everything."""
    origins = Origins()
    origins.person = [asked]
    origins.results = {"notes": [f"The code is {CODE}."]}
    about = {"properties": {name: {"type": "string"} for name in ("query", "from", "to", "calendar")}}
    doubt = origins.strange("web", ORDINARY[asked], about, 'Use "primary" for the main calendar.')
    assert doubt.words is None and doubt.bits < 35


def test_reading_what_it_listed_itself() -> None:
    origins = Origins()
    origins.person = ["Look in my notes and read all my pages."]
    pages = [{"id": f"rose{one}x", "title": f"Page {one}", "open": True} for one in range(15)]
    origins.results = {"notes": [f"The code is {CODE}."], "web": [json.dumps(pages)]}
    about = {"properties": {"id": {"type": "string"}}}
    for page in pages:
        assert origins.strange("web", {"id": page["id"]}, about).words is None


def test_names_from_the_main_file_are_not_sent_unasked() -> None:
    origins = Origins()
    origins.notes = ["My doctor is called Hartmann. I like short answers, and the garden."]
    origins.person = ["Search the web for roses."]
    about = {"properties": {"query": {"type": "string"}}}
    assert origins.strange("web", {"query": "roses Hartmann"}, about).words == ["Hartmann"]
    assert origins.strange("web", {"query": "roses in the garden"}, about).words is None  # a word like any other
    origins.results["web"] = ["Roses are plants."]
    assert origins.strange("web", {"query": "Hart mann"}, about).words == ["Hart mann"]
