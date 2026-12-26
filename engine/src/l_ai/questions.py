"""What a message of the person asks, tells or wants, as far as its words show it."""

import re
from datetime import date

from . import dates
from .words import HOW_MANY, plain

AN_ORDER = re.compile(  # at the beginning of a sentence, for something that stands in a list
    r"^ *(?:(?:please|and|also|then|now|ok|okay|bitte|und|dann|من فضلك) +)*"
    r"(?:(?:can|could|will|would) you (?:please )?)?"
    r"(?:add|complete|finish|mark|tick|check off|delete|remove|move|postpone|rename|cancel|reopen|losch\w*|streich\w*|"
    r"verschieb\w*|hake?|erledig\w*|اضف|اكمل|انه|احذف|امسح|انقل|اجل|علم|الغ)\b"
)
HOW_MANY_THERE = re.compile(
    r"\b(?:how many|number of|count|wie viele?)\b.{0,40}\b(?:tasks?|to ?dos?|reminders?|appointments?|errands?|"
    r"aufgaben?|termine?)\b|(?:كم|عدد) (?:\w+ )?(?:مهم|مهام|موعد)"
)
WHAT_IS_LEFT = re.compile(
    r"\b(?:left|remain\w*|still (?:open|there|due)|open|ubrig|verbleib\w*|noch (?:offen|da))\b|بقي|تبقي|باقي"
)
OTHER_THINGS = re.compile(  # "how many tasks did I finish", "how many tasks can one do in a day"
    r"\b(?:did|done|finished|completed|can|could|should|would|erledigt|geschafft|kann|sollte)\b|انجز|اكمل"
)
ONLY_HOW_MANY = re.compile(  # the words of a question about all there is, and about nothing special
    r"how|many|tasks?|to|dos?|i|have|left|are|there|in|total|all|altogether|now|still|open|remain(?:ing)?|currently|my|"
    r"and|so|then|after|that|this|will|be|of|them|is|the|number|what|s|on|list|wie|viele|aufgaben|habe|ich|noch|offen|insgesamt|sind|es|ubrig|"
    r"jetzt|und|و?كم|عدد|مهمه|مهام|المهام|لدي|عندي|بقيت?|[ست]?تبقت?|س?[تي]بقي|(?:ال)?(?:متبقيه|باقيه)|الان|حاليا|بعد|ذلك|(?:ال)?مفتوحه|في|"
    r"المجموع|هناك|من|لا|"
    r"تزال|ما|زالت"
)
THEIRS = re.compile(  # beside a day: "what do I have on Friday"
    r"\b(?:do i have|have i got|i have|am i|is there anything|anything|what is|what s|busy|free|quiet|frei|"
    r"habe ich|bin ich|was ist|steht)\b|"
    r"لدي|عندي|هل انا|ماذا يوجد|علي"
)
EVERY = re.compile(  # then a day that isn't named can still have something
    r"\b(?:every|each|daily|weekdays?|weekends?|always|except|other days?|jede\w*|taglich|werktags|immer|ausser)\b|"
    r"كل|يوميا|دايما|ماعدا|الا "
)
OWN_DAY = re.compile(
    r"\b(?:do i have|have i(?: got)?|what i have|if i have|am i|anything|busy|free|what (?:is|s) (?:on|up|planned)|"
    r"habe ich|bin ich|frei|was steht)\b|لدي|عندي|هل انا|متفرغ|مشغول"
)
REQUEST = re.compile(
    r"^ +(?:(?:please|and|also|then|now|ok|okay|bitte|und|dann|jetzt|من فضلك) +)*(?:tell|show|list|give|let|say|check|"
    r"look|find|remind|add|create|put|move|set|mark|search|what|which|how|when|where|who|is|are|do|does|did|am|can|"
    r"could|will|would|sag\w*|zeig\w*|nenn\w*|such\w*|erinner\w*|fug\w*|was|wie|wann|ist|sind|habe ich|bin ich|"
    r"اخبرني|قل|اعرض|ذكرني|اضف|ابحث|هل|ما|ماذا|كم|متي)\b"
)
ABOUT_A_PLAN = re.compile(r"\b(?:plan|schedule|timetable|training|above|stundenplan|zeitplan|oben)\b|خطه|خطتي|جدول")
ASKS_WHAT_WAS_DONE = re.compile(
    r"\b(?:did|have|has|were|was|which|what)\b.{0,60}\b(?:look(?:ed)? (?:\w+ )?up|search(?:ed)?|sen[dt]|googled?)\b|"
    r"\b(?:which|what|how many)\b.{0,30}\b(?:searches|lookups|requests)\b|"
    r"\bwhat (?:did|have) you (?:find|found|seen?|got?)\b|\bwas hast du gefunden\b|ماذا وجدت|"
    r"\b(?:welche|wie viele)\b.{0,30}\b(?:suchen|suchanfragen|abfragen)\b|(?:اي|كم) (?:عمليات |عمليه )?بحث|"
    r"\b(?:hast|wurde|was)\b.{0,60}\b(?:gesucht|nachgesehen|nachgeschaut|gesendet)\b|"
    r"(?:هل|ماذا|ما) .{0,40}(?:بحثت|البحث|ارسلت|ارسال)"
)
MINE = re.compile(r"\b(?:my|mine|our|mein\w*|unser\w*)\b|\b\w{2,}[^\W\d_a-z]ي\b")
WHAT_WAS_DONE = re.compile(  # the person asks about an earlier answer
    r"\b(?:did|have|had|were|was) (?:you|it|that)\b|\b(?:searched|looked|checked|earlier|before)\b|"
    r"\b(?:hast|hattest) du\b|\b(?:gesucht|nachgesehen|vorhin)\b|هل بحثت|بحثت|هل نظرت|سابقا"
)
REMEMBER = re.compile(
    r"\b(?:remember|main file|keep in mind|don t forget that|merk\w*|hauptdatei|behalte)\b|تذكر|احفظ|الملف الرئيسي"
)
WANTS_RAW = re.compile(r"\b(?:json|raw|rohdaten|code)\b")
TELLS = re.compile(
    r"^ (?:(?:also|and|but|hi|hello|und|aber|hallo) )*(?:i|my|we|our|ich|mein\w*|wir|unser\w*|انا|نحن)\b"
)
QUESTION = re.compile(
    r"^ +(?:(?:and|also|then|oh|ok|please|und|auch|dann|bitte) +)*"
    r"(?:how|what|which|when|where|who|why|is|are|am i|do i|does|did|tell me|show me|list|"
    r"wie|was|welche\w*|wann|wo|wer|warum|ist|sind|habe ich|sag mir|zeig mir)\b|"
    r"^ +و?(?:كم|ما|ماذا|هل|متي|اين|من|اي|اخبرني|قل لي)\b"
)
AROUND_A_DAY = re.compile(r"\s*\b(?:on|am|يوم|في)$|^(?:on|am|يوم|في)\b\s*|^(?:on|am)$", re.I)
CHANGE = re.compile(
    r"\b(?:add|create|make|put|move|set|mark|change|delete|remove|remind|rename|plan|schedule|book|note|write|enter|"
    r"send|reply|call|invite|start|stop|play|order|buy|pay|postpone|finish|complete|done|update|cancel|save|new|"
    r"trag\w*|leg\w*|losch\w*|erinner\w*|verschieb\w*|"
    r"erstell\w*|streich\w*|hake?|notier\w*|setz\w*)\b|اضف|اضافه|انشي|احذف|انقل|غير|ذكرني|سجل|اجل|ضع|انهيت|اكتب|حدد"
)
ASKS_IF_IT_CAN = re.compile(
    r"\b(?:can|could|are) you\b.{0,30}\b(?:search|look|browse|use|see|access|connected)\b|"
    r"\bkannst du\b.{0,40}\b(?:suchen|nachsehen|nachschauen|benutzen|nutzen)\b|هل (?:يمكنك|تستطيع)"
)


