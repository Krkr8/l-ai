"""Tools come along by the words of a message. In a language without such words, all of them do."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from conftest import World
from l_ai import tongues

Live = Callable[[Any], None]

OTHERS = {
    "Spanish": (
        "Recuérdame mañana a las nueve llamar a Marta.",
        "que tiempo hace en sevilla",
        "Abre Firefox, por favor",
    ),
    "French": ("Rappelle-moi demain à neuf heures d'appeler Paul.", "Quel temps fait-il à Lyon ?"),
    "Italian": ("Ricordami domani di chiamare Paolo.", "Che tempo fa a Torino oggi?", "Quanto fa il 15% di 80?"),
    "Portuguese": ("Me lembre amanhã de ligar para o João.", "Vai chover hoje no Porto?"),
    "Dutch": ("Herinner mij morgen aan de tandarts.", "Wat voor weer wordt het vandaag in Utrecht?"),
    "Turkish": ("Yarın saat dokuzda bana dişçiyi hatırlat.", "Bugün İzmir'de hava nasıl?"),
    "Polish": ("Przypomnij mi jutro o dentyście.", "Jaka jest dziś pogoda w Krakowie?"),
    "Swedish": ("Påminn mig imorgon om tandläkaren.", "Hur blir vädret idag i Lund?"),
    "Danish": ("Mind mig om tandlægen i morgen.", "Hvordan bliver vejret i dag?"),
    "Czech": ("Připomeň mi zítra zubaře.", "Jaké bude dnes počasí v Brně?"),
    "Hungarian": ("Emlékeztess holnap a fogorvosra.", "Milyen idő lesz ma Szegeden?"),
    "Romanian": ("Amintește-mi mâine de dentist.", "Cum este vremea azi la Cluj?"),
    "Finnish": ("Muistuta minua huomenna hammaslääkäristä.", "Millainen sää Turussa on tänään?"),
    "Indonesian": ("Ingatkan saya besok jam sembilan.", "Bagaimana cuaca hari ini di Bandung?"),
    "Vietnamese": ("Nhắc tôi gọi nha sĩ ngày mai.", "Thời tiết hôm nay ở Huế thế nào?"),
    "Swahili": ("Nikumbushe kesho kumpigia simu daktari wa meno.",),
    "Russian": ("Напомни мне завтра позвонить врачу.", "Какая сегодня погода в Казани?"),
    "Ukrainian": ("Нагадай мені завтра подзвонити лікарю.",),
    "Greek": ("Θύμισέ μου αύριο τον οδοντίατρο.",),
    "Hebrew": ("תזכיר לי מחר להתקשר לרופא",),
    "Hindi": ("कल मुझे डॉक्टर को फोन करने की याद दिलाना",),
    "Chinese": ("明天九点提醒我给牙医打电话", "今天天气怎么样"),
    "Japanese": ("明日の朝、歯医者に電話するのを教えて", "今日の天気は？"),
    "Korean": ("내일 아침 치과에 전화하라고 알려줘",),
    "Thai": ("เตือนฉันพรุ่งนี้ให้โทรหาหมอฟัน",),
    "Persian": ("لطفا فردا به من یادآوری کن که به دندانپزشک زنگ بزنم", "هوای تهران امروز چطور است؟"),
    "Urdu": ("مجھے کل ڈاکٹر کو فون کرنا یاد دلانا", "آج لاہور کا موسم کیسا ہے؟"),
    "Kurdish": ("سبەینێ بیرم بخەرەوە پەیوەندی بە پزیشک بکەم",),
}
KNOWN = (
    "Remind me tomorrow at nine to call José.", "What's the weather like in Málaga?", "hows it going", "open firefox",
    "Weather in LA?", "thanks a lot!", "play some music", "add buy milk to my list", "Is Friday busy?",
    "I train 3 times a week.", "Beans on Monday, peas on Friday", "Rain until 11:00, then 14 degrees",
    "Wie wird das Wetter morgen in Köln?", "Erinnere mich morgen an den Zahnarzt.", "Mach die Musik lauter",
    "Öffne den Kalender", "Was ist 15 % von 80?", "Rechne das aus", "Schreib mir ein Gedicht über Regen",
    "ذكرني غدًا بموعد الطبيب", "كيف حالك؟", "شلون الجو باجر ببغداد؟", "شنو عندي اليوم", "افتح فايرفوكس",
    "گلّي شنو الطقس باچر", "چم واحد عندي بالقائمة", "ما هو الطقس في برلين اليوم",
)  # fmt: skip


@pytest.mark.parametrize("name", OTHERS)
def test_other_languages(name: str) -> None:
    for text in OTHERS[name]:
        assert tongues.is_another([text]), text


@pytest.mark.parametrize("text", KNOWN)
def test_the_languages_that_l_ai_knows(text: str) -> None:
    assert not tongues.is_another([text])


def test_what_says_nothing_is_like_the_message_before() -> None:
    spanish = "Recuérdame llamar a Marta."
    assert tongues.is_another([spanish, "17:30"]) and tongues.is_another([spanish, "ok"])
    assert not tongues.is_another(["Remind me to call Marta.", "17:30"])
    assert not tongues.is_another([spanish, "Now tell me about the weather."])
    assert not tongues.is_another([]) and not tongues.is_another(["", "👍", "42"])
    assert not tongues.is_another(["Hola"])  # nobody needs a dozen tools for that


def test_a_text_to_work_on_is_no_message() -> None:
    letter = "Querida Marta:\nmañana no puedo ir a la cena porque tengo que trabajar.\nUn abrazo"
    assert not tongues.is_another([f"Translate this letter for me:\n\n{letter}"])
    assert not tongues.is_another([f"{letter}\n\nWhat does she want from me?"])
    assert tongues.is_another([f"Resume esta carta, por favor:\n\n{letter}"])


def test_every_language_gets_the_tools(live: Live) -> None:
    async def check(here: World) -> None:
        def offered() -> set[str]:
            return {one["function"]["name"] for one in here.models.log[-1]["body"].get("tools", [])}

        page = await here.chat("echo")
        for text, there in (
            ("Good morning, how are you?", False), ("Quel temps fait-il à Lyon ?", True), ("À Paris", True),
            ("Напомни мне завтра позвонить врачу.", True), ("Thanks, that is all.", False),
        ):  # fmt: skip
            await here.send(page, text)
            await page.finished()
            for name in ("set_reminder", "look_at_weather", "work_out"):
                assert (name in offered()) is there, f"{name}: {text}"
            assert "look_at_screen" not in offered()  # this model can't see

    live(check)


def test_a_reminder_in_another_language_asks_first(live: Live) -> None:
    """In a language that L-Ai can't read, it doesn't know whether the person really asked for it."""

    async def check(here: World) -> None:
        remind = {"call": ["set_reminder", {"text": "Llamar a Marta", "in_minutes": 20}]}
        for text, state in (("Remind me to call Marta.", "done"), ("Recuérdame llamar a Marta.", "asking")):
            here.models.orders = json.dumps([remind, {"say": "Hecho."}])
            page = await here.chat("plays")
            await here.send(page, text)
            await page.finished()
            cards = [part["data"] for part in page.messages[-1]["parts"] if part["kind"] == "action"]
            assert [one["state"] for one in cards] == [state], text

    live(check)
