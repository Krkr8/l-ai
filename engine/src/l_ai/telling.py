"""Lets a model write the words of a scheduled message, and keeps only what can be known.

A small model fills every wish: asked for the weather it invents some, and a day that it knows nothing about is a quiet
one. So it isn't the wrong sentences that go. Only those stay that name an entry of the list, count or compare what was
counted, or greet. What is left out, the app says itself (see ready.py).
"""

import contextlib
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import date

from . import dates
from .models import Ended, Model, ModelProblem, Request, Text, Turn
from .wording import (
    AGAIN,
    COUNTS,
    DONE,
    EQUAL,
    FULLEST,
    HOW_MANY,
    IN_ALL,
    JUST_ONE,
    MARK,
    MOST,
    NO_DATE,
    NOTHING_AT_ALL,
    SOME,
    THEIR_DAY,
    THINGS,
    Material,
    ask,
    called_late,
    check,
    filled,
    tidy,
    told_again,
)
from .words import LATE, NONE, is_about_their_day, plain

WEATHER = (
    r"weather|forecast|temperatures?|degrees|sunn?y|sunshine|cloud(?:y|s)?|rain(?:y|s|ing)?|snow(?:y|s|ing)?|wind(?:y|s)|"
    r"storm(?:y|s)?|fog(?:gy)?|chilly|freezing|cold|warm|mild|humid|gr[ae]y|crisp|wetter\w*|regen\w*|regnet|sonnig|bewolkt|"
    r"schnee|schneit|windig|kalt|warm|grad"
)
WEATHER_AR = "طقس|جو|مطر|امطار|ممطر|مشمس|غايم|غيوم|بارد|حار|دافي|ثلج|رياح|عاصف|حراره|درجه"
NEWS = r"(?<!good )news|headlines?|nachrichten|schlagzeilen|stocks?|share prices?|exchange rates?|traffic"
NEWS_AR = "اخبار|عناوين|اسهم|اسعار"
LIVE = re.compile(rf"\b(?:{WEATHER}|{NEWS})\b|\b(?:و|ف)?(?:ب|ل)?(?:ال)?(?:{WEATHER_AR}|{NEWS_AR})\b|°")
ASKS_LIVE = re.compile(
    rf"\b(?:weather|forecast|temperatures?|umbrella|how (?:warm|cold)|wetter\w*|{NEWS})\b|"
    rf"\b(?:و|ف)?(?:ب|ل)?(?:ال)?(?:طقس|حراره|{NEWS_AR})\b"
)
CREATIVE = re.compile(
    r"\b(?:poems?|rhymes?|haikus?|limericks?|jokes?|stor(?:y|ies)|quotes?|quotations?|proverbs?|sayings?|riddles?|"
    r"fun facts?|word of the day|motivat\w*|encourag\w*|inspir\w*|cheer me|compliments?|luck|kind words?|"
    r"something (?:nice|kind|funny|cheerful)|affirmations?|gedichte?|"
    r"gluck|etwas (?:nettes|lustiges)|witze?|spruche?|zitate?|geschichten?|ratsel|motivier\w*|aufmunter\w*)\b|"
    r"قصيده|شعر|نكته|قصه|حكمه|اقتباس|لغز|تحفيز|شجعني|حفزني|\bحظا?\b"
)
QUIET = re.compile(
    r"\b(?:free|quiet|calm|empty|clear|relax\w*|easy|light|lighter|nothing else|nothing more|all set|"
    r"(?:that is|that's|that’s) (?:all|it)|frei|ruhig|leer|entspann\w*|sonst nichts)\b|"
    r"هادي|هاديه|فارغ|خفيف|\bحر\b|\bحره\b|استرخ"
)
FILLER = re.compile(  # what is left of "What is on Friday, and what on Monday?" without the days
    rf"(?:{THINGS}|what|which|is|are|on|due|do|does|i|have|got|there|the|for|me|tell|show|my|any|anything|something|at|in|"
    r"of|with|until|by|comes?|please|was|ist|habe|ich|am|an|steht|kommt|ما|ماذا|هو|هي|لدي|عندي|علي|المهام|مهام|مهامي|"
    r"في|مع|الذي|يوم|ياتي)"
)
BEYOND = re.compile(
    r"\b(?:months?|years?|ever|everything|all (?:of )?(?:your|the|my) \w+|left to do|monat\w*|jahr\w*)\b|"
    r"شهر|سنه|عام\b|المتبقيه"
)
NUMBER = rf"(?:\d+|one|a|single|{'|'.join(one for one in COUNTS if one.isascii())})"
OF_A_KIND = re.compile(  # "two high-priority tasks", "two tasks with high priority": nobody has counted those
    rf"\b{NUMBER} (?!(?:more|other|open|new|overdue|single|further|due|weitere|offene)\b)(?!{THINGS}\b)"
    rf"[\w-]+(?: [\w-]+)? {THINGS}\b|"
    rf"\b{NUMBER}(?: \w+)? {THINGS} (?:with|about|that|which|from|labell?ed|marked|mit|uber|من نوع|ذات)\b"
)
DID = re.compile(r"\b(?:did i|finish|complete|got done|geschafft)\b|انجزت|انهيت|اكملت")
SPECIAL = re.compile(  # only some of the tasks
    r"\b(?:only|just|priority|priorities|important|urgent|high|low|big|small|about|with|called|matters?|most|least|begin|start|focus|"
    r"for \w+|nur|wichtig\w*|"
    r"dringend\w*|mit|uber)\b|فقط|مهمه جدا|اولويه|عاجل|\bهام|\bعن\b"
)
ASKS_FACT = re.compile(  # "when does the library close": a list of what is due doesn't tell that
    r"\b(?:when|what time|where|why|who|whose|how long|how much|wann|wo|warum|wer|wie lange)\b|"
    r"\b(?:و)?(?:متي|اين|لماذا|من هو|من هي)\b"
)
OCCASION = re.compile(  # nobody has worked out when that is
    r"\b(?:easter|ramadan|eid|holidays?|vacation|ostern|ferien|urlaub)\b|\b(?:ال)?(?:عيد|رمضان|عطله|اجازه)\b"
)
USUAL = re.compile(  # words in such a question that say nothing about its subject
    rf"(?:{THINGS}|have|does|will|must|should|need|that|this|with|from|today|tomorrow|week|first|next|start|begin|"
    r"habe|heute|morgen|woche|muss|soll|عندي|لدي|اليوم|غدا|هذا|هذه|مهمه|مهام|مهامي|الاسبوع|علي|ابدا)"
)
GOES_ON = re.compile(r"\s*(?i:then|after that|afterwards|next|also|finally|and|but|dann|danach|auch|ثم|بعد ذلك|وبعد)\b")
ARABIC = re.compile(r"[\u0600-\u06ff]")
DAY = re.compile(r"\b(today|tomorrow|heute|morgen)\b|(اليوم|غدا)")

