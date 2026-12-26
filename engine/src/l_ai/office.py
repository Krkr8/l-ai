"""Reads documents, tables and slides of Office programs, and e-books. Runs as a program of its own, so that a broken or
hostile file can't harm the engine.

`python -m l_ai.office file` writes one line of JSON: the type and the text, or what the problem is.

All of them are ZIP files with XML inside. Only what a person sees in the file is read: no deleted words, no remarks, no
hidden sheets and slides, and no words that are marked as hidden. A model would take them as seriously as the rest, and
nobody would know why it says strange things.
"""

import json
import posixpath
import re
import sys
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote
from xml.etree.ElementTree import Element, TreeBuilder
from xml.parsers import expat

from .children import limit_memory

MOST_READ = 400_000_000  # bytes of XML, unpacked
MOST_SAID = 20_000_000  # letters
MOST_COLUMNS = 16_384
OOXML = "application/vnd.openxmlformats-officedocument."
OPEN = "application/vnd.oasis.opendocument."
BOOK = "application/epub+zip"
TYPES = (
    *(f"{OOXML}{kind}" for kind in ("wordprocessingml.document", "spreadsheetml.sheet", "presentationml.presentation")),
    *(f"{OPEN}{kind}" for kind in ("text", "spreadsheet", "presentation")),
    BOOK,
)
OLD = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # of files from before 2007, and of those with a password
TWICE = "Fallback"  # the same once more, for old programs


class Problem(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Box:
    """The ZIP file. It counts what is unpacked, whatever the file says about its own size."""

    def __init__(self, path: Path) -> None:
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())
        self.left = MOST_READ

    def parts(self, name: str) -> Iterator[bytes]:
        with self.zip.open(name) as file:
            while part := file.read(1 << 18):
                self.left -= len(part)
                if self.left < 0:
                    raise Problem("too_big")
                yield part

    def each(self, name: str, *wanted: str) -> Iterator[Element]:
        """Every element with such a name, one after the other, so that a long table never is in the memory as a whole.
        The names come without the spaces they belong to: those differ between versions of the same format."""
        if name not in self.names:
            return
        parser = expat.ParserCreate(namespace_separator=" ")
        parser.buffer_text = True
        found: list[Element] = []
        builder: TreeBuilder | None = None
        depth = 0

        def begin(tag: str, about: dict[str, str]) -> None:
            nonlocal builder, depth
            tag = tag.rpartition(" ")[2]
            if builder is None and tag in wanted:
                builder = TreeBuilder()
            if builder:
                depth += 1
                builder.start(sys.intern(tag), {_short(one): value for one, value in about.items()})

        def end(tag: str) -> None:
            nonlocal builder, depth
            if builder:
                depth -= 1
                builder.end(tag.rpartition(" ")[2])
                if not depth:
                    found.append(builder.close())
                    builder = None

        def refuse(*_: Any) -> None:
            raise Problem("broken")  # none of these formats has one, and it can make a few letters into gigabytes

        parser.StartElementHandler = begin
        parser.EndElementHandler = end
        parser.CharacterDataHandler = lambda text: builder.data(text) if builder else None
        parser.StartDoctypeDeclHandler = refuse
        for part in self.parts(name):
            parser.Parse(part, False)
            yield from found
            found.clear()
        parser.Parse(b"", True)
        yield from found

    def root(self, name: str) -> str:
        """The first word of a part says what it is."""
        tag = ""

        def begin(name: str, _: dict[str, str]) -> None:
            nonlocal tag
            tag = tag or name.rpartition(" ")[2]

        parser = expat.ParserCreate(namespace_separator=" ")
        parser.StartElementHandler = begin
        for part in self.parts(name):
            parser.Parse(part, False)
            if tag:
                break
        return tag

    def links(self, name: str) -> dict[str, tuple[str, str]]:
        """{id: (kind, part)}: what a part of the file belongs together with."""
        folder, file = posixpath.split(name)
        found = {}
        for one in self.each(posixpath.join(folder, "_rels", f"{file}.rels"), "Relationship"):
            if one.get("TargetMode") != "External":
                kind = one.get("Type", "").rpartition("/")[2]
                found[one.get("Id", "")] = (kind, _joined(folder, one.get("Target", "")))
        return found

    def linked(self, name: str, wanted: str) -> str:
        return next((part for kind, part in self.links(name).values() if kind == wanted), "")


