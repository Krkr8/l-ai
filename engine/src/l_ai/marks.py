"""Small models sometimes copy the marks around what they were given, such as <result>. Nobody should see those."""

import re

NAMES = ("result", "file", "main_file", "quote")
NOTES = ("[Worked out by the app", "[From the app")  # how remarks of the app to a model begin
MARK = re.compile(
    rf"</?(?:{'|'.join(NAMES)})(?:\s[^<>\n]{{0,300}})?/?>|"
    rf"(?:{'|'.join(map(re.escape, NOTES))})[,:][^\]\n]{{0,2000}}\]",
    re.I,
)
SIGN = re.compile(r"`+|<|\[|\n")
BEGUN = re.compile(r"</?([a-z_]*)(\s[^<>\n]{0,300})?", re.I)


class Marks:
    """Takes them out of a text that arrives in pieces. In code they stay: there somebody asked for them."""

    def __init__(self) -> None:
        self.held = ""  # may turn out to be a mark, or a longer row of backticks
        self.new_line = False  # whether the last letter so far began a new line
        self.code = ""  # the backticks that began the code we are in

    def without(self, piece: str) -> str:
        return self._go(self.held + piece, last=False)

    def end(self) -> str:
        return self._go(self.held, last=True)

    def _go(self, text: str, last: bool) -> str:
        self.held, out, at = "", [], 0
        while at < len(text):
            sign = SIGN.search(text, at)
            start = sign.start() if sign else len(text)
            if start > at:
                out.append(text[at:start])
                self.new_line = False
            if not sign:
                break
            at, end, found = start, sign.end(), sign[0]
            if found[0] == "`":
                if end == len(text) and not last:
                    self.held = found
                    break
                self._ticks(found)
            elif found == "\n":
                if self.new_line and len(self.code) < 3:
                    self.code = ""  # only a block of code goes on after an empty line
            elif not self.code:
                if mark := MARK.match(text, at):
                    at = mark.end()
                    continue
                if not last and _may_be_one(text[at:]):
                    self.held = text[at:]
                    break
            out.append(found)
            self.new_line = found == "\n"
            at = end
        return "".join(out)

    def _ticks(self, found: str) -> None:
        if not self.code:
            self.code = found
        elif found == self.code or len(found) > len(self.code) >= 3:
            self.code = ""


def _may_be_one(text: str) -> bool:
    if text.startswith("["):
        known = any(one.startswith(text) or text.startswith(one) for one in NOTES)
        return known and "\n" not in text and len(text) < 2050
    begun = BEGUN.fullmatch(text)
    if not begun:
        return False
    name = begun[1].lower()
    return name in NAMES if begun[2] else any(one.startswith(name) for one in NAMES)
