"""The texts that the engine itself shows to a person, in each language. Those of the page are in web/src/words."""

import locale
import os
import sys

LANGUAGES = ("en", "ar", "de")
WINDOWS = {0x01: "ar", 0x07: "de"}  # as it counts languages

TEXTS: dict[str, tuple[str, str, str]] = {
    # The icon beside the clock, and what is said on the desktop.
    "tray.open": ("Open L-Ai", "فتح L-Ai", "L-Ai öffnen"),
    "tray.new": ("New chat", "محادثة جديدة", "Neuer Chat"),
    "tray.pause": ("Pause AI", "إيقاف الذكاء الاصطناعي مؤقتًا", "KI pausieren"),
    "tray.quit": ("Quit L-Ai", "إنهاء L-Ai", "L-Ai beenden"),
    "tray.stays_title": ("L-Ai keeps running", "L-Ai مستمر في العمل", "L-Ai läuft weiter"),
    "tray.stays_tray": (
        "You find it beside the clock. To end it, choose Quit there. Settings can change this.",
        "تجده بجانب الساعة. لإنهائه اختر «إنهاء» هناك. يمكن تغيير هذا في الإعدادات.",
        "Du findest es neben der Uhr. Dort kannst du es auch beenden. In den Einstellungen lässt sich das ändern.",
    ),
    "tray.stays": (
        "Open L-Ai again to see its window. To end it, choose Quit in Settings. You can change this there.",
        "افتح L-Ai من جديد لترى نافذته. لإنهائه اختر «إنهاء» في الإعدادات. ويمكنك تغيير هذا هناك.",
        "Öffne L-Ai noch einmal, um das Fenster zu sehen. Beenden und ändern kannst du das in den Einstellungen.",
    ),
    # On the desktop, when a scheduled message has no words.
    "today.trouble": (
        "{names} couldn't be looked up.",
        "تعذّر البحث في {names}.",
        "In {names} ließ sich nicht nachsehen.",
    ),
    "today.nothing": ("Nothing is due.", "لا شيء مطلوب.", "Es steht nichts an."),
    # The page in the browser after signing in to a connector.
    "callback.failed": ("The sign-in didn't work", "لم ينجح تسجيل الدخول", "Die Anmeldung hat nicht geklappt"),
    "callback.why": (
        "Nothing was connected. You can try again in L-Ai.",
        "لم يُربط شيء. يمكنك المحاولة من جديد في L-Ai.",
        "Es wurde nichts verbunden. Du kannst es in L-Ai noch einmal versuchen.",
    ),
    "callback.declined": (
        "You didn't allow it, or the site stopped the sign-in. You can try again in L-Ai.",
        "لم تسمح به، أو أوقف الموقع تسجيل الدخول. يمكنك المحاولة من جديد في L-Ai.",
        "Du hast es nicht erlaubt, oder die Seite hat abgebrochen. Du kannst es in L-Ai noch einmal versuchen.",
    ),
    "callback.sign_in_away": (
        "The site where you signed in didn't answer. Start the sign-in again in L-Ai.",
        "لم يجب الموقع الذي سجّلت فيه الدخول. ابدأ تسجيل الدخول من جديد في L-Ai.",
        "Die Seite, auf der du dich angemeldet hast, hat nicht geantwortet. Beginne die Anmeldung in L-Ai neu.",
    ),
    "callback.sign_in_inside": (
        "The site led to a device in your own network, so L-Ai stopped the sign-in.",
        "قاد الموقع إلى جهاز داخل شبكتك، فأوقف L-Ai تسجيل الدخول.",
        "Die Seite führte zu einem Gerät in deinem eigenen Netzwerk, deshalb hat L-Ai die Anmeldung gestoppt.",
    ),
    "callback.too_late": (
        "This sign-in is no longer open. Start it again in L-Ai.",
        "لم يعد تسجيل الدخول هذا مفتوحًا. ابدأه من جديد في L-Ai.",
        "Diese Anmeldung ist nicht mehr offen. Beginne sie in L-Ai neu.",
    ),
    "callback.done": ("{name} is connected", "تم ربط {name}", "{name} ist verbunden"),
    "callback.close": (
        "You can close this tab and go back to L-Ai.",
        "يمكنك إغلاق هذه الصفحة والعودة إلى L-Ai.",
        "Du kannst diesen Tab schließen und zu L-Ai zurückkehren.",
    ),
    # The tools that L-Ai brings along, among the connectors.
    "l-ai-web": ("Web", "الويب", "Web"),
    "l-ai-files": ("Files", "الملفات", "Dateien"),
    "l-ai-computer": ("Computer specs", "مواصفات الحاسوب", "Computerdaten"),
    "l-ai-sums": ("Calculator", "الحاسبة", "Rechner"),
    "l-ai-reminders": ("Reminders", "التذكيرات", "Erinnerungen"),
    "l-ai-chats": ("Earlier chats", "المحادثات السابقة", "Frühere Chats"),
    "l-ai-weather": ("Weather", "الطقس", "Wetter"),
    "l-ai-calendar": ("Calendar", "التقويم", "Kalender"),
    "l-ai-save": ("Save files", "حفظ الملفات", "Dateien speichern"),
    "l-ai-screen": ("Screen", "الشاشة", "Bildschirm"),
    "l-ai-apps": ("Apps and media", "البرامج والوسائط", "Programme und Medien"),
    "l-ai-programs": ("Small programs", "برامج صغيرة", "Kleine Programme"),
    # On the desktop, when the time of a reminder has come.
    "reminder.now": ("Reminder", "تذكير", "Erinnerung"),
    "reminder.late": ("Reminder from {when}", "تذكير من الساعة {when}", "Erinnerung von {when} Uhr"),
    # What a browser shows instead of the page.
    "door.used": (
        "This link was already used. Open L-Ai from its window or its tray icon.",
        "استُخدم هذا الرابط من قبل. افتح L-Ai من نافذته أو من أيقونته بجانب الساعة.",
        "Dieser Link wurde schon benutzt. Öffne L-Ai über sein Fenster oder das Symbol neben der Uhr.",
    ),
    "door.closed": (
        "Open L-Ai from its window or its tray icon.",
        "افتح L-Ai من نافذته أو من أيقونته بجانب الساعة.",
        "Öffne L-Ai über sein Fenster oder das Symbol neben der Uhr.",
    ),
    "door.address": (
        "This address doesn't belong to L-Ai.",
        "هذا العنوان لا يتبع L-Ai.",
        "Diese Adresse gehört nicht zu L-Ai.",
    ),
    "door.other_page": (
        "Only L-Ai's own page can do this.",
        "لا يستطيع فعل هذا إلا صفحة L-Ai نفسها.",
        "Das kann nur die eigene Seite von L-Ai.",
    ),
    "door.no_place": ("There is no such place.", "لا يوجد مكان كهذا.", "Hier gibt es nichts."),
    "door.only_here": (
        "This works only on the computer itself.",
        "لا يعمل هذا إلا على الحاسوب نفسه.",
        "Das geht nur am Computer selbst.",
    ),
    # How a new main file begins.
    "main.title": ("About me", "عنّي", "Über mich"),
    "main.hint": (
        "Write anything here that every chat should know. Your own words are fine, and nothing has to be filled in.",
        "اكتب هنا أي شيء يجب أن تعرفه كل محادثة. كلماتك كما هي تكفي، ولا يلزم ملء أي شيء.",
        "Schreib hier hin, was jeder Chat wissen soll. Deine eigenen Worte reichen, und du musst nichts ausfüllen.",
    ),
    "main.who": ("Who I am", "من أنا", "Wer ich bin"),
    "main.like": ("What I like", "ما أحبه", "Was ich mag"),
    "main.doing": ("What I'm working on", "ما أعمل عليه", "Woran ich arbeite"),
    # A chat saved as a Markdown file.
    "export.you": ("You", "أنت", "Du"),
    "export.file": ("File: {name}", "ملف: {name}", "Datei: {name}"),
    # In place of a reply from another assistant that had no words.
    "import.not_shown": (
        "This reply only had something that L-Ai can't show, such as a search or a canvas.",
        "لم يكن في هذا الرد إلا ما لا يستطيع L-Ai عرضه، مثل بحث أو لوحة.",
        "In dieser Antwort stand nur etwas, das L-Ai nicht zeigen kann, zum Beispiel eine Suche oder ein Canvas.",
    ),
    "export.entry": ("Entry", "العنصر", "Eintrag"),
    "export.no": (
        "Not done, because you said no.",
        "لم يُنفَّذ، لأنك قلت لا.",
        "Nicht ausgeführt, weil du Nein gesagt hast.",
    ),
    "export.done": ("Done.", "تم.", "Ausgeführt."),
    "export.unsure": (
        "Nobody can tell whether this went through.",
        "لا يُعرف إن كان هذا قد تم.",
        "Ob das geklappt hat, lässt sich nicht sagen.",
    ),
    "export.not_done": ("Not done.", "لم يُنفَّذ.", "Nicht ausgeführt."),
    "export.asking": ("Not decided yet.", "لم يُقرَّر بعد.", "Noch nicht entschieden."),
    "export.untitled": ("Chat", "محادثة", "Chat"),
    "export.project": ("Project", "مشروع", "Projekt"),
    "export.all": ("L-Ai chats {day}", "محادثات L-Ai {day}", "L-Ai-Chats {day}"),
    "export.made": ("Saved from L-Ai on {when}.", "حُفظت من L-Ai في {when}.", "Aus L-Ai gespeichert am {when}."),
    "export.versions": (
        "Only the versions that were shown are in here.",
        "هنا النسخ المعروضة فقط.",
        "Hier stehen nur die Fassungen, die angezeigt wurden.",
    ),
}


def of_the_system() -> str:
    """The first language of this computer's user that L-Ai speaks."""
    if sys.platform == "win32":
        import ctypes

        return WINDOWS.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")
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