HELLO = (
    r"(?:(?i:good (?:morning|afternoon|evening|day)|hello|hi|hey|dear|welcome back|guten (?:morgen|tag|abend)|hallo)"
    r"|صباح الخير|صباح النور|مساء الخير|مساء النور|مرحبًا|مرحبا|أهلًا|أهلا|السلام عليكم)"
)
NAME = (
    r"(?:[A-ZÀ-Þ][\w'’-]*(?:\s+[A-ZÀ-Þ][\w'’-]*){0,2}|(?:يا\s+)?[\u0621-\u064a]+(?:\s+[\u0621-\u064a]+)?|"
    r"\[[^\]\d]+\]|\{[^}]+\})"  # a name, or the place where one should stand
)
NAMED = re.compile(rf"^(\s*{HELLO})(\s*[,،]?\s+)({NAME})(?=\s*(?:[,.!؟،—–-]|$))", re.M)
GREETS = re.compile(rf"^\s*{HELLO}(?:(?i:\s+there)|(?:\s*[,،]?\s+{NAME}))?\s*[,.!،]*\s*$")
SENTENCE = re.compile(r"[^.!?؟\n]*(?:[.!?؟]+(?=\s|$)|\n+|$|[.!?؟]+)")


LONGEST = 600  # letters about a list. A good answer has less than half of that