def _short(name: str) -> str:
    space, _, word = name.rpartition(" ")
    return sys.intern(f"r:{word}" if space.endswith("/relationships") else word)  # `id` and `r:id` stand side by side


def _joined(folder: str, target: str) -> str:
    return target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))


class Said:
    """What was read so far."""

    def __init__(self) -> None:
        self.blocks: list[str] = []
        self.left = MOST_SAID

    def need(self, letters: int) -> None:
        self.left -= letters
        if self.left < 0:
            raise Problem("too_big")

    def add(self, text: str) -> None:
        if text:
            self.need(len(text))
            self.blocks.append(text)

    def rows(self, rows: Iterable[tuple[list[str], int]], before: str = "") -> None:
        """A table: its rows, and how often each of them comes."""
        lines = []
        for cells, times in rows:
            last = max((place for place, one in enumerate(cells) if one.strip()), default=-1)
            if last >= 0:
                line = f"| {' | '.join(' '.join(one.split()) for one in cells[: last + 1])} |"
                self.need(len(line) * times)
                lines += [line] * times
        if lines:
            self.blocks.append(before + "\n".join(lines))

    def text(self) -> str:
        found = ""
        for before, one in zip(["", *self.blocks], self.blocks, strict=False):
            near = before.startswith("- ") and one.startswith("- ")  # the entries of a list
            found += (("\n" if near else "\n\n") if before else "") + one
        return found

    def notes(self, notes: list[tuple[str, str]]) -> None:
        self.add("\n".join(f"[^{name}]: {text}" for name, text in notes))


def _left_out(what: str) -> str:
    return f"[{what} is hidden, so it was left out.]"


# --- Word

# What is no longer, or not yet, in the text, and what only says how it looks
NOT_IN_WORD = frozenset([TWICE, "del", "moveFrom", "pPr", "rPr", "sectPr", "tblPr", "trPr", "tcPr"])
SIGNS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}
HEADINGS = {"title": "# ", **{f"heading {level}": "#" * level + " " for level in range(1, 7)}}
OFF = ("0", "false", "off")


class Written:
    def __init__(self, box: Box, main: str, said: Said) -> None:
        self.headings: dict[str, str] = {}
        self.numbers: dict[tuple[str, str], str] = {}  # of the notes. Inside, they are counted in some other way
        for style in box.each(box.linked(main, "styles"), "style"):  # their own names are translated
            name = next((one.get("val", "").lower() for one in style.iterfind("name")), "")
            self.headings[style.get("styleId", "")] = HEADINGS.get(name, "")
        for body in box.each(main, "body"):
            self.blocks(body, said)
        notes = {}
        for kind in ("footnote", "endnote"):
            for one in box.each(box.linked(main, f"{kind}s"), kind):
                if number := self.numbers.get((kind, one.get("id", ""))):
                    notes[number] = self.inside(one)
        said.notes([(number, notes[number]) for number in self.numbers.values() if number in notes])

    def blocks(self, around: Element, said: Said) -> None:
        for one in around:
            if one.tag == "p":
                before = ""
                for about in one.iterfind("pPr/*"):
                    if about.tag == "numPr":
                        before = before or "- "
                    elif about.tag == "pStyle":
                        before = self.headings.get(about.get("val", "")) or before
                text = self.line(one, said).strip()
                said.add(text and before + text)
            elif one.tag == "tbl":
                said.rows(([self.inside(cell) for cell in row.iter("tc")], 1) for row in one.iter("tr"))
            elif one.tag not in NOT_IN_WORD:
                self.blocks(one, said)

    def inside(self, around: Element) -> str:
        said = Said()
        self.blocks(around, said)
        return " ".join(said.blocks)

    def line(self, around: Element, said: Said) -> str:
        found = []
        for one in around:
            if one.tag == "t":
                found.append(one.text or "")
            elif one.tag in SIGNS and around.tag == "r":
                found.append(SIGNS[one.tag])
            elif one.tag in ("footnoteReference", "endnoteReference"):
                note = (one.tag.removesuffix("Reference"), one.get("id", ""))
                found.append(f"[^{self.numbers.setdefault(note, str(len(self.numbers) + 1))}]")
            elif one.tag == "txbxContent":  # a box with paragraphs of its own
                self.blocks(one, said)
            elif one.tag not in NOT_IN_WORD and not (
                one.tag == "r" and any(about.get("val", "") not in OFF for about in one.iterfind("rPr/vanish"))
            ):
                found.append(self.line(one, said))
        return "".join(found)


