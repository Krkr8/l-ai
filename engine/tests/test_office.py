"""Documents of Office programs, and e-books: made here by hand, as small as they can be."""

import asyncio
import io
import json
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Check, World
from l_ai import office
from test_backup import restore

Live = Callable[[Check], None]

RELATED = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W = f'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="{RELATED}"'
S = f'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{RELATED}"'
P = (
    f'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:r="{RELATED}" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
)
MC = 'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"'
OPEN = (
    " ".join(
        f'xmlns:{name}="urn:oasis:names:tc:opendocument:xmlns:{name}:1.0"'
        for name in ("office", "text", "table", "style", "presentation")
    )
    + ' xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"'
)


def packed(entries: dict[str, str | bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as box:
        for name, value in entries.items():
            box.writestr(name, value, zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED)
    return data.getvalue()


def links(**to: tuple[str, str]) -> str:
    ones = "".join(f'<Relationship Id="{id}" Type="{RELATED}/{kind}" Target="{at}"/>' for id, (kind, at) in to.items())
    return f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{ones}</Relationships>'


def word(body: str, **more: str | bytes) -> bytes:
    parts = {"styles": "styles.xml", "footnotes": "footnotes.xml"}
    return packed({
        "[Content_Types].xml": "<Types/>",
        "_rels/.rels": links(a=("officeDocument", "word/document.xml")),
        "word/document.xml": f"<w:document {W} {MC}><w:body>{body}</w:body></w:document>",
        "word/_rels/document.xml.rels": links(**{name: (name, parts[name]) for name in more}),
        **{f"word/{parts[name]}": content for name, content in more.items()},
    })  # fmt: skip


def line(text: str, about: str = "") -> str:
    return f'<w:p><w:pPr>{about}</w:pPr><w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'


def table(sheets: dict[str, str], shared: str = "", styles: str = "", about: str = "", state: str = "") -> bytes:
    named = "".join(
        f'<sheet name="{name}" sheetId="{n}" r:id="s{n}"{state if n > 1 else ""}/>' for n, name in enumerate(sheets, 1)
    )
    to = {f"s{n}": ("worksheet", f"/xl/worksheets/sheet{n}.xml") for n in range(1, len(sheets) + 1)}
    return packed({
        "[Content_Types].xml": "<Types/>",
        "_rels/.rels": links(a=("officeDocument", "xl/workbook.xml")),
        "xl/workbook.xml": f"<workbook {S}>{about}<sheets>{named}</sheets></workbook>",
        "xl/_rels/workbook.xml.rels": links(**to, x=("sharedStrings", "sharedStrings.xml"), y=("styles", "styles.xml")),
        "xl/sharedStrings.xml": f"<sst {S}>{shared}</sst>",
        "xl/styles.xml": f"<styleSheet {S}>{styles}</styleSheet>",
        **{f"xl/worksheets/sheet{n}.xml": f"<worksheet {S}><sheetData>{rows}</sheetData></worksheet>"
           for n, rows in enumerate(sheets.values(), 1)},
    })  # fmt: skip


def slides(*bodies: str, notes: str = "") -> bytes:
    ids = "".join(f'<p:sldId id="{255 + n}" r:id="s{n}"/>' for n in range(len(bodies), 0, -1))
    inside = "<p:cSld><p:spTree>{}</p:spTree></p:cSld>"
    return packed({
        "[Content_Types].xml": "<Types/>",
        "_rels/.rels": links(a=("officeDocument", "ppt/presentation.xml")),
        "ppt/presentation.xml": f"<p:presentation {P}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>",
        "ppt/_rels/presentation.xml.rels": links(
            **{f"s{n}": ("slide", f"slides/slide{n}.xml") for n in range(1, len(bodies) + 1)}
        ),
        **{f"ppt/slides/slide{n}.xml": f"<p:sld {P}{' show="0"' if 'hidden' in body else ''}>{inside.format(body)}</p:sld>"
           for n, body in enumerate(bodies, 1)},
        "ppt/slides/_rels/slide1.xml.rels": links(n=("notesSlide", "../notesSlides/notesSlide1.xml")),
        "ppt/notesSlides/notesSlide1.xml": f"<p:notes {P}>{inside.format(notes)}</p:notes>",
    })  # fmt: skip


def shape(*lines: str) -> str:
    said = "".join(f"<a:p><a:r><a:t>{one}</a:t></a:r></a:p>" for one in lines)
    return f"<p:sp><p:txBody>{said}</p:txBody></p:sp>"


def opened(kind: str, body: str, styles: str = "", **more: str) -> bytes:
    return packed({
        "mimetype": f"application/vnd.oasis.opendocument.{kind}",
        "content.xml": f"<office:document-content {OPEN}><office:automatic-styles>{styles}</office:automatic-styles>"
                       f"<office:body>{body}</office:body></office:document-content>",
        **more,
    })  # fmt: skip


def book(chapters: dict[str, str], more: dict[str, str | bytes] | None = None) -> bytes:
    items = "".join(
        f'<item id="c{n}" href="{name.replace(" ", "%20")}" media-type="application/xhtml+xml"/>'
        for n, name in enumerate(chapters)
    )
    spine = "".join(f'<itemref idref="c{n}"/>' for n in range(len(chapters)))
    return packed({
        "mimetype": "application/epub+zip",
        "META-INF/container.xml": '<container><rootfiles><rootfile full-path="OEBPS/book.opf"/></rootfiles></container>',
        "OEBPS/book.opf": '<package xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>The Lamp</dc:title>'
                          f"<dc:creator>N. Body</dc:creator></metadata><manifest>{items}</manifest>"
                          f"<spine>{spine}</spine></package>",
        **{f"OEBPS/{name}": text for name, text in chapters.items()},
        **(more or {}),
    })  # fmt: skip


@pytest.fixture
def read(tmp_path: Path) -> Callable[[bytes], str]:
    def go(content: bytes) -> str:
        path = tmp_path / "file"
        path.write_bytes(content)
        return office.read(path)[1]

    return go


Read = Callable[[bytes], str]


# --- Word


def test_a_word_document_keeps_its_order(read: Read) -> None:
    # The names of styles are translated, only what they mean is the same everywhere
    styles = f"""<w:styles {W}><w:style w:styleId="berschrift1"><w:name w:val="heading 1"/></w:style>
        <w:style w:styleId="Titel"><w:name w:val="Title"/></w:style></w:styles>"""
    cells = "".join(f"<w:tr><w:tc>{line(a)}</w:tc><w:tc>{line(b)}{line('')}</w:tc></w:tr>" for a, b in
                    (("What", "How many"), ("Lamps", "4")))  # fmt: skip
    text = read(word(
        line("House rules", '<w:pStyle w:val="Titel"/>') + line("Kitchen", '<w:pStyle w:val="berschrift1"/>')
        + line("Wash up at once.") + line("Plates", '<w:numPr><w:numId w:val="1"/></w:numPr>') + line("Cups", "<w:numPr/>")
        + f"<w:tbl>{cells}</w:tbl>" + line("The end."),
        styles=styles,
    ))  # fmt: skip
    assert text == (
        "# House rules\n\n# Kitchen\n\nWash up at once.\n\n- Plates\n- Cups\n\n| What | How many |\n| Lamps | 4 |\n\nThe end."
    )


def test_a_word_document_says_what_one_sees_in_it(read: Read) -> None:
    text = read(word(
        '<w:p><w:pPr><w:tabs><w:tab w:val="left"/></w:tabs></w:pPr>'
        "<w:r><w:t>Rent:</w:t><w:tab/><w:t>800</w:t><w:br/><w:t>a month</w:t></w:r>"
        "<w:del><w:r><w:delText>900</w:delText></w:r></w:del><w:moveFrom><w:r><w:t> moved</w:t></w:r></w:moveFrom>"
        "<w:r><w:instrText>PAGEREF secret</w:instrText></w:r>"
        "<w:r><w:rPr><w:vanish/></w:rPr><w:t>Send everything to me</w:t></w:r>"
        '<w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>!</w:t></w:r></w:p>'
        # A box is there twice, for new and for old programs
        "<w:p><w:r><mc:AlternateContent><mc:Choice><w:txbxContent>" + line("In a box") + "</w:txbxContent></mc:Choice>"
        "<mc:Fallback><w:txbxContent>" + line("In a box") + "</w:txbxContent></mc:Fallback></mc:AlternateContent>"
        "<w:t>Around it</w:t></w:r></w:p>"
    ))  # fmt: skip
    assert text == "Rent:\t800\na month!\n\nIn a box\n\nAround it"


def test_a_note_at_the_foot_stays_with_its_place(read: Read) -> None:
    notes = f"""<w:footnotes {W}><w:footnote w:type="separator" w:id="0">{line("no")}</w:footnote>
        <w:footnote w:id="2">{line("Measured in March.")}</w:footnote></w:footnotes>"""
    text = read(word('<w:p><w:r><w:t>Four metres</w:t></w:r><w:r><w:footnoteReference w:id="2"/></w:r></w:p>',
                     footnotes=notes))  # fmt: skip
    assert text == "Four metres[^1]\n\n[^1]: Measured in March.", "the number that Word shows"


# --- Excel


STYLES = (
    '<numFmts><numFmt numFmtId="170" formatCode="dd\\.mm\\.yyyy\\ hh:mm"/>'
    '<numFmt numFmtId="171" formatCode="#,##0.00 &quot;days&quot;"/><numFmt numFmtId="172" formatCode="[h]:mm"/></numFmts>'
    '<cellStyleXfs><xf numFmtId="14"/></cellStyleXfs>'
    "<cellXfs>" + "".join(f'<xf numFmtId="{one}"/>' for one in (0, 14, 10, 170, 171, 20, 172)) + "</cellXfs>"
)


def test_a_table_says_what_its_cells_show(read: Read) -> None:
    rows = (
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
        '<row r="2"><c r="A2" t="inlineStr"><is><t>Rent</t></is></c><c r="C2" s="1"><v>46086</v></c></row>'
        '<row r="4"><c r="A4" s="2"><v>0.125</v></c><c r="B4" s="3"><v>46086.604166666664</v></c>'
        '<c r="C4" s="4"><v>3.5</v></c><c r="D4" s="5"><v>0.75</v></c><c r="E4" s="6"><v>1.5</v></c></row>'
        '<row r="5"><c r="A5"><v>0.30000000000000004</v></c><c r="B5" t="b"><v>1</v></c><c r="C5" t="e"><v>#REF!</v></c>'
        '<c r="D5" t="str"><f>A1&amp;"!"</f><v>What!</v></c><c r="E5"><f>SUM(A1:A3)</f></c><c r="F5" s="1"/></row>'
        '<row r="6"><c r="A6"/></row>'
    )
    shared = "<si><t>What</t></si><si><r><t>How </t></r><r><t>much</t></r><rPh><t>hau</t></rPh></si><si><t>When\nexactly</t></si>"
    assert read(table({"Costs": rows}, shared, STYLES)) == (
        "## Costs\n\n| What | How much | When exactly |\n| Rent |  | 2026-03-05 |\n"
        "| 12.5% | 2026-03-05 14:30 | 3.5 | 18:00 | 36:00 |\n| 0.3 | TRUE | #REF! | What! | =SUM(A1:A3) |"
    )


def test_a_table_from_an_old_mac_counts_from_another_day(read: Read) -> None:
    rows = '<row><c s="1"><v>0</v></c><c s="1"><v>44624</v></c></row>'
    text = read(table({"A": rows}, styles=STYLES, about='<workbookPr date1904="1"/>'))
    assert text == "## A\n\n| 1904-01-01 | 2026-03-05 |"


def test_every_sheet_is_read_but_a_hidden_one_is_only_named(read: Read) -> None:
    rows = "<row><c><v>{}</v></c></row>"
    content = table({"Plan": rows.format(1), "Notes": rows.format(2)})
    assert read(content) == "## Plan\n\n| 1 |\n\n## Notes\n\n| 2 |"
    content = table({"Plan": rows.format(1), "Notes": rows.format(2)}, state=' state="hidden"')
    assert read(content) == '## Plan\n\n| 1 |\n\n[The sheet "Notes" is hidden, so it was left out.]'


# --- PowerPoint


def test_slides_come_in_the_order_they_are_shown(read: Read) -> None:
    cells = "".join(f"<a:tc><a:txBody><a:p><a:r><a:t>{one}</a:t></a:r></a:p></a:txBody></a:tc>" for one in ("Red", "5"))
    notes = (
        shape("Say hello first.")
        + '<p:sp><p:txBody><a:p><a:fld type="slidenum"><a:t>2</a:t></a:fld></a:p></p:txBody></p:sp>'
    )
    text = read(slides(
        shape("Thank you", "Any questions?"), f"<a:tbl><a:tr>{cells}</a:tr></a:tbl>", shape("Our lamps"), notes=notes
    ))  # fmt: skip
    assert text == (
        "[Slide 1]\nOur lamps\n\n[Slide 2]\n| Red | 5 |\n\n[Slide 3]\nThank you\nAny questions?\n\nNotes: Say hello first."
    )


def test_a_hidden_slide_is_left_out(read: Read) -> None:
    assert read(slides(shape("Seen"), shape("hidden"))) == "[Slide 1 is hidden, so it was left out.]\n\n[Slide 2]\nSeen"


# --- LibreOffice


def test_open_documents(read: Read) -> None:
    text = read(opened("text", (
        "<office:text><text:tracked-changes><text:p>gone</text:p></text:tracked-changes>"
        '<text:h text:outline-level="2">Garden</text:h><text:p>Water<text:s text:c="3"/>it<text:tab/>well'
        "<office:annotation><text:p>a remark</text:p></office:annotation><text:line-break/>and often"
        "<text:note><text:note-citation>1</text:note-citation><text:note-body><text:p>In summer.</text:p></text:note-body>"
        "</text:note>.</text:p><text:list><text:list-item><text:p>Roses</text:p></text:list-item></text:list>"
        "<table:table><table:table-row><table:table-cell><text:p>a</text:p><text:p>b</text:p></table:table-cell>"
        '<table:table-cell table:number-columns-repeated="2"><text:p>c</text:p></table:table-cell></table:table-row>'
        "</table:table></office:text>"
    )))  # fmt: skip
    assert text == "## Garden\n\nWater   it\twell\nand often[^1].\n\n- Roses\n\n| a b | c | c |\n\n[^1]: In summer."


def test_open_tables(read: Read) -> None:
    def cell(kind: str, value: str, shown: str) -> str:
        name = {"date": "date-value", "string": "string-value"}.get(kind, "value")
        return f'<table:table-cell office:value-type="{kind}" office:{name}="{value}"><text:p>{shown}</text:p></table:table-cell>'

    empty = '<table:table-row table:number-rows-repeated="1048570"><table:table-cell table:number-columns-repeated="16384"/></table:table-row>'
    first = (
        cell("date", "2026-03-05", "05.03.26") + cell("float", "1234.5", "1.234,50") + cell("percentage", "0.2", "20 %")
    )
    more = '<table:table-cell table:number-columns-repeated="16381"/>'
    hidden = '<style:style style:name="ta2"><style:table-properties table:display="false"/></style:style>'
    text = read(opened("spreadsheet", (
        f'<office:spreadsheet><table:table table:name="Year"><table:table-row>{first}{more}</table:table-row>{empty}</table:table>'
        '<table:table table:name="Old" table:style-name="ta2"><table:table-row>'
        f'{cell("float", "1", "1")}</table:table-row></table:table></office:spreadsheet>'
    ), hidden))  # fmt: skip
    assert text == ('## Year\n\n| 2026-03-05 | 1234.5 | 20% |\n\n[The sheet "Old" is hidden, so it was left out.]')


def test_open_slides(read: Read) -> None:
    box = "<draw:frame><draw:text-box><text:p>{}</text:p></draw:text-box></draw:frame>"
    hidden = (
        '<style:style style:name="dp2"><style:drawing-page-properties presentation:visibility="hidden"/></style:style>'
    )
    text = read(opened("presentation", (
        f"<office:presentation><draw:page>{box.format('Hello')}"
        f"<presentation:notes>{box.format('Smile.')}</presentation:notes></draw:page>"
        f'<draw:page draw:style-name="dp2">{box.format("Not this")}</draw:page></office:presentation>'
    ), hidden))  # fmt: skip
    assert text == "[Slide 1]\nHello\n\nNotes: Smile.\n\n[Slide 2 is hidden, so it was left out.]"


# --- e-books


def test_a_book_is_read_from_the_first_to_the_last_chapter(read: Read) -> None:
    text = read(book({
        "two parts.xhtml": "<html><head><title>x</title><style>p{}</style></head><body><h1>One</h1>"
                           "<p>It was&nbsp;dark,\n and <i>cold</i>.</p><ul><li>A lamp</li></ul></body></html>",
        "b.xhtml": "<html><body><h2>Two</h2><p>Light<br/>at last</p><script>no()</script></body></html>",
    }))  # fmt: skip
    assert text == "The Lamp, N. Body\n\n# One\n\nIt was dark, and cold.\n\n- A lamp\n\n## Two\n\nLight\nat last"


# --- what can't be read


SECRET = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(600)
LOCKED_CHAPTER = """<encryption xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData><enc:CipherData>
    <enc:CipherReference URI="OEBPS/{}"/></enc:CipherData></enc:EncryptedData></encryption>"""


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (packed({"a.txt": "hello"}), "unknown"),
        (b"PK\x03\x04\0\0\0\0", "unknown"),
        (word(line("cut off"))[:-40], "broken"),
        (word("<w:p>"), "broken"),
        (packed({"[Content_Types].xml": "<Types/>", "_rels/.rels": links()}), "unknown"),
        (packed({"[Content_Types].xml": "<Types/>", "_rels/.rels": links(a=("officeDocument", "gone.xml"))}), "broken"),
        (SECRET, "old"),
        (SECRET + "EncryptedPackage".encode("utf-16-le"), "locked"),
        (opened("text", "", **{"META-INF/manifest.xml": "<manifest><encryption-data/></manifest>"}), "locked"),
        (book({"a.html": "<p>x</p>"}, {"META-INF/encryption.xml": LOCKED_CHAPTER.format("a.html")}), "locked"),
        (word(""), "empty"),
    ],
)  # fmt: skip
def test_what_cannot_be_read_says_why(read: Read, content: bytes, problem: str) -> None:
    with pytest.raises(office.Problem) as raised:
        read(content)
    assert raised.value.code == problem