async def write(model: Model, material: Material, name: str) -> str:
    """The words, or nothing when the model can't do it without making something up."""
    request = ask(material, name, model.limit)
    text = unnamed = ""
    for _ in range(2):
        answer = await _answer(model, request, LONGEST if material.groups else MOST * 2)
        if answer is None:
            break  # it goes on and on, and would do that again
        text, lost = known(tidy(answer, material.numbered), material)
        wrong = "it says what nobody looked up, or doesn't name what is on the list as [1]" if lost else ""
        wrong = wrong or check(text, material)
        if not wrong and ARABIC.search(material.wish) and not ARABIC.search(text):
            text, wrong = "", "it isn't in Arabic, the language of the person"
        if not wrong and not unnamed and _names_nothing(text, material):
            unnamed, wrong = text, "it doesn't say which things. Name those that answer the person, as [1]"
        if not wrong:
            return filled(called_late(text, material), material.numbered)
        request = Request(
            request.system, (*request.turns, Turn("assistant", answer or "…"), Turn("person", AGAIN.format(why=wrong))),
            (), request.most, False, careful=True,
        )  # fmt: skip
    if material.groups:
        return filled(
            called_late(unnamed, material), material.numbered
        )  # rather nothing than a part of it: the app can say all of it
    return filled(_good_start(text, material), material.numbered)


def wants_more(wish: str) -> bool:
    """A joke, a poem, some courage: what a model may make up."""
    return CREATIVE.search(plain(wish)) is not None


def cant_know(material: Material) -> bool:
    """Somebody wants to hear the weather or the news, and nothing that was looked up is about that."""
    return ASKS_LIVE.search(plain(material.wish)) is not None and not material.texts


def may_miss(wish: str, said: str, today: date) -> bool:
    """Asks for something that a list of what is due often doesn't tell: a free day, what is done or has no date.

    Or for several things, and all that was [said] is how many there are."""
    asks = plain(wish)
    named = dates.find(wish, today)
    if QUIET.search(asks) and not (named and all(one.exact for one in named)):
        return True  # "is tomorrow quiet?" is told with what comes tomorrow
    if any(one.last < today for one in named):
        return True  # "what was due last week?": only what is still open from then can be seen
    return (_several(asks) and "**" not in said) or any(
        one.search(asks) for one in (DONE, DID, NO_DATE, ASKS_FACT, OCCASION)
    )


def is_answered(wish: str, today: date) -> bool:
    """Whether the app has said everything itself: somebody only wants to know how many things there are."""
    asks = plain(wish)
    if dates.find(wish, today) and is_told(wish, today):
        return True
    return HOW_MANY.search(asks) is not None and not (
        _several(asks) or SPECIAL.search(asks) or may_miss(wish, "**", today)
    )


def is_told_by_nothing(wish: str, today: date) -> bool:
    """Whether "nothing is due" is the whole answer to a wish."""
    about = is_about_their_day(wish) or bool(dates.find(wish, today))
    return about and not (cant_be_listed(wish) or may_miss(dates.without(wish, today), "**", today))


def cant_be_listed(wish: str) -> bool:
    asks = plain(wish)
    return ASKS_LIVE.search(asks) is not None or CREATIVE.search(asks) is not None or SPECIAL.search(asks) is not None


def is_told(wish: str, today: date) -> bool:
    """Whether what is due on the days it names is all that a wish asks for, or that and what is overdue."""
    named = dates.find(wish, today)
    if any(one.last < today for one in named):
        return False
    asks = HOW_MANY.sub(" ", plain(dates.without(wish, today)))
    if all(one.exact for one in named):
        asks = QUIET.sub(" ", asks)
    clauses = re.split(r"\b(?:and|und|or|oder)\b|[,،;?؟.!]|(?<=\s)و(?=\w|\s)", asks)
    asks = " , ".join(one for one in clauses if any(not FILLER.fullmatch(word) for word in one.split()))
    return not (SPECIAL.search(asks) or may_miss(asks, "**", today) or (_several(asks) and not LATE.search(asks)))


