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


def blocks(markdown: str) -> list[tuple]:
    """(kind, detail, runs). A run is (text, bold, italic)."""
    parser = MarkdownIt("commonmark").enable("table")
    out, lists, table, kind, detail = [], [], None, "text", 0
    for token in parser.parse(BAD.sub("", markdown)):
        name = token.type
        if name == "heading_open":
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
                out.append((kind, detail, runs))
                kind, detail = "text", 0
    return out


def plain(runs) -> str:
    return "".join(r[0] for r in runs)


def to_docx(title: str, markdown: str) -> bytes:
    from docx import Document

    document = Document()
    document.core_properties.title = title
    # Hindi and other scripts need their own font, or Word shows boxes.
    from docx.oxml.ns import qn

    fonts = document.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), "Nirmala UI")
    for kind, detail, runs in blocks(markdown):
        if kind == "table":
            width = max(map(len, detail))
            table = document.add_table(rows=len(detail), cols=width)
            table.style = "Light Grid Accent 1"
            for row, cells in zip(table.rows, detail):
                for cell, text in zip(row.cells, cells):
                    cell.text = text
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
            paragraph = document.add_paragraph()
        for text, bold, italic in runs:
            run = paragraph.add_run(text)
            run.bold, run.italic = bold or None, italic or None
            if kind == "code":
                run.font.name = "Consolas"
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
    from openpyxl.styles import Alignment, Font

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
            for cell in sheet[1]:
                cell.font = Font(bold=True)
            sheet.freeze_panes = "A2"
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
    from fpdf.enums import XPos, YPos
    from fpdf.fonts import FontFace

    pdf = FPDF()
    pdf.set_title(title)
    pdf.set_auto_page_break(True, 18)
    pdf.add_page()
    family, unicode = "Helvetica", False
    for regular, bold in FONTS:
        if Path(regular).exists() and Path(bold).exists():
            for style, path in (("", regular), ("B", bold), ("I", regular)):
                pdf.add_font("body", style, path)
            pdf.add_font("body", "BI", bold)
            family, unicode = "body", True
            break
    extra = []
    for i, path in enumerate(OTHER_SCRIPTS):
        if unicode and Path(path).exists():
            pdf.add_font(f"other{i}", "", path)
            extra.append(f"other{i}")
    pdf.set_fallback_fonts(extra, exact_match=False)
    pdf.set_text_shaping(unicode)  # joins the parts of Hindi and Tamil letters

    def safe(text: str) -> str:
        if unicode:
            return text
        return text.encode("latin-1", "replace").decode("latin-1")

    def write(text, size=11, style="", indent=0, height=6, face=None):
        pdf.set_font(face or family, style, size)
        pdf.set_x(pdf.l_margin + indent)
        pdf.multi_cell(
            0, height, safe(text), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT
        )

    for kind, detail, runs in blocks(markdown):
        if kind == "table":
            width = max(map(len, detail))
            pdf.set_font(family, "", 9 if width > 5 else 10)
            with pdf.table(
                headings_style=FontFace(emphasis="BOLD"), text_align="LEFT"
            ) as table:
                for cells in detail:
                    row = table.row()
                    for text in cells + [""] * (width - len(cells)):
                        row.cell(safe(text))
            pdf.ln(3)
        elif kind == "rule":
            y = pdf.get_y() + 2
            pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
            pdf.ln(5)
        elif kind == "heading":
            size = {1: 18, 2: 15, 3: 13}.get(detail, 12)
            pdf.ln(2)
            write(plain(runs), size, "B", height=size * 0.55)
            pdf.ln(1)
        elif kind == "item":
            depth, number = detail
            mark = f"{number}." if number is not None else "•" if unicode else "-"
            write(f"{mark} {plain(runs)}", indent=5 * depth)
        elif kind == "code":
            mono = "C:/Windows/Fonts/consola.ttf"
            if unicode and Path(mono).exists():
                pdf.add_font("mono", "", mono)
                write(plain(runs), 9, height=4.5, face="mono")
            else:
                write(plain(runs), 9, height=4.5)
            pdf.ln(2)
        else:
            styles = {(r[1], r[2]) for r in runs if r[0].strip()}
            style = "B" if styles == {(True, False)} else ""
            write(plain(runs), style=style)
            pdf.ln(2)
    return bytes(pdf.output())


MAKE = {"pdf": to_pdf, "docx": to_docx, "xlsx": to_xlsx}


def file_name(title: str, kind: str) -> str:
    name = re.sub(r'[\x00-\x1f<>:"/\\|?*\s]+', " ", title).strip(" .")[:60]
    return f"{name or 'document'}.{kind}"