# --- Excel

# What a number means, for the looks that a program has without writing them down: a day (d), a time (h), hours that
# go on after 24 (+) or a share (%)
LOOKS = {
    **dict.fromkeys((9, 10), "%"),
    **dict.fromkeys((14, 15, 16, 17, *range(27, 32), 36, *range(50, 59)), "d"),
    **dict.fromkeys((18, 19, 20, 21, 32, 33, 34, 35, 45, 47), "h"),
    22: "dh",
    46: "+",
}


def table(box: Box, main: str, said: Said) -> None:
    links = box.links(main)
    texts = ["".join(_spoken_aside(one)) for one in box.each(box.linked(main, "sharedStrings"), "si")]
    looks: list[str] = []
    for styles in box.each(box.linked(main, "styles"), "styleSheet"):
        known = LOOKS | {
            int(one.get("numFmtId", 0)): _look(one.get("formatCode", "")) for one in styles.iterfind("numFmts/numFmt")
        }
        looks = [known.get(int(one.get("numFmtId", 0)), "") for one in styles.iterfind("cellXfs/xf")]
    (about,) = [*box.each(main, "workbook")] or [Element("workbook")]
    old_mac = any(one.get("date1904", "0") not in OFF for one in about.iterfind("workbookPr"))
    for sheet in about.iterfind("sheets/sheet"):
        name, part = sheet.get("name", ""), links.get(sheet.get("r:id", ""), ("", ""))[1]
        if sheet.get("state", "visible") != "visible":
            said.add(_left_out(f'The sheet "{name}"'))
        elif part not in box.names:
            raise Problem("broken")
        else:
            rows = ((_cells(row, texts, looks, old_mac), 1) for row in box.each(part, "row"))
            said.rows(rows, f"## {name}\n\n")


def _spoken_aside(around: Element) -> Iterator[str]:
    """The words, without how they are spoken, which Japanese files say too."""
    for one in around:
        if one.tag == "t":
            yield one.text or ""
        elif one.tag != "rPh":
            yield from _spoken_aside(one)


def _look(code: str) -> str:
    code = re.sub(r'"[^"]*"|\\.|_.|\*.', "", code.partition(";")[0]).lower()
    if re.search(r"\[[hms]+\]", code):
        return "+"
    code = re.sub(r"\[[^\]]*\]|general", "", code)
    if "%" in code:
        return "%"
    clock = "h" if re.search("[hs]", code) else ""
    return ("d" if re.search("[dy]" if clock else "[dmy]", code) else "") + clock


def _cells(row: Element, texts: list[str], looks: list[str], old_mac: bool) -> list[str]:
    cells: list[str] = []
    for cell in row:
        if cell.tag != "c":
            continue
        cells += [""] * (min(_column(cell.get("r", "")), MOST_COLUMNS) - len(cells))
        said = {one.tag: "".join(_spoken_aside(one)) if one.tag == "is" else one.text or "" for one in cell}
        kind, value, style = cell.get("t", "n"), said.get("v", ""), int(cell.get("s", 0))
        if kind == "inlineStr":
            value = said.get("is", "")
        elif kind == "s":
            value = texts[int(value)] if value.isdigit() and int(value) < len(texts) else ""
        elif kind == "b":
            value = "TRUE" if value == "1" else "FALSE"
        elif value and kind == "n":
            value = _number(value, looks[style] if style < len(looks) else "", old_mac)
        elif not value and said.get("f"):  # nobody has worked it out yet
            value = f"={said['f']}"
        cells.append(value)
    return cells