def _several(asks: str) -> bool:
    return re.search(r"\b(?:and|und)\b|[,،;]| و(?=\w)|[?؟.].*\w", asks) is not None


def alone(material: Material) -> Material:
    """Only for what a model may make up. It doesn't see the list, so it can't say anything wrong about it.

    It isn't asked what is due either: "I don't know what is on for Saturday" would spoil the joke."""
    parts = re.split(r"((?:[,،;.!?؟]\s*|\s)(?:(?:and|und)\s|و(?=\w))|[,،;.!?؟]\s+)", material.wish)
    today = material.now.date()

    def is_listed(part: str) -> bool:
        about = is_about_their_day(part) or LATE.search(plain(part)) or dates.find(part, today)
        return not wants_more(part) and bool(about)

    kept = [at for at in range(0, len(parts), 2) if not is_listed(parts[at])]
    wish = "".join(parts[at] + (parts[at + 1] if at + 2 in kept else "") for at in kept).strip()
    return replace(material, wish=wish or material.wish, groups=[], texts=[], asked=False, made_up=True)


def known(text: str, material: Material) -> tuple[str, bool]:
    """Without the sentences that nobody can stand for, and whether something is missing now that belongs there."""
    text = _without_unknown_names(text, material)
    kept, lost = [], False
    for one in _sentences(text):
        if _may_stay(one, material):
            kept.append(one)
        else:
            lost = lost or _is_about_the_list(one, material)
    said = re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip()
    if not material.groups:
        return said, not said
    told = [one for one in kept if one.strip() and not GREETS.match(one)]
    # A greeting alone is no answer, and "then [2]" is none when nobody knows after what.
    return said, lost or not told or GOES_ON.match(told[0]) is not None


def _is_about_the_list(sentence: str, material: Material) -> bool:
    bare = MARK.sub(" ◆ ", sentence)
    words = plain(bare)
    if "◆" in words or told_again(bare, material):
        return True
    return not LIVE.search(words) and any(one.search(words) for one in (THEIR_DAY, SOME, LATE))


def _sentences(text: str) -> Iterator[str]:
    """In pieces that make the whole text again."""
    at = 0
    while at < len(text):
        found = SENTENCE.match(text, at)
        end = found.end() if found and found.end() > at else at + 1
        yield text[at:end]
        at = end


def _may_stay(sentence: str, material: Material) -> bool:
    words = plain(MARK.sub(" ◆ ", sentence))
    if not re.search(r"\w|◆", words):
        return True  # only spaces
    told = plain("\n".join([material.main, *(said for _, said in material.texts)]))
    made_up = wants_more(material.wish) and not ASKS_LIVE.search(plain(material.wish))
    if not made_up and any(plain(one[0]).strip() not in told for one in LIVE.finditer(words)):
        return False
    if not material.groups or material.texts:
        return True  # no list to hold it against
    if _counts_too_much(sentence, words, material) or _tells_a_fact(words, material):
        return False
    if _is_empty_as_said(words, material):
        return True
    if QUIET.search(words):
        return False
    return bool(
        "◆" in words or GREETS.match(sentence) or FULLEST.search(words) or EQUAL.search(words) or SOME.search(words)
    ) and not (NOTHING_AT_ALL.search(words) and "◆" not in words)


def _tells_a_fact(words: str, material: Material) -> bool:
    """ "The library closes tomorrow": asked for, and made up out of a task that only has the library in its name."""
    asks = plain(material.wish)
    listed = {_stem(word) for group in material.groups for one in group.entries for word in _words(one.title)}
    said = {_stem(word) for word in _words(words)}
    for one in ASKS_FACT.finditer(asks):
        clause = re.split(r"[?؟.,،;]|\band\b|\bund\b", asks[one.end() :])[0]
        about = {_stem(word) for word in _words(clause) if not USUAL.fullmatch(word)}
        if (about - listed) & said:
            return True
    return False


