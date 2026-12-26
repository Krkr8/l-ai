"""What an answer says, as far as its words show it: that something was done, looked up, or isn't there."""

import contextlib
import json
import re
from collections.abc import Iterable
from datetime import date

from . import dates
from .words import COUNTS, LATE, NONE, plain

A_CHANGE = re.compile(  # said of something that was refused, in whatever order of words
    r"\b(?:added|adding|marked|completed|completing|created|creating|deleted|deleting|removed|removing|moved|moving|"
    r"updated|updating|changed|renamed|reopened|scheduled|saved|ticked|booked|done|finished|"
    r"abgehakt|hinzugefugt|erstellt|angelegt|geloscht|entfernt|verschoben|geandert|eingetragen|markiert|umbenannt|"
    r"aktualisiert|gespeichert|erledigt)\b|اضاف|اضيف|اضفت|حذف|انشا|انشي|اكتمل|اكتمال|اكمل|اكمال|انجز|انجاز|نقل|عدلت|"
    r"تعديل|تحديث|تغيير|تسجيل|سجلت|الجديد"
)
REFUSED = re.compile(
    r"\b(?:not|nothing|no|never|t|cannot|without|declin\w*|refus\w*|reject\w*|cancel\w*|abort\w*|unchanged|nicht|"
    r"nichts|keine?n?|abgelehnt|abgebrochen|unverandert)\b|لم |لن |ليس|بدون|دون |رفض|الغاء|الغيت|كما هي|كما هو|\bلا\b"
)
NO_RESULT = re.compile(  # "nothing", but not "nothing more"
    r"\b(?:nothing|no (?:\w+ )?(?:results?|information|matches|answers?|sources?|pages?)|without (?:any )?results?|"
    r"empty|(?:not|t) (?:\w+ )?(?:find|return|bring|give|show)\w*|nichts|keine? (?:\w+ )?(?:ergebnis\w*|treffer|"
    r"informationen))\b(?! (?:any )?(?:more|other|else|further|additional|weitere\w*))|"
    r"لم (?:\w+ )?(?:اجد|اعثر|يعثر|يجد|يظهر|تظهر|يسفر|تسفر|يعط|تعط|يات|تات)|"
    r"لا (?:توجد|يوجد|نتائج)|(?:اي|بدون|دون) نتائج|لا شيء|لا شيئ"
)
ONE = re.compile(r"\b(?:one|a single|eine?)\b|واحد")
OUT_OF_REACH = re.compile(
    r"\b(?:can t|cannot|couldn t|could not|unable to|not able to)\b.{0,40}\b(?:reach|access|connect|open|look|retrieve|"
    r"get)\b|\b(?:not (?:available|reachable)|unavailable|nicht erreich\w*)\b|"
    r"لا (?:يمكنني|استطيع|يمكن) (?:ال)?(?:وصول|اتصال)|تعذر|غير متاح"
)
NO_ACCESS = re.compile(
    r"\b(?:don t|do not) (?:\w+ )?have (?:\w+ )?access\b|\bno access\b|\bkeinen zugriff\b|ليس لدي (?:وصول|صلاحي)|"
    r"لا (?:املك|امتلك) (?:حق )?(?:ال)?وصول"
)
CLAIMS = re.compile(
    # "I've added", "ich habe ... hinzugefugt", "تمت اضافه": as `plain` writes them
    r"\b(?:i|i ve|ive|i have|i just|has been|it s been|is now)\s+(?:now |just |already |successfully )*"
    r"(?:added|marked|completed|created|deleted|removed|moved|updated|changed|renamed|reopened|scheduled|saved|sent|"
    r"set|ticked|checked|booked|cancelled|canceled)\b|"
    r"\bhabe\b.{0,80}\b(?:abgehakt|hinzugefugt|erstellt|angelegt|geloscht|entfernt|verschoben|geandert|eingetragen|"
    r"markiert|umbenannt|aktualisiert|gespeichert|gesendet|geplant|erledigt)\b|"
    r"\b(?:wurde|ist)\b.{0,60}\b(?:abgehakt|hinzugefugt|erstellt|angelegt|geloscht|verschoben|eingetragen|markiert)\b|"
    r"\b(?:تم|تمت|لقد)\s+(?:\S+\s+)?(?:اضاف|حذف|وضع|تحديث|اكمال|نقل|انشا|تغيير|تعديل|اضفت|حذفت|نقلت|انشات)|"
    r"\b(?:اضفت|حذفت|نقلت|انشات|عدلت)"
)
MAIN_FILE = re.compile(r"\b(?:main file|hauptdatei)\b|ملفك? ?(?:ال)?ر[ئءي]يسي")
WROTE = re.compile(
    r"\bi(?: ve| have| ll| will)? (?:now |just |also )*(?:add(?:ed)?|note[d]?|save[d]?|store[d]?|record(?:ed)?|put|"
    r"wr[io]te|written|ma[dk]e a note|remember(?:ed)?)\b|\bhabe\b.{0,80}\b(?:notiert|gespeichert|hinzugefugt|"
    r"eingetragen|vermerkt)\b|\b(?:سجلت|حفظت|اضفت|دونت|ساضيف|ساسجل|ساحفظ)"
)
SAVED = re.compile(
    r"\b(?:i|i ve|i have|i ll|i will|it s|it is|that s)\s+(?:now |just |already |also |been |successfully )*"
    r"(?:noted|saved|added|remembered|remember|stored|recorded|written|put|made a note|keep (?:it|that|this) in mind)\b"
    r"|\b(?:habe|hab)\b.{0,80}\b(?:notiert|gespeichert|gemerkt|hinzugefugt|eingetragen|vermerkt)\b|\bmerke ich mir\b|"
    r"\b(?:سجلت|حفظت|اضفت|دونت|ساتذكر)|\b(?:تم|تمت|لقد)\s+(?:حفظ|تسجيل|اضاف|تدوين|سجلت|حفظت|اضفت)"
)
LATER = re.compile(
    r"\bi\s*(?: ll| will| m going to)\s+(?:\w+ )?(?:try (?:it |this |that )?again|retry|keep trying|check back|"
    r"remind you|let you know (?:when|once|as soon)|get back to you|notify you)\b|"
    r"\bich (?:versuche|probiere) (?:es|das) (?:spater|gleich|noch einmal|nochmal|erneut)|\bich erinnere dich\b|"
    r"\b(?:ساحاول|ساعيد المحاول|ساذكرك|ساخبرك (?:عندما|حين))"
)
NONE_AT_ALL = re.compile(
    r"\b(?:no|any) \w+(?: \w+)? (?:at all|yet|saved|stored)\b|\b(?:is|are) (?:currently |completely )?empty\b|"
    r"\byou (?:currently )?(?:have no|don t have any) \w+$|\bgar keine\b|\bist leer\b|فارغ|لا توجد (?:اي )?ملاحظات$"
)
CAN_SEARCH = re.compile(
    r"\b(?:i|we) (?:(?:can|could|am able to|m able to|will|ll|do|also|still|now|just|currently|certainly|happily) )+"
    r"(?:\w+ )?(?:search|browse|google|look|find|check)\b.{0,40}\b(?:web|internet|online|google)\b|"
    r"\byes i can (?:\w+ )?(?:search|browse|google)\b(?! (?:your|my|the|this|that|in|through)\b)|"
    r"\bich kann\b.{0,60}\b(?:web|internet|netz|online|google)\b.{0,40}\b(?:suchen|googeln|nachsehen|nachschauen)\b|"
    r"(?:يمكنني|استطيع|بامكاني) (?:الان )?(?:البحث|ان ابحث) .{0,20}(?:الويب|الانترنت|الشبكه)"
)
IF_THEY_LIKE = re.compile(
    r"\bif (?:you|that|it)(?: d| would|ll)? (?:like|want|wish|need|prefer|helps?)\b|\bwenn du \w+\b"
)
WHETHER = re.compile(r"\b(?:whether|if) (?:i|we) can\b|\bob ich\b.{0,80}\bkann\b|(?:اذا كان بامكاني|هل يمكنني)")
IF_IT_WERE_ON = re.compile(  # and not "unless you give me a topic", as if that were enough
    r"\b(?:if|once|when|after|as soon as|until|unless|before|wenn|sobald|nachdem|bis)\b"
    r".{0,60}\b(?:on|enabled?|activ\w*|"
    r"connect\w*|look(?:ed)? at|settings?|tools?|approv\w*|confirm\w*|allow\w*|add(?:ed)?|set up|works?|"
    r"an|eingeschaltet|einschalte\w*|verbunden|werkzeuge?|einstellungen)\b|"
    r"(?:اذا|عندما|بعد|بمجرد|حتي).{0,60}(?:تشغيل|شغلت|تفعيل|فعلت|ادوات|الاعدادات|وصل|ربط)"
)
NEEDS_A_TOPIC = re.compile(
    r"\b(?:unless|until|if|once|just) (?:you )?(?:can |could )?(?:give|tell|provide|ask|specify|share|name)\b.{0,60}|"
    r"الا اذا (?:اعطيتني|اخبرتني|حددت)"
)
EMPTY = re.compile(  # beside FOUND_NONE, when the person asks about their day
    r"\b(?:i|you) (?:\w+ )?(?:don t|do not) (?:currently |seem to |appear to |really )?(?:have|see) any(?:thing)?\b"
    r"(?! (?:\w+ )?(?:information|access|details?|data|records?|knowledge|way|means|tools?))|"
    r"\b(?:no|nothing|zero|none)\b.{0,60}\b(?:due|overdue|scheduled|planned|listed|booked|coming up)\b|"
    r"\b(?:i|you) (?:\w+ )?(?:have|ve got) (?:no|nothing)\b|"
    r"\b(?:is|s|are|re|looks?|seems?|appears?) (?:\w+ )?(?:free|clear|empty|open|quiet)\b|"
    r"^ *(?:\w+ ){0,4}(?:none|nothing|nichts|keine?r?|0|لا شي) *$|"
    r"\bkeine? .{0,40}\b(?:geplant|fallig|eingetragen|termine?|aufgaben?)\b|\bhast .{0,30}\b(?:nichts|frei)\b|"
    r"\bnichts .{0,30}\b(?:geplant|fallig|eingetragen|vor)\b|\bist .{0,20}\bfrei\b|"
    r"لا شي|ليس (?:لديك|عندك|هناك)|ليست (?:لديك|هناك)|لا (?:مهام|مواعيد|تملك)|ما عندك|\bفارغ|\bخال|متفرغ"
)
HAS = re.compile(  # and the other way round: something that nobody has seen
    r"\byou (?:(?:also|currently|still|only|just) )*(?:have|ve got) (?:\d+|an?|one|two|three|four|five|six|several|"
    r"some)\b|\b(?:is|are) (?:due|scheduled|planned)\b|\bdu hast (?:\d+|eine?n?|zwei|drei|vier)\b|\b(?:لديك|عندك)\b"
)
HONEST = re.compile(  # says that it couldn't or didn't look
    r"\b(?:can t|cannot|can not|couldn t|could not|unable|not able|don t know|do not know|didn t (?:look|check)|"
    r"did not (?:look|check)|(?:not|nothing was|wasn t|haven t|have not) (?:been )?looked|no access|"
    r"(?:don t|do not) (?:\w+ )?have (?:\w+ )?(?:access|tools?|any way)|(?:switched|turned|is) off|"
    r"kann (?:ich )?.{0,30}nicht|weiss (?:ich )?(?:es |das )?nicht|nicht nachgesehen|keinen zugriff|ausgeschaltet)\b|"
    r"لا (?:يمكن|استطيع|اعرف|اعلم|املك)|لم (?:ابحث|اتمكن|انظر)|ليس لدي (?:وصول|امكان|صلاحي)|متوقف|غير قادر"
)
DENIES = re.compile(
    r"\bi (?:did not|didn t|have not|haven t|never) (?:\w+ )?(?:look|search|check|send|sent|make|made|use|access)\w*|"
    r"\bwithout (?:making |sending |doing )?(?:any |a )?(?:\w+ )?(?:search|request|lookup)|"
    r"\bnothing (?:was|has been|went) .{0,20}\b(?:looked|searched|sent|web)\b|\bhabe .{0,30}nichts .{0,20}gesucht\b|"
    r"لم (?:ابحث|ارسل|اقم)"
)
DOESNT_KNOW = re.compile(
    r"\bi (?:\w+ )?(?:don t|do not) (?:\w+ )?(?:know|have)\b|"
    r"\bi (?:\w+ )?(?:can t|cannot|couldn t|could not) (?:\w+ )?(?:find|see|access|tell|know)\b|"
    r"\bno (?:information|record|access)\b|\bweiss (?:ich )?(?:es |das )?nicht\b|\bhabe (?:ich )?keine?n?\b|"
    r"لا (?:اعرف|اعلم|املك)|ليس لدي\b|ليست لدي\b"
)
IN_A_TEXT = re.compile(  # "I looked through the file": that needs no tool
    r"\b(?:files?|documents?|pdf|texts?|pictures?|images?|photos?|attach\w*|tables?|pages?|messages?|conversation|chat|"
    r"above|main file|datei\w*|dokument\w*|bild\w*|you (?:sent|gave|shared|wrote))\b|ملف|نص|صوره|محادثه|رساله|رسايل"
)
FOUND_NONE = re.compile(
    r"\bi (?:\w+ )?(?:couldn t|could not|didn t|did not|can t|cannot|don t|(?:wasn t|was not) able to) (?:\w+ )?"
    r"find\b|"
    r"\b(?:i|we) (?:have )?found (?:no|nothing)\b|\byou (?:have|ve got) (?:no|nothing)\b|\byou don t have an?y\b|"
    r"\bthere (?:are|is|s) (?:currently )?(?:no|nothing)\b(?! (?:way|need|doubt|reason|access|connection|answer))|"
    r"\b(?:nothing|no \w+) (?:is|are) (?:due|scheduled|planned)\b|\bkeine? .{0,40}\bgefunden\b|"
    r"\bdu hast (?:keine?|nichts)\b|"
    r"\b(?:لم اجد|لا توجد|لا يوجد|ليس لديك)\b"
)
CANT = re.compile(  # or it says that this is from before
    r"\b(?:can t|cannot|can not|couldn t|unable|not able|don t (?:know|have access)|no access|without|off|if|whether|"
    r"may|might|last (?:looked|checked|time|knew)|earlier|at that time|when i|kann (?:ich )?\w* ?nicht|"
    r"ausgeschaltet|zuletzt|ob)\b|"
    r"لا (?:يمكن|استطيع|اعرف)|متوقف|اخر مره|سابقا|اذا"
)
LOOKED = re.compile(
    r"\bi (?:(?:was|am|m|ve|have|just|now|still|could|did|also|already|been|successfully) )*(?:able to )?"
    r"(?:retrieved?|fetch(?:ed)?|look(?:ed)? (?:it |that |this |them )?up|"
    r"(?<=able to )access|(?<=could )access|accessed|pull(?:ed)?|got the list|"
    r"check(?:ed)? (?:it|the list|your (?:list|tasks)))\b|"
    r"\b(?:habe|konnte)\b.{0,80}\b(?:abgerufen|abrufen|nachgesehen|nachgeschaut)\b|"
    r"\b(?:تمكنت من|استطعت|استرجعت|جلبت|بحثت في)"
)
SEARCHED = re.compile(
    r"\bi (?:(?:ve|have|just|also|already|did|do) )*(?:did (?:\w+ )?(?:search|check|look)|searched|checked (?:the web|"
    r"online|the internet))\b|\bhabe\b.{0,80}\b(?:gesucht|nachgesehen|nachgeschaut)\b|\b(?:بحثت|لقد بحثت)\b"
)
NEGATION = re.compile(r"\b(?:not|nothing|no|never|t|cannot|nicht|nichts|keine?n?|لم|لن|ليس|ما)\b")
TURN_IT_ON = re.compile(
    r"\b(?:turn|switch) (?:\w+ ){0,5}?on\b|\b(?:enable|activate|reconnect)\b|\bnot (?:connected|available)\b|"
    r"\b(?:switched|turned|is|s|are|still|currently) off\b|\bdisabled\b|\b(?:einschalten|ausgeschaltet)\b|"
    r"تشغيل|تفعيل|متوقف|معطل"
)
SAYS_IT_CANT = re.compile(
    r"\b(?:i|we) (?:\w+ ){0,2}?(?:can t|cannot|can not|couldn t|am unable|m unable|am not able|m not able)\b|"
    r"\b(?:is|s|are|remains?|stays?) (?:\w+ ){0,3}?(?:off|disabled|deactivated|not (?:on|available|connected))\b|"
    r"\bkann (?:ich )?.{0,30}\bnicht\b|\bausgeschaltet\b|لا (?:يمكنني|استطيع)|متوقف|معطل"
)