def _column(place: str) -> int:
    """C5 is in column 2."""
    number = 0
    for letter in re.match("[A-Z]*", place)[0]:  # type: ignore[index]  # it always matches
        number = number * 26 + ord(letter) - 64
    return number - 1


def _number(value: str, look: str, old_mac: bool) -> str:
    try:
        number = float(value)
        if look == "%":
            return f"{number * 100:.10g}%"
        seconds = round(number * 86400)
        if look == "+":
            return f"{seconds // 3600}:{seconds % 3600 // 60:02}"
        if look and number >= 0:
            # The calendar of Excel has a 29th of February 1900, so the first days are off by one
            start = datetime(1904, 1, 1) if old_mac else datetime(1899, 12, 30 if number >= 60 else 31)
            when = start + timedelta(seconds=seconds)
            clock = when.strftime("%H:%M:%S" if seconds % 60 else "%H:%M")
            return {"d": when.date().isoformat(), "h": clock}.get(look, f"{when.date().isoformat()} {clock}")
        return value if re.fullmatch(r"-?\d+", value) else f"{number:.15g}"
    except (ValueError, OverflowError):
        return value


# --- PowerPoint


def slides(box: Box, main: str, said: Said) -> None:
    links = box.links(main)
    for number, one in enumerate(box.each(main, "sldId"), 1):
        name = links.get(one.get("r:id", ""), ("", ""))[1]
        if name not in box.names:
            raise Problem("broken")
        (slide,) = box.each(name, "sld")
        if slide.get("show", "1") in OFF:
            said.add(_left_out(f"Slide {number}"))
            continue
        lines, notes = [*_drawn(slide)], list[str]()
        for kind, part in box.links(name).values():
            for more in box.each(part, "dataModel") if kind == "diagramData" else ():
                lines += _drawn(more)
            for more in box.each(part, "notes") if kind == "notesSlide" else ():
                notes += _drawn(more)
        said.add("\n".join([f"[Slide {number}]", *lines]) if lines else "")
        said.add("\n".join(notes) and "Notes: " + "\n".join(notes))


def _drawn(around: Element) -> Iterator[str]:
    """The lines on a slide."""
    for one in around:
        if one.tag == "p":
            text = "".join(
                "\n" if part.tag == "br" else "".join(word.text or "" for word in part.iter("t"))
                for part in one
                if part.get("type") != "slidenum"
            )
            if text.strip():
                yield text.strip()
        elif one.tag == "tbl":
            rows = Said()
            rows.rows(([" ".join(_drawn(cell)) for cell in row.iter("tc")], 1) for row in one.iter("tr"))
            yield from rows.blocks
        elif one.tag != TWICE:
            yield from _drawn(one)


# --- LibreOffice

NOT_IN_OPEN = frozenset(["tracked-changes", "annotation", "sequence-decls", "forms", "shapes", "notes"])