def asks_to_remember(text: str) -> bool:
    return bool(REMEMBER.search(plain(text)))


def only_asks(text: str) -> bool:
    """Whether the person only asked something, and told nothing about themselves that is worth keeping."""
    sentences = [one.strip() for one in re.findall(r"[^.!?؟\n]+[.!?؟]*", text) if one.strip()]
    if asks_to_remember(text) or not sentences or any(one[-1] not in "?؟" for one in sentences):
        return False
    return not any(TELLS.search(plain(clause)) for one in sentences for clause in re.split("[,،;]", one)[:-1])


def told_in(text: str) -> str:
    """What the person tells in a message, without what they ask or want: "gym on Monday. Is Tuesday free?" """
    told = []
    for one in re.findall(r"[^.!?؟\n]+[.!?؟]*", text):
        said, asked = one.strip(), ""
        if said.endswith(("?", "؟")):  # "My plan is gym on Monday, is Tuesday free?"
            said, _, asked = said.rpartition("،" if "،" in said else ",")
            said = said if asked and TELLS.search(plain(said)) else ""
        if said and not REQUEST.search(plain(said)):
            told.append(said)
    return "\n".join(told)


def asks_beside_an_order(text: str) -> bool:
    """ "Delete the car task. And how many are left this week?": a no to the first is no answer to the second."""
    parts = [
        one for one in re.split(r"[.!?؟;\n]+|[,،]\s|\s(?:and|und|also)\s|\s(?=و(?:كم|ما|هل|متي|متى|اين|أين))", text)
    ]
    parts = [plain(one) for one in parts if len(one.split()) > 1]
    return len(parts) > 1 and any(QUESTION.search(one) for one in parts)