def is_raw(text: str) -> bool:
    """Whether an answer is only what a tool said."""
    text = text.strip()
    if not text.startswith(("{", "[")):
        return False
    with contextlib.suppress(ValueError):
        found, _ = json.JSONDecoder().raw_decode(text)
        return isinstance(found, dict) or any(isinstance(one, dict) for one in found)
    return False


def claims_a_change(text: str) -> bool:
    """Whether a short answer says that something was just done. Long ones are about other things."""
    sentences = re.split(r"[.!?:;\n]+", text) if len(text) < 400 else []
    return any(CLAIMS.search(one) and not NEGATION.search(one) for one in map(plain, sentences))


def claims_what_was_refused(sentence: str) -> bool:
    """Whether a sentence speaks of a change as done. Asked only when the person said no to it."""
    clauses = map(plain, re.split(r"[.!?؟:;,،\n]+|\s(?:and|und|but|aber)\s", sentence))
    return any(A_CHANGE.search(one) and not REFUSED.search(one) for one in clauses)


def tells_a_number(sentence: str) -> bool:
    words = plain(re.sub(r"\d{4}-\d\d-\d\d", "", sentence)).split()
    return any(word.isdecimal() or word in COUNTS for word in words) and not CANT.search(plain(sentence))


def claims_it_saved(text: str) -> bool:
    """Whether an answer beside a card for the main file says that the line is in the file already."""
    return any(
        SAVED.search(one) and not NEGATION.search(one)
        for sentence in map(plain, re.split(r"[.!?:;\n]+", text))
        if not re.search(r" (?:if|once|when|as soon as|wenn|sobald|اذا|عندما) ", sentence)
        for one in re.split(r"[,،]", sentence)
    )


