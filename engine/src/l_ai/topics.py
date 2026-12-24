"""Which of the tools that L-Ai brings along belong to a question.

There are a dozen of them. A small model that gets all with every "hello" becomes slow and uses the wrong one, and a
cloud would be paid for reading them. So each comes along only when the person speaks of its subject.
"""

import re

from .builtin import APPS, CALENDAR, CHATS, COMPUTER, PROGRAMS, REMINDERS, SAVE, SCREEN, SUMS, WEATHER
from .words import plain

# In English, German and Arabic, for text as [plain] writes it, and as people write in a hurry.
ABOUT: dict[str, re.Pattern[str]] = {
    COMPUTER: re.compile(
        r"\b(?:pc|computer\w*|laptop\w*|notebook|macbook|desktop|machine|device|rechner\w*|specs?|spics?|"
        r"specifications?|hardware|gpus?|v?ram|cpus?|processors?|prozessor\w*|graphics?|grafik\w*|nvidia|geforce|rtx|"
        r"radeon|(?:disk|free|hard) (?:space|drives?)|ssd|speicher\w*|(?:operating )?system|windows|linux|"
        r"(?:llms?|ai|local|language|other|better|bigger|larger|powerful|new) models?|models? .{0,40}\brun|"
        r"run .{0,40}\bmodels?)\b|"
        r"حاسوب|كمبيوتر|كومبيوتر|لابتوب|حاسبت|جهازي|الجهاز|مواصفات|معالج|كرت الشاشه|بطاقه الرسوم|الرام|النماذج|نموذج"
    ),
    REMINDERS: re.compile(
        r"\b(?:remind\w*|timers?|alarms?|wake me|(?:tell|ping|notify|nudge|alert) me (?:in|at|when|to|tomorrow|again)|"
        r"don t let me forget|erinner\w*|wecker\w*|weck\w* mich|timer\w*|"
        r"sag mir (?:in|um) .{0,20}bescheid)\b|ذكرني|ذكريني|تذكير|فكرني|نبهني|منبه|موقت|ايقظني|صحيني"
    ),
    CHATS: re.compile(
        r"\b(?:(?:another|other|earlier|previous|last|old|older|past|different|former) (?:chats?|conversations?|time)|"
        r"(?:my|our|all) (?:\w+ )?(?:chats|conversations)|chat history|(?:have|did|had) (?:we|i|"
        r"you) (?:\w+ )?(?:talk\w*|"
        r"spoken?|sa(?:id|y)|discuss\w*|tell|told|chat\w*|mention\w*|decide\w*|ask\w*|agree\w*|write|wrote|"
        r"recommend\w*|"
        r"suggest\w*)|we (?:\w+ )?(?:talked|spoke|discussed|chatted|decided|agreed|said|wrote)|(?:i|"
        r"you) (?:\w+ )?(?:told|"
        r"said|mentioned|recommended|suggested|wrote|asked)|remember (?:when|what|that|the|our|my)|"
        r"(?:last|yesterday|the other) (?:time|week|month|day)|(?:andere\w*|fruhere\w*|letzte\w*|alte\w*) "
        r"(?:chats?|gesprache?\w*|unterhaltung\w*|mal)|haben wir .{0,60}(?:gesprochen|besprochen|gesagt|geredet)|"
        r"habe? ich (?:dir )?.{0,60}(?:gesagt|erzahlt|gefragt)|hast du .{0,60}(?:gesagt|empfohlen|vorgeschlagen))\b|"
        r"(?:محادثه|محادثات|دردشه) (?:اخري|سابقه|قديمه)|المحادثات|(?:تحدثنا|تكلمنا|حكينا|ناقشنا|اتفقنا)|قلت (?:لك|لي)|"
        r"اخبرتك|المره (?:السابقه|الماضيه)|هل تذكر|تتذكر"
    ),
    WEATHER: re.compile(
        r"\b(?:weather|forecast|rain\w*|snow\w*|sunny|sunshine|sunrise|sunset|cloudy|windy|storm\w*|umbrella|"
        r"temperatures?|"
        r"degrees|celsius|fahrenheit|humid\w*|(?:hot|cold|warm|cool|freezing) (?:is it|outside|today|tomorrow|"
        r"tonight|will|"
        r"in)|how (?:hot|cold|warm)|(?:need|wear|take) (?:a |my )?(?:jacket|coat)|wetter\w*|regen\w*|regnet|regnen|"
        r"schnei\w*|"
        r"schnee|sonnig|sonnenaufgang|sonnenuntergang|regenschirm|temperatur\w*|grad|wie (?:warm|kalt|heiss))\b|"
        r"طقس|الجو|مطر|تمطر|ثلج|حراره|درجه|مشمس|غايم|عاصفه|رياح|مظله|شروق|غروب"
    ),
    CALENDAR: re.compile(
        r"\b(?:calendars?|appointments?|meetings?|events?|agenda|schedule\w*|busy|free|available|planned|plans|booked|"
        r"what s on|kalender\w*|termine?\w*|besprechung\w*|frei|geplant|vor)\b|"
        r"تقويم|موعد|مواعيد|اجتماع|مشغول|متفرغ|جدول|مناسب"
    ),
    SAVE: re.compile(
        r"\b(?:sav(?:e|ed|ing)|files?|export\w*|download\w*|(?:as|in|into|to) (?:a |an )?(?:\w+ )?(?:txt|md|markdown|"
        r"csv|"
        r"json|html|document|spreadsheet|disk)|store|speicher\w*|datei\w*|exportier\w*|ablegen)\b|"
        r"احفظ|حفظ|ملف|خزن|صدر|تصدير"
    ),
    SCREEN: re.compile(
        r"\b(?:screens?|screenshots?|monitor|display|(?:see|look at|read|explain|translate|check) (?:this|that|what i)|"
        r"what (?:i m|am i|i am|do i) (?:looking|see\w*)|(?:this|that|the) (?:window|error|message|dialog|button|"
        r"page|popup|"
        r"pop up)|do you see|can you see|bildschirm\w*|bildschirmfoto|siehst du|(?:diese\w*|das) (?:fenster|fehler\w*|"
        r"meldung))\b|شاشه|شاشتي|هل تري|ماذا تري|انظر|هذه (?:النافذه|الرساله)|هذا الخطا"
    ),
    APPS: re.compile(
        r"\b(?:open|launch|start|run|play\w*|paus\w*|resume|stop|skip|next|previous|music|songs?|tracks?|video|sound|"
        r"volume|loud\w*|quiet\w*|(?:un)?mute|turn (?:it |the \w+ )?(?:up|down)|offne|offnen|starte?n?|spiel\w*|"
        r"musik|lied\w*|lauter|leiser|stumm|nachste\w*|lautstarke)\b|"
        r"افتح|شغل|تشغيل|اوقف|ايقاف|وقف|اغني|موسيق|الصوت|صوت|كتم|اكتم|التالي|السابق|برنامج"
    ),
    PROGRAMS: re.compile(
        r"\b(?:program\w*|script\w*|code|python|algorithm\w*|simulat\w*|comput\w*|calculat\w*|sort\w*|count\w*|"
        r"average|median|statistic\w*|table|csv|data|list|random\w*|primes?|regex|parse|convert|"
        r"programm\w*|skript\w*|berechn\w*|zahl\w*|sortier\w*|tabelle\w*|daten|liste)\b|"
        r"برنامج|كود|بايثون|احسب|حساب|عد |رتب|جدول|بيانات|قايمه|احصا"
    ),
}  # fmt: skip
MODELS = re.compile(r"\b(?:llms?|(?:sprach)?modell?\w*|(?:an?|which|what) ais?)\b|نموذج|نماذج")
A_SUM = re.compile(
    r"\d\s*(?:[-+*/×÷^%·:]|x|plus|minus|times|mal|durch|geteilt|في|زائد|ناقص|على)\s*[\d(√-]|"
    r"\d[\d.,]*\s*(?:%|percent|prozent|بالمئة|بالمائة|في المئة)|[$€£¥]\s?\d.*\d",
    re.I,
)
SUM_WORDS = re.compile(
    r"\b(?:calculat\w*|comput\w*|work out|sum of|add up|total\w*|average|mean of|median|square root|root of|squared|"
    r"cubed|"
    r"divid\w*|multipl\w*|percent\w*|interest|tip|discount|vat|tax|split|per (?:person|month|week|day|year|hour)|"
    r"how (?:much is|many days|many weeks|long until|long ago|long is it|old)|days? (?:until|till|between|since|from|"
    r"left "
    r"until)|weeks? (?:until|till|between|since|from now)|what day (?:is|was|will)|which day|which weekday|"
    r"berechn\w*|ausrechn\w*|rechne|summe|durchschnitt|wurzel|prozent|zinsen|rabatt|steuer|wie viele tage|"
    r"wie lange (?:bis|ist es)|welcher (?:tag|wochentag)|tage (?:bis|zwischen|seit))\b|"
    r"احسب|حساب|مجموع|متوسط|جذر|مقسوم|ضرب|نسبه|بالميه|فايده|خصم|ضريبه|كم يوم|كم اسبوع|كم بقي|اي يوم|كم عمر"
)
TWO_NUMBERS = re.compile(r"\d[\d.,]*\D+\d")
WHAT_IT_CAN = re.compile(
    r"\b(?:access|tools?|abilit\w*|capab\w*|what (?:\w+ )?can you|what (?:are|else) you able|zugriff|werkzeuge?|"
    r"was kannst du)\b|ادوات|صلاحي|ماذا (?:يمكنك|تستطيع)|تصل الي"
)
# An order that needs no second click: what happens is exactly what the person just said.
WANTS_A_REMINDER = ABOUT[REMINDERS]
WANTS_MEDIA = re.compile(
    r"\b(?:play|pause|resume|stop|skip|next|previous|back|louder|quieter|softer|(?:un)?mute|volume|sound|"
    r"turn (?:it |the \w+ )?(?:up|down)|spiel\w*|weiter|lauter|leiser|stumm|nachste\w*|vorige\w*|pausier\w*|"
    r"lautstarke)\b|"
    r"شغل|اوقف|وقف|كمل|التالي|السابق|ارفع|اخفض|وطي|علي الصوت|اكتم|كتم|الصوت"
)
WANTS_IT = {"set_reminder": WANTS_A_REMINDER, "control_media": WANTS_MEDIA}


def about(id: str, said: list[str]) -> bool:
    """Whether the newest things that the person [said] have to do with one of L-Ai's own tools."""
    if id == SUMS:
        return any(
            A_SUM.search(one) or SUM_WORDS.search(plain(one))
            or (len(one) < 400 and TWO_NUMBERS.search(re.sub(r"\d+[:/.-]\d+(?:[/.-]\d+)?", " ", one)) is not None)
            for one in said[-2:]
        )  # fmt: skip
    pattern = ABOUT.get(id)
    return pattern is None or any(pattern.search(plain(one)) for one in said[-3:])


def about_models(said: list[str]) -> bool:
    return any(MODELS.search(plain(one)) for one in said[-3:])


def asks_what_it_can(text: str) -> bool:
    return WHAT_IT_CAN.search(plain(text)) is not None


def orders(tool: str, said: list[str]) -> bool:
    """Whether the person just asked for this themselves, now or in the message before, as in "Remind me to call Kim."
    "When?" "At five"."""
    pattern = WANTS_IT.get(tool)
    return pattern is not None and any(pattern.search(plain(one)) for one in said[-2:])