class Opened:
    def __init__(self, box: Box, said: Said) -> None:
        self.said = said
        self.notes: list[tuple[str, str]] = []
        self.hidden: set[str] = set()  # the styles that make a sheet or a slide disappear
        for _ in box.each("META-INF/manifest.xml", "encryption-data"):
            raise Problem("locked")
        for one in box.each("content.xml", "style", "text", "spreadsheet", "presentation"):
            if one.tag == "style":
                if any(
                    ("display", "false") in about.items() or ("visibility", "hidden") in about.items() for about in one
                ):
                    self.hidden.add(one.get("name", ""))
            elif one.tag == "text":
                self.blocks(one, said)
            elif one.tag == "spreadsheet":
                self.table(one)
            else:
                self.slides(one)
        said.notes(self.notes)

    def table(self, body: Element) -> None:
        for sheet in body.iterfind("table"):
            name = sheet.get("name", "")
            if sheet.get("style-name") in self.hidden:
                self.said.add(_left_out(f'The sheet "{name}"'))
            else:
                self.said.rows(self.rows(sheet, True), f"## {name}\n\n")

    def slides(self, body: Element) -> None:
        for number, page in enumerate(body.iterfind("page"), 1):
            if page.get("style-name") in self.hidden:
                self.said.add(_left_out(f"Slide {number}"))
                continue
            for before, part in ((f"[Slide {number}]\n", page), ("Notes: ", page.find("notes"))):
                inside = Said()
                if part is not None:
                    self.blocks(part, inside)
                self.said.add("\n".join(inside.blocks) and before + "\n".join(inside.blocks))

    def blocks(self, around: Element, said: Said, before: str = "") -> None:
        for one in around:
            if one.tag in ("p", "h"):
                text = self.line(one, said).strip()
                level = min(int(one.get("outline-level", 1)), 6) if one.tag == "h" else 0
                said.add(text and ("#" * level + " " if level else before) + text)
            elif one.tag == "table":
                said.rows(self.rows(one))
            elif one.tag not in NOT_IN_OPEN:
                self.blocks(one, said, "- " if one.tag == "list-item" else before)

    def line(self, around: Element, said: Said) -> str:
        found = [re.sub(r"\s+", " ", around.text or "")]
        for one in around:
            if one.tag == "s":
                found.append(" " * min(int(one.get("c", 1)), 1000))
            elif one.tag in ("tab", "line-break"):
                found.append("\t" if one.tag == "tab" else "\n")
            elif one.tag == "note":
                inside, name = Said(), "".join("".join(part.itertext()) for part in one.iterfind("note-citation"))
                self.blocks(one, inside)
                self.notes.append((name, " ".join(inside.blocks)))
                found.append(f"[^{name}]")
            elif one.tag in ("frame", "custom-shape", "text-box"):  # with paragraphs of its own
                self.blocks(one, said)
            elif one.tag not in NOT_IN_OPEN:
                found.append(self.line(one, said))
            found.append(re.sub(r"\s+", " ", one.tail or ""))
        return "".join(found)

    def rows(self, table: Element, sheet: bool = False) -> Iterator[tuple[list[str], int]]:
        for one in table:
            if one.tag in ("table-header-rows", "table-rows", "table-row-group"):
                yield from self.rows(one, sheet)
            if one.tag != "table-row":
                continue
            cells: list[str] = []
            for cell in one:
                if cell.tag not in ("table-cell", "covered-table-cell"):
                    continue
                inside = Said()
                self.blocks(cell, inside)
                text = _open_value(cell, " ".join(inside.blocks)) if sheet else " ".join(inside.blocks)
                times = min(int(cell.get("number-columns-repeated", 1)), MOST_COLUMNS)
                self.said.need(len(text) * (times - 1))
                cells += [text] * times
            yield cells, int(one.get("number-rows-repeated", 1))


def _open_value(cell: Element, shown: str) -> str:
    """The value itself: `05.03.26` could be a day in March or in May."""
    kind, value = cell.get("value-type", ""), cell.get("value", "")
    if kind == "date":
        return cell.get("date-value", shown).removesuffix("T00:00:00").replace("T", " ")
    if kind == "percentage" and value:
        return _number(value, "%", False)
    if kind in ("float", "currency") and value:
        return f"{_number(value, '', False)} {cell.get('currency', '')}".strip()
    return shown


# --- e-books


def book(box: Box, said: Said) -> None:
    about = next((one.get("full-path", "") for one in box.each("META-INF/container.xml", "rootfile")), "")
    folder = posixpath.dirname(about)
    (package,) = box.each(about, "package")
    head = [" ".join("".join(one.itertext()).split()) for one in package.iterfind("metadata/*")
            if one.tag in ("title", "creator")]  # fmt: skip
    said.add(", ".join(head))
    parts = {
        one.get("id", ""): _joined(folder, unquote(one.get("href", ""))) for one in package.iterfind("manifest/item")
    }
    chapters = [parts.get(one.get("idref", ""), "") for one in package.iterfind("spine/itemref")]
    # Many books only hide their fonts, which is of no interest here
    locked = {unquote(one.get("URI", "")) for one in box.each("META-INF/encryption.xml", "CipherReference")}
    if locked & {*chapters}:
        raise Problem("locked")
    words = False
    for name in chapters:
        if name not in box.names:
            continue
        page = Page()
        page.feed(b"".join(box.parts(name)).decode("utf-8-sig", "replace"))
        page.close()
        text = page.text()
        words = words or bool(text)
        said.add(text)
    if not words:
        raise Problem("empty")