def _words(text: str) -> list[str]:
    return [word for word in re.findall(r"[^\W\d_]+", plain(text)) if len(word) > 3 or not word.isascii()]


def _stem(word: str) -> str:
    """Rough: enough to see that "closes" is "close", and that "تغلق" is "غلق"."""
    if word.isascii():
        return re.sub(r"(?:ing|es|ed|s|e|en|t)$", "", word) if len(word) > 4 else word.rstrip("se")
    bare = re.sub(r"^(?:و|ف)?(?:ال|لل|[بلك]ال|س?[يتنا])(?=\w{3})", "", word)
    return re.sub(r"(?:ون|ين|ات|ه)$", "", bare) if len(bare) > 4 else bare


def _counts_too_much(sentence: str, words: str, material: Material) -> bool:
    """A number of things is only known for one day, or for what is overdue. The app counts the rest itself."""
    if DONE.search(words) and not any(group.what == "done" for group in material.groups):
        return True
    counted = JUST_ONE.search(words) or any(
        word in COUNTS or word.isdecimal() for word in _without_dates(sentence, material)
    )
    if not counted or not (SOME.search(words) or "◆" in words or HOW_MANY.search(plain(material.wish))):
        return False
    if IN_ALL.search(words) or BEYOND.search(words) or OF_A_KIND.search(words):
        return True
    one_day = any(one.exact for one in dates.find(MARK.sub(" ◆ ", sentence), material.now.date()))
    return "◆" not in words and not one_day and not LATE.search(words)


def _without_dates(sentence: str, material: Material) -> list[str]:
    bare = dates.without(MARK.sub(" ", sentence), material.now.date())
    return plain(re.sub(r"\d{1,2}:\d{2}", " ", bare)).split()


def _is_empty_as_said(words: str, material: Material) -> bool:
    """ "Nothing is overdue", "nothing comes tomorrow": about one thing only, and true."""
    if not NONE.search(words) or not material.whole or "◆" in words or QUIET.search(words):
        return False
    days = {one[1] or one[2] for one in DAY.finditer(words)}
    if LATE.search(words):
        return not any(group.what == "overdue" for group in material.groups)
    if len(days) != 1 or not NOTHING_AT_ALL.search(words):
        return False
    if days & {"today", "heute", "اليوم"}:
        return not any(group.what == "today" for group in material.groups)
    return material.ahead > 0 and not any(
        one.day and (one.day - material.now.date()).days == 1 for group in material.groups for one in group.entries
    )


def _without_unknown_names(text: str, material: Material) -> str:
    """ "Good morning, Alex": nobody told it a name."""
    told = plain("\n".join([material.wish, material.main, *(said for _, said in material.texts)]))

    def name(match: re.Match[str]) -> str:
        said = plain(re.sub(r"^يا\s+", "", match[3])).strip()
        return match[0] if said and match[3][0] not in "[{" and f" {said}" in told else match[1]

    return NAMED.sub(name, text)


def _names_nothing(text: str, material: Material) -> bool:
    """Like "one thing today, and another tomorrow": true, and of no use."""
    if not material.groups or material.texts or MARK.search(text):
        return False
    asks = plain(material.wish)
    return not HOW_MANY.search(asks) and not FULLEST.search(asks) and not FULLEST.search(plain(text))


def _good_start(text: str, material: Material) -> str:
    """The sentences before the first one that can't stay. They make sense without the rest."""
    good = ""
    for end in re.finditer(r"[.!?؟](?=\s|$)", text):
        if check(text[: end.end()], material):
            break
        good = text[: end.end()]
    return good


async def _answer(model: Model, request: Request, most: int) -> str | None:
    """None when it gets so long that nobody will read it. Nobody should have to wait for its end either."""
    text = ""
    async with contextlib.aclosing(model.answer(request)) as pieces:
        async for piece in pieces:
            if isinstance(piece, Text):
                text += piece.text
            if len(text) > most or (isinstance(piece, Ended) and piece.why == "length"):
                return None
    if not text.strip():
        raise ModelProblem("broken", "The answer was empty.")
    return re.sub(r"\((\d{1,2})\)", r"[\1]", text.strip())
