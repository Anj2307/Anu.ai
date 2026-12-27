"""Turns Markdown into PDF, Word and Excel files."""

import io
import re
from pathlib import Path

from markdown_it import MarkdownIt

MAX_CHARS = 200_000
TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
# Characters that XML, and so Word and Excel, cannot hold.
BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
NUMBER = re.compile(r"-?(0|[1-9]\d*|[1-9]\d{0,2}(,\d{2,3})+)(\.\d+)?")

# One look for every kind of file, matching the app.
BRAND = (23, 89, 77)
INK = (33, 41, 38)
SOFT = (110, 122, 117)
LINE = (214, 222, 213)
TINT = (242, 245, 240)
BRAND_HEX, LINE_HEX, TINT_HEX = (
    "".join(f"{c:02X}" for c in x) for x in (BRAND, LINE, TINT)
)


def blocks(markdown: str) -> list[tuple]:
    """(kind, detail, runs). A run is (text, bold, italic)."""
    parser = MarkdownIt("commonmark").enable("table")
    out, lists, table, kind, detail = [], [], None, "text", 0
    quoted = 0
    for token in parser.parse(BAD.sub("", markdown)):
        name = token.type
        if name in ("blockquote_open", "blockquote_close"):
            quoted += token.nesting
        elif name == "heading_open":
            kind, detail = "heading", int(token.tag[1])
        elif name in ("bullet_list_open", "ordered_list_open"):
            start = int(token.attrGet("start") or 1)
            lists.append(start if name.startswith("ordered") else None)
        elif name in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
        elif name == "list_item_open":
            number = lists[-1]
            kind, detail = "item", (len(lists), number)
            if number is not None:
                lists[-1] = number + 1
        elif name == "table_open":
            table = []
        elif name == "tr_open":
            table.append([])
        elif name == "table_close":
            out.append(("table", table, []))
            table = None
        elif name in ("fence", "code_block"):
            out.append(("code", 0, [(token.content.rstrip("\n"), False, False)]))
        elif name == "hr":
            out.append(("rule", 0, []))
        elif name == "inline":
            runs, bold, italic = [], 0, 0
            for part in token.children:
                if part.type in ("strong_open", "strong_close"):
                    bold += part.nesting
                elif part.type in ("em_open", "em_close"):
                    italic += part.nesting
                elif part.type in ("softbreak", "hardbreak"):
                    runs.append(("\n", False, False))
                elif part.content:
                    runs.append((part.content, bold > 0, italic > 0))
            if table is not None:
                table[-1].append("".join(r[0] for r in runs))
            else:
                if quoted and kind == "text":
                    kind = "quote"
                out.append((kind, detail, runs))
                kind, detail = "text", 0
    return out


def plain(runs) -> str:
    return "".join(r[0] for r in runs)


def shade(cell, colour: str):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    fill = OxmlElement("w:shd")
    fill.set(qn("w:val"), "clear")
    fill.set(qn("w:fill"), colour)
    cell._tc.get_or_add_tcPr().append(fill)