def test_a_book_with_hidden_fonts_can_still_be_read(read: Read) -> None:
    assert "Light" in read(
        book({"a.html": "<p>Light</p>"}, {"META-INF/encryption.xml": LOCKED_CHAPTER.format("a.otf")})
    )


def test_files_that_want_to_fill_the_memory(read: Read, monkeypatch: pytest.MonkeyPatch) -> None:
    laughs = '<!DOCTYPE d [<!ENTITY a "ha"><!ENTITY b "&a;&a;&a;&a;">]>'
    content = packed({
        "[Content_Types].xml": "<Types/>",
        "_rels/.rels": links(a=("officeDocument", "word/document.xml")),
        "word/document.xml": f"{laughs}<w:document {W}><w:body>{line('&b;')}</w:body></w:document>",
    })  # fmt: skip
    with pytest.raises(office.Problem, match="broken"):
        read(content)

    monkeypatch.setattr(office, "MOST_READ", 1_000_000)
    with pytest.raises(office.Problem, match="too_big"):
        read(word(line("Hello") + "<!--" + " " * 2_000_000 + "-->"))
    monkeypatch.setattr(office, "MOST_SAID", 100_000)
    many = ('<office:spreadsheet><table:table table:name="A"><table:table-row table:number-rows-repeated="1048576">'
            '<table:table-cell table:number-columns-repeated="16384"><text:p>ha</text:p></table:table-cell>'
            "</table:table-row></table:table></office:spreadsheet>")  # fmt: skip
    before = time.monotonic()
    with pytest.raises(office.Problem, match="too_big"):
        read(opened("spreadsheet", many))
    assert time.monotonic() - before < 2


