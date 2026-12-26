"""Which language a text is in, so that it's read aloud the way people speak it there.

The letters decide most of it. Languages with Latin letters are told apart by the small words that every text is full
of. A name or a number shows nothing, so it goes by what stands around it.
"""

import re
import unicodedata
from collections import Counter, defaultdict

# Common words that hardly stand in another language of these. Two languages may share one, when others decide.
_SMALL = {
    "en": "the and of to is it you that for with are this be have not your can what when how from or will an as at if",
    "de": "der die das und ist nicht ein eine ich du sie es mit auf für den dem von zu im auch wenn wie oder werden",
    "fr": "le la les et est une un des du que qui dans pour pas sur vous je il elle avec ce sont au quand ou plus",
    "es": "el la los las y es que en un una por para con no se su del como está más pero cuando muy o son hay",
    "it": "il lo la gli e è che di un una per con non si del della sono come quando più ma questo o nel anche",
    "pt": "o a os as e é que em um uma para com não do da se por mais como quando está ou são no na você",
    "nl": "de het een en is van dat niet te voor met op zijn als ook wordt er aan of bij naar wat wanneer je",
    "sv": "och att det är en ett som på för med av inte den till har om när jag du kan eller från så",
    "da": "og at det er en et som på for med af ikke den til har når jeg du kan eller fra så hvis efter",
    "pl": "i w na z jest że się nie to do jak po ale lub kiedy które oraz są od dla przez czy co",
    "cs": "a je se na v že to s z do jako když ale nebo jsou pro který si po už být při co",
    "sk": "a je sa na v že to s z do ako keď ale alebo sú pre ktorý si po už byť pri čo",
    "sl": "in je se na v da to z za kot ko ki pa ali so ne tudi če bi ni po pri lahko",
    "hr": "i je se na u da to s za kao kada koji ali ili su ne također ako bi nije po od može",
    "hu": "a az és hogy nem egy van is meg ha de vagy mint csak ez kell akkor lehet volt amikor még",
    "ro": "și este în la de cu un o nu că pe mai sau din pentru când sunt care ca a fi se",
    "tr": "ve bir bu için ile da de çok daha gibi olarak ne var değil mı mi kadar sonra olan her ya",
    "id": "yang dan di itu ini dengan untuk tidak dari pada adalah ke akan atau sudah saat jika bisa anda juga",
    "vi": "và là của có không cho được trong một người với khi này đã các những thì để từ hoặc",
    "fi": "ja on ei se että kun hän oli mutta tai voi ovat myös kuin niin jos sen mitä sinä joka",
    "et": "ja on ei see et kui ta oli aga või ka mis seda kas siis oma mida saab nii olema",
    "lv": "un ir ar no uz ka tas par kad tā bet vai nav arī kā to lai pēc jūs viņš",
    "lt": "ir yra su į iš kad tai kai ar bet ne ji jis per kaip apie nuo tik arba po",
}
_LANGUAGES: dict[str, tuple[str, ...]] = {}
for _name, _words in _SMALL.items():
    for _word in _words.split():
        _LANGUAGES[_word] = (*_LANGUAGES.get(_word, ()), _name)
# Letters that show it when the words don't. Each counts like half a word.
_LETTERS = {
    "de": "ß", "fr": "œêùûÿ", "es": "ñ¿¡", "pt": "ãõ", "sv": "å", "da": "øæå", "pl": "łąęśżźćń", "cs": "řěů",
    "sk": "ľĺŕô", "hr": "đ", "hu": "őű", "ro": "șță", "tr": "ığş", "et": "õ", "lv": "āēīūķļņģ", "lt": "ėįųūę",
    "vi": "ơưạảấầậắặẹẻếềểệịọỏốồổộớờởợụủứừửựỳỵỷỹ",
}  # fmt: skip
_LATIN = "latin"
_SCRIPTS = (
    ("ARABIC", "arabic"), ("CYRILLIC", "cyrillic"), ("GREEK", "el"), ("DEVANAGARI", "hi"), ("HANGUL", "ko"),
    ("HIRAGANA", "kana"), ("KATAKANA", "kana"), ("CJK", "han"), ("LATIN", _LATIN),
)  # fmt: skip
ENOUGH = 3000  # letters


def tongue(text: str, around: str = "", usual: str = "en") -> str:
    """Its code, or "other" for one that nobody here can say. [usual] is the language of the person."""
    script, found = _look(text)
    if found:
        return found
    near, there = _look(around)
    if near is None or (near == _LATIN and there is None):
        near, there = "arabic" if usual == "ar" else _LATIN, usual
    if there and script in (near, None):
        return there
    return "en"


def _look(text: str) -> tuple[str | None, str | None]:
    """The letters it's written with, and its language."""
    text = text[:ENOUGH].lower()
    scripts = Counter(map(_script, filter(str.isalpha, text)))
    if not scripts:
        return None, None
    script = scripts.most_common(1)[0][0]
    if script in ("han", "kana"):
        return script, "ja" if scripts["kana"] * 20 > scripts["han"] else "zh"
    if script == "arabic":
        return script, _arabic(text)
    if script == "cyrillic":
        return script, _cyrillic(text)
    return script, _latin(text) if script == _LATIN else script


def _script(letter: str) -> str:
    name = unicodedata.name(letter, "")
    return next((script for start, script in _SCRIPTS if name.startswith(start)), "other")


def _arabic(text: str) -> str:
    """Persian, Urdu and Kurdish write their "k" and "y" in another way. A dialect of Arabic only borrows a "ch"."""
    own, others = len(re.findall("[يكىة]", text)), len(re.findall("[یکےہھںٹڈڑێۆڕڵە]", text))
    return "fa" if others > own else "ar"


def _cyrillic(text: str) -> str:
    if re.search("[јљњђћџѓќў]", text):
        return "other"
    if re.search("[іїєґ]", text):
        return "uk"
    return "bg" if "ъ" in text and not re.search("[ыэё]", text) else "ru"


def _latin(text: str) -> str | None:
    points: defaultdict[str, float] = defaultdict(float)
    for word in re.findall(r"[^\W\d_]+", text):
        for name in (known := _LANGUAGES.get(word, ())):
            points[name] += 2 / len(known)
    for name, letters in _LETTERS.items():
        points[name] += min(3, sum(map(text.count, letters)))
    first, second = sorted(points, key=lambda name: -points[name])[:2]
    return first if points[first] > points[second] else None