def gives_an_order(text: str) -> bool:
    """ "Complete the car task, and how many are left?" Not "what did I complete?"."""
    return any(AN_ORDER.search(plain(one)) for one in re.split(r"[.!?؟;\n]+", text))


def the_count(text: str) -> list[str]:
    """The parts of a message that ask how many there are: "Complete the car task, *and how many are left*?"."""
    parts = re.split(
        r"[.!?؟;,،\n]+|\s(?=(?:and|und|then)\s(?:(?:then|also)\s)?(?:how many|wie viel))|\s(?=و\s?كم\b)",
        text,
        flags=re.I,
    )
    return [one for one in parts if HOW_MANY.search(plain(one))]


def asks_how_many(text: str) -> bool:
    """ "How many tasks are open?" Not how many somebody finished, or how many one can do in a day."""
    asks = plain(". ".join(the_count(text)))
    return HOW_MANY_THERE.search(asks) is not None and not OTHER_THINGS.search(asks)


def asks_for_a_change(text: str) -> bool:
    return CHANGE.search(plain(text)) is not None


def asked_in(text: str) -> list[str]:
    """The other half of [told_in]: what the person asks or wants."""
    asked = []
    for one in re.findall(r"[^.!?؟\n]+[.!?؟]*", text):
        said = one.strip()
        if said.endswith(("?", "؟")):
            before, _, after = said.rpartition("،" if "،" in said else ",")
            asked.append(after if after and TELLS.search(plain(before)) else said)
        elif said and REQUEST.search(plain(said)):
            asked.append(said)
    return asked


def by_day(plan: str, today: date) -> list[tuple[date, str]]:
    """The parts of a plan with their day, whether it stands in front ("Monday running, then a rest") or behind
    ("a run and yoga on Monday")."""
    entries: list[tuple[date, str]] = []
    days: list[date] = []  # of the last part that named some
    new = False  # nothing stands on them yet
    behind = False  # the last part ended with its day
    waiting: list[str] = []  # what belongs to a day that comes later
    for part in re.split(r"[,،;.!\n]+|:\s|\s(?:and|und|then|dann)\s|\s(?:و|ثم )(?=\w)", plan):
        words = " ".join(part.split()).strip(" :-–")
        if not words:
            continue
        found = dates.find(words, today)
        named = [one.first for one in found]
        bare = AROUND_A_DAY.sub("", " ".join(dates.without(words, today).split())).strip(" :-–")
        if not named:
            if behind or not days:
                waiting.append(words)
            else:
                entries += [(day, words) for day in days]
                new = False
            continue
        if not bare:
            if behind:  # "a run on Monday and Thursday"
                entries += [(day, entries[-1][1]) for day in named]
            else:  # "Monday and Thursday a run"
                days, new = [*days, *named] if new else named, True
            continue
        behind = found[-1].at[1] >= len(words) and found[0].at[0] > 0
        days, new = [*days, *named] if new and not behind else named, False
        entries += [(day, one) for day in days for one in ([*waiting, bare] if behind else [bare])]
        waiting = []
    if behind and waiting:
        entries += [(day, one) for day in days for one in waiting]
    return entries