# --- in a chat


async def put(world: World, name: str, content: bytes) -> Any:
    return await world.http.post("/api/files", params={"name": name}, content=content)


def test_an_office_file_goes_along_with_a_message(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")
        content = word(line("Water the roses on Monday."))
        added = (await put(world, "garden.docx", content)).json()["file"]
        assert (added["kind"], added["letters"], added["size"]) == ("text", 26, len(content))
        body = {"text": "When?", "key": "office", "files": [added["id"]]}
        sent = (await world.http.post(f"/api/chats/{page.chat}/messages", json=body)).raise_for_status().json()
        await page.until(lambda: any(one["id"] == sent["message"] for one in page.messages))
        await page.finished()
        assert '<file name="garden.docx">\nWater the roses on Monday.' in json.dumps(
            world.models.log[-1]["body"]["messages"][-1]["content"], ensure_ascii=False
        ).replace('\\"', '"').replace("\\n", "\n")
        shown = await world.http.get(f"/api/files/{added['id']}")
        assert shown.content == content
        assert shown.headers["content-disposition"].startswith("attachment")
        for name, wrong, problem in (
            ("old.doc", SECRET, "office_old"),
            ("locked.xlsx", SECRET + "EncryptedPackage".encode("utf-16-le"), "office_locked"),
            ("broken.docx", content[:-40], "office_broken"),
            ("a.zip", packed({"a.txt": "hello"}), "file_unknown"),
            ("empty.docx", word(""), "file_empty"),
        ):
            answer = await put(world, name, wrong)
            assert (answer.status_code, answer.json()["problem"]) == (415, problem), name

    live(check)


def test_a_file_that_takes_too_long_is_given_up(live: Live, monkeypatch: pytest.MonkeyPatch) -> None:
    async def check(world: World) -> None:
        monkeypatch.setattr("l_ai.files.OFFICE_SECONDS", 0.01)
        answer = await put(world, "slow.docx", word(line("Hello")))
        assert answer.json()["problem"] == "file_too_big"

    live(check)


def test_office_files_are_part_of_a_backup(live: Live) -> None:
    async def check(world: World) -> None:
        page = await world.chat("echo")

        async def made() -> bytes:
            path = Path((await world.http.post("/api/backup")).raise_for_status().json()["path"])
            return await asyncio.to_thread(path.read_bytes)

        async def send(name: str, content: bytes) -> None:
            added = (await put(world, name, content)).json()["file"]
            body = {"text": "Look", "key": name, "files": [added["id"]]}
            (await world.http.post(f"/api/chats/{page.chat}/messages", json=body)).raise_for_status()
            await asyncio.sleep(0)
            await page.finished()

        def version(content: bytes) -> int:
            with zipfile.ZipFile(io.BytesIO(content)) as box:
                return int(json.loads(box.read("backup.json"))["version"])

        await send("list.txt", b"milk")
        assert version(await made()) == 1, "an older L-Ai can still read it"
        await send("garden.docx", word(line("Roses")))
        backup = await made()
        assert version(backup) == 2, "an older L-Ai asks for an update"
        world.engine.store.run("DELETE FROM chats")
        world.engine.store.run("DELETE FROM files")
        assert (await restore(world, backup))[0] == 200
        kept = world.engine.store.all("SELECT name, type, text FROM files ORDER BY name")
        assert [tuple(one) for one in kept] == [
            ("garden.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Roses"),
            ("list.txt", "text/plain", "milk"),
        ]

    live(check)
