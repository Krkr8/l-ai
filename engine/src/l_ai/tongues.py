"""Whether somebody writes in a language that the patterns of L-Ai can't read.

What a message is about is found out by its words, in English, German and Arabic. That says nothing about a message in
Spanish. The patterns would find nothing there, and the assistant would have no tool to set a reminder with.

This only has to tell those three from all others, and to be right about the three. When it is wrong about another one,
the assistant gets a few tools too many or too few.
"""

import re

from .words import plain

# Small words that are common in one of the languages and hardly stand in another, as [plain] writes them.
_ENGLISH_OR_GERMAN = """
the and you your what my please how this that these those with for are does did can could will would should have has had
it its be not from at by or if when where who why which there here they them he she his our us some any all about tell
show give make need want let remind open tomorrow today tonight now just get were been thanks up out after
without then next never nothing something every find look write weather friday monday week

und ist ich das nicht ein eine einen einer einem mich mir dir dich sie wir ihr bitte wie wann wer wo warum mit fur auf
heute kannst kann konnen habe haben hast mein meine meinen meinem dein deine zu zum zur von vom aus bei nach uber noch
auch aber oder gibt mal jetzt uhr soll muss sind wird den dem der die danke erinnere mach schreib
"""
_ANYBODYS = """
a i is to in on of me an as am im um es was so no we do die man hat bin
"""
_OTHERS = """
el los las la que por para con como cuando donde hoy manana dime puedes quiero tengo mi una un esta hola gracias del de
en al hace recuerdame abre le les je tu il elle nous vous mon ma quel quelle fait avec pour dans est et ce qu moi demain
aujourd hui rappelle peux veux bonjour merci sur une au aux che di lo gli sono domani oggi ricordami della nel fare
puoi voglio ciao quando dove mio cosa fa quanto os uma nao amanha hoje voce lembre meu minha em na qual quero isso vai
het een ik niet mij wat weer vandaag kun jij je naar maar voor herinner mijn hoe wordt aan dat heb welke bir ve bu
bugun hava bana saat ne degil cok lutfen merhaba jest nie sie jutro dzis jak jaka czy co mnie prosze jaki och det att
jag imorgon idag vad mig klockan hur inte blir med som og jeg hvad hva hvordan ikke til meg dag vejret mind je zitra
dnes prosim jake bude ze holnap az egy hogy nem milyen lesz kerlek si este azi vremea cum huomenna etta minua mika
tanaan millainen muistuta yang saya besok hari ini apa untuk ingatkan cuaca tidak bagaimana sutra danas kako ang
ng mga ko
"""
_ARABIC = """
في علي ما هل هذا هذه انا انت الي كيف متي اين لي عن مع هو هي شو شنو شلون اريد بدي باجر باچر بكره بكرا كم اليوم ذكرني
"""
_PERSIAN_OR_URDU = """
است اين براي فردا امروز لطفا چيست هست كن كنيد كنم را كه با از چه چطور ساعت بگو مي ميشه كا كي كو سے آج كيا ميں
"""
_KNOWN, _FOREIGN = frozenset(_ENGLISH_OR_GERMAN.split()), frozenset(_OTHERS.split())
_SHARED = frozenset(_ANYBODYS.split())  # English or German too, but they prove nothing
_KNOWN_ARABIC, _FOREIGN_ARABIC = frozenset(_ARABIC.split()), frozenset(_PERSIAN_OR_URDU.split())
_LATIN = re.compile(r"[a-zA-Z\u00c0-\u024f\u1e00-\u1eff]")
_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06ff]")
# Letters that neither English nor German has. In a name or a "café" they stand there too, so each only counts once.
_FOREIGN_LETTER = re.compile(r"(?![ÄÖÜäöüß×÷])[\u00c0-\u024f\u1e00-\u1eff]")
_NOT_IN_ARABIC = re.compile(r"[ےہھںٹڈڑێۆڕڵەښېځڅډړټ]")  # Urdu, Kurdish and Pashto
_WITHOUT_SPACES = re.compile(r"[\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff]")
_ADDRESS = re.compile(r"\b\w+://\S+|\S+@\S+")
MANY = 5  # words. So many without a single small word of the three are in another language


def is_another(said: list[str]) -> bool:
    """Whether the newest message of a person is in none of the three languages. One that doesn't show it, as "17:30",
    is in the language of the one before."""
    for text in reversed(said[-3:]):
        # What stands in the middle can be a text to work on, in whatever language. The order comes first or last.
        lines = [line for line in text.splitlines() if line.strip()]
        found = {_is_another(line) for line in {*lines[:1], *lines[-1:]}} - {None}
        if found:
            return found == {True}
    return False


def _is_another(line: str) -> bool | None:
    line = _ADDRESS.sub(" ", line[:600])
    letters = sum(map(str.isalpha, line))
    latin, arabic = len(_LATIN.findall(line)), len(_ARABIC_SCRIPT.findall(line))
    words, as_written = re.findall(r"[^\W\d_]+", plain(line)), re.findall(r"[^\W\d_]+", line)
    if letters > 2 * (latin + arabic):
        return True if len(words) > 1 or len(_WITHOUT_SPACES.findall(line)) > 2 else None
    if arabic > latin:
        foreign = sum(word in _FOREIGN_ARABIC for word in words) + sum(
            map(bool, map(_NOT_IN_ARABIC.search, as_written))
        )
        known = sum(word in _KNOWN_ARABIC or (word.startswith("ال") and len(word) > 4) for word in words)
        return foreign > known  # who writes in a dialect uses other small words, but not those of Persian
    if len(words) < 2:
        return None
    known = sum(word in _KNOWN for word in words)
    foreign = sum(word in _FOREIGN for word in words) + sum(map(bool, map(_FOREIGN_LETTER.search, as_written)))
    if not known and foreign < 2:  # "Weather in LA?" has one of them
        return True if len(words) >= MANY and _SHARED.isdisjoint(words) else None
    return foreign > known
