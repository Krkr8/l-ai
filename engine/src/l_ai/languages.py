"""The texts that the engine itself shows to a person, in each language. Those of the page are in web/src/words."""

import locale
import os
import sys

LANGUAGES = ("en", "ar")
ARABIC = 0x01  # as Windows counts languages

TEXTS: dict[str, tuple[str, str]] = {
    # The icon beside the clock, and what is said on the desktop.
    "tray.open": ("Open L-Ai", "فتح L-Ai"),
    "tray.new": ("New chat", "محادثة جديدة"),
    "tray.pause": ("Pause AI", "إيقاف الذكاء الاصطناعي مؤقتًا"),
    "tray.quit": ("Quit L-Ai", "إنهاء L-Ai"),
    "tray.stays_title": ("L-Ai keeps running", "L-Ai مستمر في العمل"),
    "tray.stays_tray": (
        "You find it beside the clock. To end it, choose Quit there. Settings can change this.",
        "تجده بجانب الساعة. لإنهائه اختر «إنهاء» هناك. يمكن تغيير هذا في الإعدادات.",
    ),
    "tray.stays": (
        "Open L-Ai again to see its window. To end it, choose Quit in Settings. You can change this there.",
        "افتح L-Ai من جديد لترى نافذته. لإنهائه اختر «إنهاء» في الإعدادات. ويمكنك تغيير هذا هناك.",
    ),
    # On the desktop, when a scheduled message has no words.
    "today.trouble": ("{names} couldn't be looked up.", "تعذّر البحث في {names}."),
    "today.nothing": ("Nothing is due.", "لا شيء مطلوب."),
    # The page in the browser after signing in to a connector.
    "callback.failed": ("The sign-in didn't work", "لم ينجح تسجيل الدخول"),
    "callback.why": (
        "Nothing was connected. You can try again in L-Ai.",
        "لم يُربط شيء. يمكنك المحاولة من جديد في L-Ai.",
    ),
    "callback.declined": (
        "You didn't allow it, or the site stopped the sign-in. You can try again in L-Ai.",
        "لم تسمح به، أو أوقف الموقع تسجيل الدخول. يمكنك المحاولة من جديد في L-Ai.",
    ),
    "callback.sign_in_away": (
        "The site where you signed in didn't answer. Start the sign-in again in L-Ai.",
        "لم يجب الموقع الذي سجّلت فيه الدخول. ابدأ تسجيل الدخول من جديد في L-Ai.",
    ),
    "callback.sign_in_inside": (
        "The site led to a device in your own network, so L-Ai stopped the sign-in.",
        "قاد الموقع إلى جهاز داخل شبكتك، فأوقف L-Ai تسجيل الدخول.",
    ),
    "callback.too_late": (
        "This sign-in is no longer open. Start it again in L-Ai.",
        "لم يعد تسجيل الدخول هذا مفتوحًا. ابدأه من جديد في L-Ai.",
    ),
    "callback.done": ("{name} is connected", "تم ربط {name}"),
    "callback.close": (
        "You can close this tab and go back to L-Ai.",
        "يمكنك إغلاق هذه الصفحة والعودة إلى L-Ai.",
    ),
    # The tools that L-Ai brings along, among the connectors.
    "l-ai-web": ("Web", "الويب"),
    "l-ai-files": ("Files", "الملفات"),
    "l-ai-computer": ("Computer specs", "مواصفات الحاسوب"),
    "l-ai-sums": ("Calculator", "الحاسبة"),
    "l-ai-reminders": ("Reminders", "التذكيرات"),
    "l-ai-chats": ("Earlier chats", "المحادثات السابقة"),
    "l-ai-weather": ("Weather", "الطقس"),
    "l-ai-calendar": ("Calendar", "التقويم"),
    "l-ai-save": ("Save files", "حفظ الملفات"),
    "l-ai-screen": ("Screen", "الشاشة"),
    "l-ai-apps": ("Apps and media", "البرامج والوسائط"),
    "l-ai-programs": ("Small programs", "برامج صغيرة"),
    # On the desktop, when the time of a reminder has come.
    "reminder.now": ("Reminder", "تذكير"),
    "reminder.late": ("Reminder from {when}", "تذكير من الساعة {when}"),
    # What a browser shows instead of the page.
    "door.used": (
        "This link was already used. Open L-Ai from its window or its tray icon.",
        "استُخدم هذا الرابط من قبل. افتح L-Ai من نافذته أو من أيقونته بجانب الساعة.",
    ),
    "door.closed": (
        "Open L-Ai from its window or its tray icon.",
        "افتح L-Ai من نافذته أو من أيقونته بجانب الساعة.",
    ),
    "door.address": ("This address doesn't belong to L-Ai.", "هذا العنوان لا يتبع L-Ai."),
    "door.other_page": ("Only L-Ai's own page can do this.", "لا يستطيع فعل هذا إلا صفحة L-Ai نفسها."),
    "door.no_place": ("There is no such place.", "لا يوجد مكان كهذا."),
    "door.only_here": (
        "This works only on the computer itself.",
        "لا يعمل هذا إلا على الحاسوب نفسه.",
    ),
    # How a new main file begins.
    "main.title": ("About me", "عنّي"),
    "main.hint": (
        "Write anything here that every chat should know. Your own words are fine, and nothing has to be filled in.",
        "اكتب هنا أي شيء يجب أن تعرفه كل محادثة. كلماتك كما هي تكفي، ولا يلزم ملء أي شيء.",
    ),
    "main.who": ("Who I am", "من أنا"),
    "main.like": ("What I like", "ما أحبه"),
    "main.doing": ("What I'm working on", "ما أعمل عليه"),
    # A chat saved as a Markdown file.
    "export.you": ("You", "أنت"),
    "export.file": ("File: {name}", "ملف: {name}"),
    # In place of a reply from another assistant that had no words.
    "import.not_shown": (
        "This reply only had something that L-Ai can't show, such as a search or a canvas.",
        "لم يكن في هذا الرد إلا ما لا يستطيع L-Ai عرضه، مثل بحث أو لوحة.",
    ),
    "export.entry": ("Entry", "العنصر"),
    "export.no": ("Not done, because you said no.", "لم يُنفَّذ، لأنك قلت لا."),
    "export.done": ("Done.", "تم."),
    "export.unsure": ("Nobody can tell whether this went through.", "لا يُعرف إن كان هذا قد تم."),
    "export.not_done": ("Not done.", "لم يُنفَّذ."),
    "export.asking": ("Not decided yet.", "لم يُقرَّر بعد."),
    "export.untitled": ("Chat", "محادثة"),
    "export.project": ("Project", "مشروع"),
    "export.all": ("L-Ai chats {day}", "محادثات L-Ai {day}"),
    "export.made": ("Saved from L-Ai on {when}.", "حُفظت من L-Ai في {when}."),
    "export.versions": (
        "Only the versions that were shown are in here.",
        "هنا النسخ المعروضة فقط.",
    ),
}


def of_the_system() -> str:
    """The first language of this computer's user that L-Ai speaks."""
    if sys.platform == "win32":
        import ctypes

        return "ar" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == ARABIC else "en"
    chosen = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    first = [] if chosen in ("", "C", "POSIX") else os.environ.get("LANGUAGE", "").split(":")
    for name in (*first, chosen):
        code = (locale.normalize(name) if name else "")[:2].lower()
        if code in LANGUAGES:
            return code
    return "en"


def text(language: str, name: str, /, **values: str) -> str:
    """[name] as in the table, in [language], with {values} filled in."""
    found = TEXTS[name][LANGUAGES.index(language)]
    return found.format(**values) if values else found