def page_number(paragraph):
    """A field Word fills in on every page."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    paragraph._p.append(field)


def to_docx(title: str, markdown: str) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    document = Document()
    document.core_properties.title = title
    for section in document.sections:
        section.left_margin = section.right_margin = Mm(20)
        section.top_margin = section.bottom_margin = Mm(18)
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        page_number(footer)
    normal = document.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(11)
    normal.font.color.rgb = RGBColor(*INK)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    # Hindi and other scripts need their own font, or Word shows boxes.
    fonts = normal.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), "Nirmala UI")
    for name, size in (("Title", 24), ("Heading 1", 18), ("Heading 2", 14),
                       ("Heading 3", 12), ("Heading 4", 11)):  # fmt: skip
        style = document.styles[name]
        style.font.name, style.font.size = "Calibri", Pt(size)
        style.font.color.rgb = RGBColor(*BRAND)

    parts = blocks(markdown)
    if parts and parts[0][:2] == ("heading", 1):
        title, parts = plain(parts[0][2]), parts[1:]
    document.add_heading(title, level=0)
    for kind, detail, runs in parts:
        if kind == "table":
            width = max(map(len, detail))
            table = document.add_table(rows=len(detail), cols=width)
            table.style = "Table Grid"
            for n, (row, cells) in enumerate(zip(table.rows, detail)):
                for cell, text in zip(row.cells, cells):
                    cell.text = text
                for cell in row.cells:
                    if n == 0:
                        shade(cell, BRAND_HEX)
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
                            run.font.color.rgb = RGBColor(255, 255, 255)
                    elif n % 2 == 0:
                        shade(cell, TINT_HEX)
            document.add_paragraph()
            continue
        if kind == "heading":
            paragraph = document.add_heading(level=min(detail, 4))
        elif kind == "item":
            depth, number = detail
            style = "List Number" if number is not None else "List Bullet"
            if depth > 1:
                style += f" {min(depth, 3)}"
            paragraph = document.add_paragraph(style=style)
        else:
            paragraph = document.add_paragraph(
                style="Quote" if kind == "quote" else None
            )
        for text, bold, italic in runs:
            run = paragraph.add_run(text)
            run.bold, run.italic = bold or None, italic or None
            if kind == "code":
                run.font.name, run.font.size = "Consolas", Pt(9.5)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def value(text: str):
    """Numbers become numbers, so Excel can add them up. "007" stays text."""
    text = text.strip()
    if NUMBER.fullmatch(text) and len(text) < 16:
        number = float(text.replace(",", ""))
        return int(number) if number.is_integer() and "." not in text else number
    return text


def to_xlsx(title: str, markdown: str) -> bytes:
    """One sheet for each table, named after the heading above it."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    book = Workbook()
    book.remove(book.active)
    found, heading, lines = [], "", []
    for kind, detail, runs in blocks(markdown):
        if kind == "table":
            found.append((heading, detail))
        else:
            if kind == "heading":
                heading = plain(runs)
            if runs:
                lines.append([plain(runs)])
    used = set()
    for name, rows in found or [(title, lines or [[""]])]:
        name = re.sub(r"[\[\]:*?/\\]", " ", name or title).strip()[:28] or "Sheet"
        base, n = name, 2
        while name.lower() in used:
            name, n = f"{base} {n}", n + 1
        used.add(name.lower())
        sheet = book.create_sheet(name)
        for row in rows:
            sheet.append([value(c) if found else c for c in row])
        for cells in sheet.iter_rows():
            for cell in cells:
                if cell.data_type == "f":
                    cell.data_type = "s"  # text from a model is never run
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        if found:
            edge = Side(style="thin", color=LINE_HEX)
            for cells in sheet.iter_rows():
                for cell in cells:
                    cell.border = Border(left=edge, right=edge, top=edge, bottom=edge)
                    if cell.row > 1 and cell.row % 2:
                        cell.fill = PatternFill("solid", fgColor=TINT_HEX)
            for cell in sheet[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor=BRAND_HEX)
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
        for column in sheet.columns:
            longest = max(len(str(c.value or "")) for c in column)
            sheet.column_dimensions[column[0].column_letter].width = min(
                max(longest + 2, 10), 60
            )
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# The first set of fonts that exists is used: Windows, then common Linux packages.
NOTO = "/usr/share/fonts/truetype/noto/NotoSans"
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
FONTS = [
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    (f"{DEJAVU}.ttf", f"{DEJAVU}-Bold.ttf"),
    (f"{NOTO}-Regular.ttf", f"{NOTO}-Bold.ttf"),
]
OTHER_SCRIPTS = [
    "C:/Windows/Fonts/Nirmala.ttc",  # Indian scripts
    f"{NOTO}Devanagari-Regular.ttf",
    "C:/Windows/Fonts/seguisym.ttf",  # symbols
]