class Page(HTMLParser):
    """A chapter. It should be tidy XML, but not every one is."""

    SILENT = ("head", "script", "style", "svg")
    BLOCKS = ("p", "div", "section", "blockquote", "ul", "ol", "dl", "dt", "dd", "table", "figure", "hr", "pre")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.quiet = 0

    def handle_starttag(self, tag: str, given: list[tuple[str, str | None]]) -> None:
        if tag in self.SILENT:
            self.quiet += 1
        elif re.fullmatch("h[1-6]", tag):
            self.out.append(f"\n\n{'#' * int(tag[1])} ")
        elif tag in self.BLOCKS:
            self.out.append("\n\n")
        else:
            self.out.append({"br": "\n", "li": "\n- ", "tr": "\n", "td": " | ", "th": " | "}.get(tag, ""))

    def handle_startendtag(self, tag: str, given: list[tuple[str, str | None]]) -> None:
        if tag not in self.SILENT:
            self.handle_starttag(tag, given)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SILENT:
            self.quiet = max(0, self.quiet - 1)
        elif tag in self.BLOCKS or re.fullmatch("h[1-6]", tag):
            self.out.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self.quiet:
            self.out.append(re.sub(r"\s+", " ", data))

    def text(self) -> str:
        text = re.sub(r"[ \t]+", " ", "".join(self.out))
        text = re.sub(r" ?\n ?", "\n", text)
        text = re.sub(r"\n-\s*\n+", "\n- ", text)  # the words of an entry stand in a block of their own
        return re.sub(r"\n{3,}", "\n\n", text).strip()


# --- what it is

KINDS = {
    "document": ("wordprocessingml.document", Written),
    "workbook": ("spreadsheetml.sheet", table),
    "presentation": ("presentationml.presentation", slides),
}


def read(path: Path) -> tuple[str, str]:
    """(type, text)"""
    with path.open("rb") as file:
        if file.read(8) == OLD:
            # With a password, the file is one of the old kind with the new one in it
            raise Problem("locked" if _holds(file, "EncryptedPackage".encode("utf-16-le")) else "old")
    try:
        box = Box(path)
    except (zipfile.BadZipFile, OSError) as error:
        with path.open("rb") as file:
            start = file.read(1000)
        ours = b"[Content_Types].xml" in start or b"mimetypeapplication/" in start or b"_rels/.rels" in start
        raise Problem("broken" if ours else "unknown") from error
    try:
        type, said = _read(box)
    except (zipfile.BadZipFile, zlib.error, expat.ExpatError, EOFError, KeyError, ValueError, NotImplementedError,
            RecursionError) as error:  # fmt: skip
        raise Problem("broken") from error
    except RuntimeError as error:  # the ZIP file itself has a password
        raise Problem("locked") from error
    except MemoryError as error:
        raise Problem("too_big") from error
    text = said.text()
    if not text.strip():
        raise Problem("empty")
    return type, text


def _holds(file: Any, wanted: bytes) -> bool:
    before = b""
    while part := file.read(1 << 20):
        if wanted in before + part:
            return True
        before = part[-len(wanted) :]
    return False


def _read(box: Box) -> tuple[str, Said]:
    said = Said()
    if "mimetype" in box.names:
        type = b"".join(box.parts("mimetype")).decode("ascii", "replace").strip()
        if type == BOOK:
            book(box, said)
            return type, said
        for kind in ("text", "spreadsheet", "presentation"):
            if type in (OPEN + kind, f"{OPEN}{kind}-template"):
                Opened(box, said)
                return OPEN + kind, said
    for kind, main in box.links("").values():
        if kind != "officeDocument":
            continue
        if main not in box.names:
            raise Problem("broken")
        if main.endswith(".bin"):  # a kind of table that isn't written in words
            raise Problem("old")
        type, how = KINDS.get(box.root(main), ("", None))
        if how:
            how(box, main, said)
            return OOXML + type, said
    raise Problem("unknown")


if __name__ == "__main__":
    limit_memory()
    try:
        type, text = read(Path(sys.argv[1]))
        found = {"type": type, "text": text}
    except Problem as problem:
        found = {"problem": problem.code}
    sys.stdout.buffer.write(json.dumps(found).encode())