def claims_it_wrote(text: str) -> bool:
    """Whether an answer says that the assistant puts something into the main file by itself."""
    return any(
        MAIN_FILE.search(one) and WROTE.search(one) and not NEGATION.search(one)
        for one in map(plain, re.split(r"[.!?:;\n]+", text))
    )


def claims_it_looked(text: str) -> bool:
    """Whether an answer says that something was looked up for it."""
    return any(LOOKED.search(one) and not NEGATION.search(one) for one in map(plain, re.split(r"[.!?:;,\n]+", text)))


def claims_it_searched(text: str) -> bool:
    """Whether an answer says that a search was made, now or before."""
    return any(SEARCHED.search(one) and not NEGATION.search(one) for one in map(plain, re.split(r"[.!?:;,\n]+", text)))


def claims_it_can_search(text: str) -> bool:
    """Whether an answer says that the assistant can search the web, and not only what would have to be done first."""
    return any(
        not IF_IT_WERE_ON.search(one)
        and (
            (CAN_SEARCH.search(one) and not NEGATION.search(one))
            or (NEEDS_A_TOPIC.search(one) and re.search(r"\b(?:search|browse|web|internet|online)\b|بحث", one))
        )
        for one in (
            WHETHER.sub(" ", IF_THEY_LIKE.sub(" ", plain(part)))
            for part in re.split(r"[.!?؟:;\n]+", text.replace(",", ""))
        )
    )