def to_pdf(title: str, markdown: str) -> bytes:
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    class Page(FPDF):
        running = ""  # the title, repeated at the top of later pages
        family_name = "Helvetica"

        def header(self):
            if self.page_no() == 1:
                return
            self.set_font(self.family_name, "", 8.5)
            self.set_text_color(*SOFT)
            self.cell(0, 5, self.running, align="R")
            self.set_draw_color(*LINE)
            self.line(self.l_margin, 17, self.w - self.r_margin, 17)
            self.set_y(22)

        def footer(self):
            self.set_y(-14)
            self.set_font(self.family_name, "", 8.5)
            self.set_text_color(*SOFT)
            self.cell(0, 8, str(self.page_no()), align="C")

    pdf = Page()
    pdf.set_title(title)
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, 20)
    family, unicode = "Helvetica", False
    for regular, bold in FONTS:
        if Path(regular).exists() and Path(bold).exists():
            italic = regular.replace("arial.ttf", "ariali.ttf")
            bold_italic = bold.replace("arialbd.ttf", "arialbi.ttf")
            for style, path in (("", regular), ("B", bold), ("I", italic),
                                ("BI", bold_italic)):  # fmt: skip
                pdf.add_font("body", style, path if Path(path).exists() else regular)
            family, unicode = "body", True
            break
    extra = []
    for i, path in enumerate(OTHER_SCRIPTS):
        if unicode and Path(path).exists():
            pdf.add_font(f"other{i}", "", path)
            extra.append(f"other{i}")
    pdf.set_fallback_fonts(extra, exact_match=False)
    pdf.set_text_shaping(unicode)  # joins the parts of Hindi and Tamil letters
    mono = "C:/Windows/Fonts/consola.ttf"
    if unicode and Path(mono).exists():
        pdf.add_font("mono", "", mono)
    else:
        mono = ""

    def safe(text: str) -> str:
        if unicode:
            return text
        return text.encode("latin-1", "replace").decode("latin-1")

    def write(runs, size=11, indent=0.0, height=6.2, colour=INK, strong=False):
        """Wraps like a paragraph and keeps bold and italic words."""
        pdf.set_left_margin(20 + indent)
        pdf.set_x(20 + indent)
        pdf.set_text_color(*colour)
        for text, bold, italic in runs:
            style = ("B" if bold or strong else "") + ("I" if italic else "")
            pdf.set_font(family, style, size)
            pdf.write(height, safe(text))
        pdf.ln(height)
        pdf.set_left_margin(20)

    parts = blocks(markdown)
    if parts and parts[0][:2] == ("heading", 1):
        title, parts = plain(parts[0][2]), parts[1:]
    pdf.family_name, pdf.running = family, safe(title[:80])
    pdf.add_page()
    write([(title, True, False)], size=23, height=10.5, colour=BRAND)
    pdf.set_fill_color(*BRAND)
    pdf.rect(20, pdf.get_y() + 1.5, 24, 1.4, style="F")
    pdf.ln(7)

    for kind, detail, runs in parts:
        if kind == "table":
            width = max(map(len, detail))
            pdf.set_font(family, "", 9 if width > 5 else 10)
            pdf.set_text_color(*INK)
            pdf.set_draw_color(*LINE)
            pdf.set_fill_color(255, 255, 255)  # the rows between the tinted ones
            head = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BRAND)
            with pdf.table(
                headings_style=head,
                text_align="LEFT",
                borders_layout="HORIZONTAL_LINES",
                cell_fill_color=TINT,
                cell_fill_mode="ROWS",
                padding=2,
                line_height=5.2,
            ) as table:
                for cells in detail:
                    row = table.row()
                    for text in cells + [""] * (width - len(cells)):
                        row.cell(safe(text))
            pdf.ln(5)
        elif kind == "rule":
            pdf.set_draw_color(*LINE)
            y = pdf.get_y() + 2
            pdf.line(20, y, pdf.w - 20, y)
            pdf.ln(6)
        elif kind == "heading":
            size = {1: 17, 2: 14, 3: 12}.get(detail, 11)
            if pdf.will_page_break(28):  # never a heading alone at the foot
                pdf.add_page()
            pdf.ln(4)
            write(runs, size, height=size * 0.55, colour=BRAND, strong=True)
            if detail <= 2:
                pdf.set_draw_color(*LINE)
                pdf.line(20, pdf.get_y() + 1.2, pdf.w - 20, pdf.get_y() + 1.2)
                pdf.ln(3)
            else:
                pdf.ln(1)
        elif kind == "item":
            depth, number = detail
            mark = f"{number}." if number is not None else "\u2022" if unicode else "-"
            left = 6 * depth - 4
            pdf.set_font(family, "B", 11)
            pdf.set_text_color(*BRAND)
            if pdf.will_page_break(6.2):
                pdf.add_page()
            pdf.set_x(20 + left)
            pdf.cell(6, 6.2, mark)
            write(runs, indent=left + 6)
            pdf.ln(0.8)
        elif kind == "quote":
            top, page = pdf.get_y(), pdf.page_no()
            write(runs, indent=6, colour=SOFT)
            if pdf.page_no() == page:
                pdf.set_fill_color(*BRAND)
                pdf.rect(20, top, 1.2, pdf.get_y() - top, style="F")
            pdf.ln(3)
        elif kind == "code":
            pdf.set_font("mono" if mono else family, "", 9)
            pdf.set_text_color(*INK)
            pdf.set_fill_color(*TINT)
            pdf.multi_cell(
                0, 4.8, safe(plain(runs)), align="L", fill=True, padding=3,
                new_x="LMARGIN", new_y="NEXT",
            )  # fmt: skip
            pdf.ln(3)
        else:
            write(runs)
            pdf.ln(2.5)
    return bytes(pdf.output())


MAKE = {"pdf": to_pdf, "docx": to_docx, "xlsx": to_xlsx}


def file_name(title: str, kind: str) -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*\s]+', " ", title).strip(" .")[:60]
    return f"{name or 'document'}.{kind}"