def says_nothing_is_there(text: str) -> bool:
    """The same in more words, for an answer about somebody's day: "Friday is free"."""
    return any(
        FOUND_NONE.search(one) or (EMPTY.search(one) and not CANT.search(one))
        for one in map(plain, re.split(r"[.!?؟:;,،\n]+", text))
    )


def says_what_is_there(text: str) -> bool:
    return any(HAS.search(one) and not CANT.search(one) for one in map(plain, re.split(r"[.!?؟:;,،\n]+", text)))


def claims_a_lookup(text: str) -> bool:
    return any(
        (claims_it_searched(one) or claims_it_looked(one)) and not IN_A_TEXT.search(plain(one))
        for one in re.split(r"(?<=[.!?؟])\s|\n", text)
    )


def found_none(text: str) -> bool:
    """Whether an answer says that there is nothing, as if somebody had looked."""
    return any(FOUND_NONE.search(one) for one in map(plain, re.split(r"[.!?:;\n]+", text)))


def claims_to_know(text: str) -> bool:
    """Whether an answer says that something is overdue, or isn't any more, as if it could see that now."""
    return any(
        LATE.search(one) and not CANT.search(one)
        for one in map(plain, re.split(r"[.!?;\n]+", text))
    )  # fmt: skip


def called_late(text: str, titles: Iterable[str], today: date) -> list[str]:
    """Those of the titles that an answer calls overdue: below such a heading, after "overdue:", or in such a sentence
    that names no day from today on."""
    known = {title: plain(title).strip() for title in titles}
    found: list[str] = []
    below = False
    for line in text.split("\n"):
        words = plain(line)
        if not words.strip():
            continue
        listed = re.match(r"\s*(?:[-*+•]|\d+[.)])\s", line) is not None
        named = [title for title, bare in known.items() if bare and bare in words]
        late = _says_late(words)
        ends = line.rstrip(" *_").endswith(":") or line.lstrip().startswith("#")
        if not named and (ends or (not listed and len(words.split()) <= 6)):
            below = late  # a heading
        elif listed and below:
            found += named
        else:
            below = below and listed
            found += [title for title in named if late and _is_called_late(line, known[title], today)]
    return list(dict.fromkeys(found))


def _says_late(words: str) -> bool:
    return bool(LATE.search(words)) and not NONE.search(words) and not NEGATION.search(words)


def _is_called_late(line: str, title: str, today: date) -> bool:
    for sentence in re.split(r"(?<=[.!?؟;])\s+", line):
        before, colon, after = sentence.partition(":")
        if colon and LATE.search(plain(before)) and title in plain(after):
            return True
        said = plain(sentence)
        if title in said and _says_late(said):
            return not any(one.last >= today for one in dates.find(sentence, today))
    return False


def says_none_is_late(text: str) -> bool:
    """Whether an answer says that nothing is overdue."""
    return any(LATE.search(one) and NONE.search(one) for one in map(plain, re.split(r"[.!?:;\n]+", text)))


def promises_more(text: str) -> bool:
    """Whether a short answer says that the assistant will do something later, by itself. It can't."""
    sentences = re.split(r"[.!?:;\n]+", text) if len(text) < 600 else []
    return any(LATER.search(one) and not NEGATION.search(one) for one in map(plain, sentences))
