"""Presentations. The model fills in slides; here they are checked and made into a
PowerPoint file with real titles, charts, tables and notes, so all of it can be edited.

web/js/slides.js draws the same layouts in the browser. Change both together.
"""

import io
import logging
import re
from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from anu.core.db import new_id
from anu.services import images
from anu.services.documents import BAD
from anu.services.study import Title
from anu.services.study import text as words

log = logging.getLogger(__name__)
TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
COLOURS = {  # dark, light, accent: the same as in web/js/design.js
    "forest": ("123C33", "F4EFE2", "F3B33D"),
    "ocean": ("0F2F57", "E9F3FA", "2FC1C6"),
    "sunset": ("5B1A33", "FFF0E4", "FF7A45"),
    "berry": ("3A1259", "F8ECFB", "FF5FA2"),
    "gold": ("2A2013", "FBF4E4", "D9A441"),
    "mono": ("141414", "F1F1EF", "FF4B3E"),
}
DARK = ("title", "section", "closing")


class Column(BaseModel):
    heading: words(60)
    points: list[words(140)] = Field(min_length=1, max_length=5)


class Stat(BaseModel):
    value: words(14) = Field(description="Short, such as 48% or Rs 2 crore")
    label: words(90)


class Series(BaseModel):
    name: words(40)
    values: list[float] = Field(min_length=2, max_length=12)


class Chart(BaseModel):
    kind: Literal["bar", "line", "pie"] = "bar"
    labels: list[words(30)] = Field(min_length=2, max_length=12)
    series: list[Series] = Field(min_length=1, max_length=4)
    unit: words(12, 0) = Field("", description="Such as % or lakh")

    @model_validator(mode="after")
    def check(self):
        for s in self.series:
            if len(s.values) != len(self.labels):
                raise ValueError(f"{s.name} needs one value for each label")
        slices = self.series[0].values
        if self.kind == "pie" and (
            len(self.series) > 1
            or len(slices) > 6
            or min(slices) < 0
            or not any(slices)
        ):
            self.kind = "bar"
        return self


class Slide(BaseModel):
    layout: Literal[
        "title",
        "section",
        "points",
        "columns",
        "stats",
        "chart",
        "table",
        "quote",
        "closing",
    ] = "points"
    heading: words(160) = Field(description="The point of the slide, as a sentence")
    text: words(500, 0) = Field("", description="A line or two. For quote: the quote")
    points: list[words(180)] = Field(default_factory=list, max_length=7)
    columns: list[Column] = Field(default_factory=list, max_length=3)
    stats: list[Stat] = Field(default_factory=list, max_length=4)
    chart: Chart | None = None
    table: list[list[str]] = Field(
        default_factory=list, max_length=10, description="Rows; the first has headings"
    )
    source: words(160, 0) = Field("", description="Where its numbers come from")
    notes: words(1200, 0) = Field("", description="What the speaker says, in full")

    @field_validator("table")
    @classmethod
    def even(cls, rows):
        rows = [[str(c).strip()[:120] for c in row][:6] for row in rows if row]
        wide = max((len(r) for r in rows), default=0)
        return [r + [""] * (wide - len(r)) for r in rows]

    @model_validator(mode="after")
    def check(self):
        needs = {
            "columns": len(self.columns) > 1,
            "stats": bool(self.stats),
            "chart": self.chart is not None,
            "table": len(self.table) > 1,
            "quote": bool(self.text),
        }
        if not needs.get(self.layout, True):
            self.layout = "points"  # what there is can still be shown as text
        if self.layout == "points" and not (self.points or self.text):
            # Or it has the content of another layout and only the name is wrong.
            self.layout = next((k for k, ready in needs.items() if ready), "")
            if not self.layout:
                raise ValueError(f'the slide "{self.heading}" has no content')
        return self


class Deck(BaseModel):
    """A presentation as the user last left it: they may have removed any slide."""

    title: Title
    colour: Literal[tuple(COLOURS)] = "forest"
    slides: list[Slide] = Field(min_length=1, max_length=30)


class SlidesArgs(Deck):
    subtitle: words(160, 0) = ""
    slides: list[Slide] = Field(min_length=2, max_length=25)
    picture: words(700, 0) = Field(
        "",
        description="In English, a photo for the first slide: subject, place, light. "
        "No words in it. Empty for none",
    )
    own_picture: bool = Field(
        False, description="True to use the picture the user sent instead"
    )

    @model_validator(mode="after")
    def opening(self):
        if self.slides[0].layout != "title":
            first = Slide(layout="title", heading=self.title, text=self.subtitle)
            self.slides = [first, *self.slides]
        elif not self.slides[0].text:
            self.slides[0].text = self.subtitle
        return self


async def make_slides(ctx, a: SlidesArgs) -> str:
    file, note = "", ""
    if a.own_picture:
        found = await images.newest_file(ctx)
        file = found.id if found else ""
        note = "" if found else " There was no picture in this chat, so it has none."
    elif a.picture and ctx.services.settings.anu_image_model != "off":
        prompt = f"{a.picture}. No text, no letters, no logo."
        try:
            file = (await images.draw(ctx, prompt, "square")).id
        except images.ImageError as exc:
            note = f" The first slide has no photo: {exc}"
    ctx.card(
        {
            **a.model_dump(exclude={"picture", "own_picture", "subtitle"}),
            "type": "slides",
            "id": new_id(),
            "file": file,
        }
    )
    return (
        "The presentation is on the user's screen, with buttons to edit, present and "
        "download it as PowerPoint. Do not repeat its content." + note
    )


def as_markdown(card: dict) -> str:
    """For downloaded chats."""
    out = [f"### {card['title']}"]
    for i, s in enumerate(card["slides"], 1):
        lines = [f"**{i}. {s['heading']}**", s["text"]]
        lines += [f"- {p}" for p in s["points"]]
        lines += [f"- {c['heading']}: {'; '.join(c['points'])}" for c in s["columns"]]
        lines += [f"- {x['value']} {x['label']}" for x in s["stats"]]
        for series in (s["chart"] or {}).get("series", []):
            pairs = zip(s["chart"]["labels"], series["values"])
            lines.append(
                f"- {series['name']}: " + ", ".join(f"{a} {b}" for a, b in pairs)
            )
        lines += [f"- {' | '.join(row)}" for row in s["table"]]
        out.append("\n".join(x for x in lines if x))
    return "\n\n".join(out)


# ---- the PowerPoint file ----

WIDE, HIGH, EDGE = 13.333, 7.5, 0.8  # inches
INNER = WIDE - 2 * EDGE
FONT = "Calibri"  # on Windows and Mac, and Google Slides has it too


def lines_of(text: str, size: float, width: float) -> int:
    """About how many lines the text takes. A little too many is better than too few."""
    room, count = width * 72 / size, 0
    for paragraph in text.split("\n"):
        used, count = 0.0, count + 1
        for word in paragraph.split():
            long = sum(
                (
                    1.0
                    if ord(c) > 0x2E80
                    else 0.64 if c.isupper() or ord(c) > 0x900 else 0.5
                )
                for c in word
            )
            if used and used + long > room:
                used, count = 0.0, count + 1
            used += long + 0.25
            count += int(long // room)
    return count


def fit(texts, width, height, largest, smallest, gap=0.0) -> float:
    """The largest size at which all paragraphs fit in the box."""
    size = largest
    while size > smallest:
        high = sum(lines_of(t, size, width) * size * 1.2 + gap * size for t in texts)
        if high <= height * 72:
            break
        size -= 1
    return size


def blend(a: str, b: str, share: float) -> str:
    pairs = zip(bytes.fromhex(a), bytes.fromhex(b))
    return bytes(round(x + (y - x) * share) for x, y in pairs).hex().upper()


def template(colour: str):
    """An empty file whose own theme, title and text places have Anu's look, so slides
    the user adds later match, and PowerPoint's colour menu changes all of it."""
    from pptx import Presentation
    from pptx.oxml import parse_xml
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(WIDE), Inches(HIGH)
    for layout in list(deck.slide_layouts):
        if layout.name not in ("Title and Content", "Title Only"):
            deck.slide_layouts.remove(layout)
    master = deck.slide_master
    dark, light, accent = COLOURS[colour]
    shades = {
        "dk1": "21292E",
        "lt1": "FFFFFF",
        "dk2": dark,
        "lt2": light,
        "accent1": dark,
        "accent2": accent,
        "accent3": blend(dark, accent, 0.5),
        "accent4": blend(dark, "FFFFFF", 0.5),
        "accent5": blend(accent, "FFFFFF", 0.4),
        "accent6": "7A8783",
        "hlink": blend(dark, accent, 0.3),
        "folHlink": "7A8783",
    }
    part = next(
        r.target_part for r in master.part.rels.values() if "theme" in r.reltype
    )
    theme = parse_xml(part.blob)
    for name, value in shades.items():
        slot = theme.find(f".//{qn('a:clrScheme')}/{qn('a:' + name)}")
        for old in list(slot):
            slot.remove(old)
        slot.append(
            parse_xml(
                '<a:srgbClr xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/'
                f'main" val="{value}"/>'
            )
        )
    for kind in ("majorFont", "minorFont"):
        theme.find(f".//{qn('a:' + kind)}/{qn('a:latin')}").set("typeface", FONT)
    from lxml import etree

    part._blob = etree.tostring(theme, xml_declaration=True, encoding="UTF-8")

    places = {
        "TITLE": (EDGE, 0.55, INNER, 1.2),
        "BODY": (EDGE, 2.0, INNER, 4.6),
        "SLIDE_NUMBER": (WIDE - EDGE - 1, 6.92, 1, 0.3),
        "FOOTER": (EDGE, 6.92, 8, 0.3),
        "DATE": (WIDE / 2, 6.92, 2, 0.3),
    }
    for page in (master, *deck.slide_layouts):
        for shape in page.placeholders:
            kind = shape.placeholder_format.type
            if (
                kind is not None
                and kind.name in places
                and shape._element.spPr.xfrm is not None
            ):
                at = places[kind.name]
                shape.left, shape.top, shape.width, shape.height = map(Inches, at)
    styles = master._element.find(qn("p:txStyles"))
    title = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
    title.set("algn", "l")
    title.find(qn("a:defRPr")).set("b", "1")
    title.find(qn("a:defRPr")).set("sz", str(Pt(32).centipoints))
    return deck


def to_pptx(deck: Deck, photo: bytes | None = None) -> bytes:
    try:
        photo = photo and crop(photo, 5.5 / HIGH)
    except Exception as exc:  # the slides are worth having without it too
        log.warning("The photo for the slides cannot be used: %r", exc)
        photo = None
    return Builder(deck, photo).save()


class Builder:
    def __init__(self, deck: Deck, photo: bytes | None):
        self.deck, self.photo = deck, photo
        self.file = template(deck.colour)
        self.file.core_properties.title = clean(deck.title)
        self.file.core_properties.author = ""
        self.layouts = {x.name: x for x in self.file.slide_layouts}

    def save(self) -> bytes:
        for i, slide in enumerate(self.deck.slides):
            bulleted = slide.layout == "points" and slide.points
            name = "Title and Content" if bulleted else "Title Only"
            page = self.file.slides.add_slide(self.layouts[name])
            self.page = page
            if slide.layout in DARK:
                self.dark(slide, first=i == 0)
            else:
                self.heading(slide)
                getattr(self, slide.layout)(slide)
                self.footer(slide, page)
            if slide.notes:
                page.notes_slide.notes_text_frame.text = clean(slide.notes)
        out = io.BytesIO()
        self.file.save(out)
        return out.getvalue()

    # ---- pieces ----

    def colour(self, target, name: str):
        from pptx.enum.dml import MSO_THEME_COLOR

        target.theme_color = getattr(MSO_THEME_COLOR, name)

    def write(
        self, frame, texts, size, colour="TEXT_1", bold=False, gap=0.0, align=None
    ):
        """Puts paragraphs in a text frame."""
        from pptx.enum.text import MSO_AUTO_SIZE
        from pptx.util import Pt

        frame.word_wrap, frame.auto_size = True, MSO_AUTO_SIZE.NONE
        for i, text in enumerate(texts):
            p = frame.paragraphs[0] if not i else frame.add_paragraph()
            run = p.add_run()
            run.text = clean(text)
            run.font.size, run.font.bold = Pt(size), bold
            self.colour(run.font.color, colour)
            p.line_spacing = 1.0
            if i and gap:
                p.space_before = Pt(size * gap)
            if align:
                p.alignment = align

    def box(self, x, y, w, h, texts, size, anchor="TOP", **look):
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches

        shape = self.page.shapes.add_textbox(*map(Inches, (x, y, w, h)))
        frame = shape.text_frame
        frame.margin_left = frame.margin_right = frame.margin_top = 0
        frame.margin_bottom = 0
        frame.vertical_anchor = getattr(MSO_ANCHOR, anchor)
        self.write(frame, texts, size, **look)
        return shape

    def form(self, kind, x, y, w, h, colour):
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Inches

        shape = self.page.shapes.add_shape(
            getattr(MSO_SHAPE, kind), *map(Inches, (x, y, w, h))
        )
        shape.fill.solid()
        self.colour(shape.fill.fore_color, colour)
        shape.line.fill.background()
        shape.shadow.inherit = False
        return shape

    def title(self, text, x, y, w, h, size, colour, anchor="TOP"):
        """The real title of the slide, for PowerPoint's own list and screen readers."""
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches

        shape = self.page.shapes.title
        shape.left, shape.top, shape.width, shape.height = map(Inches, (x, y, w, h))
        frame = shape.text_frame
        frame.margin_left = frame.margin_right = frame.margin_top = 0
        frame.margin_bottom = 0
        frame.vertical_anchor = getattr(MSO_ANCHOR, anchor)
        self.write(frame, [text], size, colour, bold=True)

    def heading(self, slide):
        size = fit([slide.heading], INNER, 1.15, 34, 22)
        self.form("RECTANGLE", 0, 0, 0.2, HIGH, "TEXT_2")
        self.form("RECTANGLE", 0, 0.62, 0.2, 0.62, "ACCENT_2")
        self.title(slide.heading, EDGE, 0.55, INNER, 1.2, size, "TEXT_2")

    def footer(self, slide, page):
        if slide.source:
            source = f"Source: {re.sub(r'^source: *', '', slide.source, flags=re.I)}"
            self.box(EDGE, 6.92, 10, 0.3, [source], 12, colour="ACCENT_6")
        from pptx.oxml.ns import qn

        # The number of the page, which follows along when slides are moved.
        for shape in page.slide_layout.placeholders:
            if shape.placeholder_format.type.name == "SLIDE_NUMBER":
                number = deepcopy(shape._element)
                number.find(".//" + qn("p:cNvPr")).set("id", str(900))
                page.shapes._spTree.append(number)

    # ---- layouts ----

    def dark(self, slide, first):
        from pptx.util import Inches

        page = self.page
        page.background.fill.solid()
        self.colour(page.background.fill.fore_color, "TEXT_2")
        photo = self.photo if first else None
        width = 6.4 if photo else 9.6
        if photo:
            picture = page.shapes.add_picture(
                io.BytesIO(photo),
                *map(Inches, (WIDE - 5.5, 0, 5.5, HIGH)),
            )
            picture._element.nvPicPr.cNvPr.set("descr", "Cover picture")
        else:
            big = 4.6 if slide.layout == "section" else 5.6
            self.form(
                "OVAL", WIDE - big * 0.72, HIGH - big * 0.72, big, big, "ACCENT_2"
            )
            small = big * 0.5
            self.form(
                "OVAL",
                WIDE - big * 0.72 + big / 4,
                HIGH - big * 0.72 + big / 4,
                small,
                small,
                "TEXT_2",
            )
        largest = 54 if first else 44
        size = fit([slide.heading], width, 2.7, largest, 28)
        self.form("RECTANGLE", EDGE, 1.15, 0.42, 0.42, "ACCENT_2")
        self.title(slide.heading, EDGE, 1.5, width, 2.8, size, "BACKGROUND_1", "BOTTOM")
        rest = [slide.text] * bool(slide.text) + slide.points
        if rest:
            size = fit(rest, width, 2.1, 24, 14, 0.35)
            self.box(EDGE, 4.6, width, 2.1, rest, size, colour="BACKGROUND_2", gap=0.35)

    def points(self, slide):
        from pptx.util import Inches

        top = 2.0
        if slide.text:
            size = fit([slide.text], INNER, 1.3 if slide.points else 4.4, 24, 16)
            high = lines_of(slide.text, size, INNER) * size * 1.2 / 72
            self.box(EDGE, top, INNER, high, [slide.text], size)
            top += high + 0.3
        if not slide.points:
            return
        body = next(p for p in self.page.placeholders if p.placeholder_format.idx == 1)
        width, high = INNER - 0.4, 6.7 - top
        body.left, body.top, body.width, body.height = map(
            Inches, (EDGE, top, INNER, high)
        )
        frame = body.text_frame
        frame.margin_left = frame.margin_top = 0
        size = fit(slide.points, width, high, 26, 15, 0.55)
        self.write(frame, slide.points, size, gap=0.55)
        for p in frame.paragraphs:
            bullet(p, size)

    def columns(self, slide):
        count = len(slide.columns)
        gap, top, high = 0.35, 2.05, 4.55
        if slide.text:
            size = fit([slide.text], INNER, 0.7, 20, 14)
            self.box(EDGE, top - 0.1, INNER, 0.7, [slide.text], size)
            top, high = top + 0.75, high - 0.75
        wide = (INNER - gap * (count - 1)) / count
        inner = wide - 0.7
        head = min(fit([c.heading], inner, 0.75, 24, 15) for c in slide.columns)
        size = min(
            fit(c.points, inner - 0.3, high - 1.6, 20, 12, 0.45) for c in slide.columns
        )
        for i, column in enumerate(slide.columns):
            x = EDGE + i * (wide + gap)
            card = self.form("ROUNDED_RECTANGLE", x, top, wide, high, "BACKGROUND_2")
            card.adjustments[0] = 0.04
            self.form("RECTANGLE", x + 0.35, top + 0.35, 0.5, 0.09, "ACCENT_2")
            at = (x + 0.35, top + 0.55, inner, 0.8)
            self.box(*at, [column.heading], head, colour="TEXT_2", bold=True)
            shape = self.box(
                x + 0.35, top + 1.4, inner, high - 1.6, column.points, size, gap=0.45
            )
            for p in shape.text_frame.paragraphs:
                bullet(p, size)

    def stats(self, slide):
        count = len(slide.stats)
        gap = 0.5
        wide = (INNER - gap * (count - 1)) / count
        # One size for all, so that no number looks more important by accident.
        longest = max((s.value for s in slide.stats), key=len)
        size = next(
            z for z in range(72, 19, -2) if lines_of(longest, z, wide) == 1 or z <= 20
        )
        small = min(fit([s.label], wide, 1.3, 20, 13) for s in slide.stats)
        for i, stat in enumerate(slide.stats):
            x = EDGE + i * (wide + gap)
            self.form("RECTANGLE", x, 2.35, wide, 0.06, "ACCENT_2")
            at = (x, 2.55, wide, 1.3)
            self.box(*at, [stat.value], size, "MIDDLE", colour="TEXT_2", bold=True)
            self.box(x, 3.9, wide, 1.35, [stat.label], small)
        below = [slide.text] * bool(slide.text) + slide.points
        if below:
            self.box(
                EDGE, 5.4, INNER, 1.3, below, fit(below, INNER, 1.3, 20, 12), gap=0.2
            )

    def chart(self, slide):
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
        from pptx.oxml.ns import qn
        from pptx.util import Inches, Pt

        c, beside = slide.chart, [slide.text] * bool(slide.text) + slide.points
        data = CategoryChartData()
        data.categories = [clean(x) for x in c.labels]
        for s in c.series:
            data.add_series(clean(s.name), s.values)
        kind = {
            "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE_MARKERS,
            "pie": XL_CHART_TYPE.DOUGHNUT,
        }[c.kind]
        wide = 7.9 if beside else INNER
        frame = self.page.shapes.add_chart(
            kind, *map(Inches, (EDGE, 1.95, wide, 4.8)), data
        )
        frame._element.nvGraphicFramePr.cNvPr.set("descr", clean(slide.heading))
        chart = frame.chart
        chart.has_title = False
        chart.font.size = Pt(14)
        self.colour(chart.font.color, "TEXT_1")
        chart.has_legend = len(c.series) > 1 or c.kind == "pie"
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
        plot = chart.plots[0]
        values = [v for s in c.series for v in s.values]
        shown = counter(c.unit, all(float(v).is_integer() for v in values))
        if c.kind == "pie" or len(c.labels) * len(c.series) <= 12:
            plot.has_data_labels = True
            labels = plot.data_labels
            labels.number_format, labels.number_format_is_linked = shown, False
            labels.show_value = True
            labels.font.size = Pt(14)
            if c.kind == "line":  # not on the line itself
                labels.position = XL_LABEL_POSITION.ABOVE
        slots = ["ACCENT_1", "ACCENT_2", "ACCENT_3", "ACCENT_4", "ACCENT_5", "ACCENT_6"]
        if c.kind == "pie":
            labels.font.bold = True
            for i in range(len(c.labels)):
                fill = plot.series[0].points[i].format.fill
                fill.solid()
                self.colour(fill.fore_color, slots[i])
                font = plot.series[0].points[i].data_label.font
                font.size, font.bold = Pt(14), True
                self.colour(font.color, "BACKGROUND_1" if i in (0, 2) else "TEXT_1")
            # A label with its own colour forgets the unit.
            for label in plot._element.iter(qn("c:dLbl")):
                own = deepcopy(labels._element.find(qn("c:numFmt")))
                label.find(qn("c:idx")).addnext(own)
        else:
            for series, slot in zip(plot.series, slots):
                paint = series.format.line if c.kind == "line" else series.format
                if c.kind == "line":
                    self.colour(paint.color, slot)
                    paint.width, series.smooth = Pt(3), False
                    series.marker.format.fill.solid()
                    self.colour(series.marker.format.fill.fore_color, slot)
                    self.colour(series.marker.format.line.color, slot)
                else:
                    paint.fill.solid()
                    self.colour(paint.fill.fore_color, slot)
            if c.kind == "bar":
                plot.gap_width, plot.overlap = 60, -5
            axis = chart.value_axis
            if c.kind == "bar" and min(values) >= 0:
                axis.minimum_scale = 0  # or small differences would look large
            steps = shown.replace(".0#", "") if max(values) - min(values) > 8 else shown
            axis.tick_labels.number_format = steps
            axis.tick_labels.number_format_is_linked = False
            axis.format.line.fill.background()
            self.colour(axis.major_gridlines.format.line.color, "BACKGROUND_2")
            self.colour(chart.category_axis.format.line.color, "ACCENT_6")
        if beside:
            x, width = EDGE + wide + 0.4, INNER - wide - 0.4
            size = fit(beside, width, 4.4, 20, 12, 0.5)
            self.box(x, 2.1, width, 4.5, beside, size, "MIDDLE", gap=0.5)

    def table(self, slide):
        from pptx.enum.text import MSO_ANCHOR
        from pptx.util import Inches

        rows, top = slide.table, 2.0
        if slide.text:
            size = fit([slide.text], INNER, 0.6, 18, 13)
            self.box(EDGE, top - 0.1, INNER, 0.6, [slide.text], size)
            top += 0.65
        count = len(rows[0])
        most = [max(len(r[i]) for r in rows) + 4 for i in range(count)]
        most = [max(m, sum(most) * 0.12) for m in most]
        wides = [INNER * m / sum(most) for m in most]
        room = 6.65 - top
        size = 18
        while size > 10:
            high = [
                max(lines_of(c, size, w - 0.3) for c, w in zip(r, wides))
                * size
                * 1.2
                / 72
                + 0.2
                for r in rows
            ]
            if sum(high) <= room:
                break
            size -= 1
        share = min(1.35, room / sum(high))
        frame = self.page.shapes.add_table(
            len(rows), count, *map(Inches, (EDGE, top, INNER, sum(high) * share))
        )
        table = frame.table
        for i, wide in enumerate(wides):
            table.columns[i].width = Inches(wide)
        for r, row in enumerate(rows):
            table.rows[r].height = Inches(high[r] * share)
            for i, text in enumerate(row):
                cell = table.cell(r, i)
                cell.margin_left = cell.margin_right = Inches(0.15)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                shade = (
                    "TEXT_2"
                    if not r
                    else "BACKGROUND_2" if r % 2 == 0 else "BACKGROUND_1"
                )
                self.colour(cell.fill.fore_color, shade)
                ink = "BACKGROUND_1" if not r else "TEXT_1"
                self.write(cell.text_frame, [text], size, ink, bold=not r)

    def quote(self, slide):
        self.page.background.fill.solid()
        self.colour(self.page.background.fill.fore_color, "BACKGROUND_2")
        said = slide.text.strip("\"'\u201c\u201d ")
        size = fit([said], INNER - 1.4, 3.3, 36, 18)
        self.box(EDGE, 1.75, 1.2, 1.4, ["\u201c"], 110, colour="ACCENT_2", bold=True)
        self.box(EDGE + 1.1, 2.2, INNER - 1.4, 3.6, [said], size, "MIDDLE")
        if slide.points:
            self.box(EDGE + 1.1, 6.0, INNER - 1.4, 0.6, slide.points[:1], 18)


def bullet(paragraph, size):
    """A bullet in the accent colour, with the text lined up after it."""
    from pptx.oxml import parse_xml
    from pptx.util import Pt

    at = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
    properties = paragraph._p.get_or_add_pPr()
    indent = int(Pt(size * 1.0))
    properties.set("marL", str(indent))
    properties.set("indent", str(-indent))
    for xml in (
        f'<a:buClr {at}><a:schemeClr val="accent2"/></a:buClr>',
        f'<a:buFont {at} typeface="Arial"/>',
        f'<a:buChar {at} char="&#8226;"/>',
    ):
        properties.append(parse_xml(xml))


def counter(unit: str, whole: bool) -> str:
    """How PowerPoint writes a number with its unit: ₹40, 40%, 40 lakh."""
    digits, unit = "#,##0" if whole else "#,##0.0#", unit.replace('"', "")
    if re.fullmatch(r"₹|\$|€|£|rs\.?|inr|usd", unit, re.I):
        return f'"{unit}{" " * (unit[-1].isalpha() or unit[-1] == ".")}"{digits}'
    return f'{digits}"{" " * unit[0].isalpha()}{unit}"' if unit else digits


def clean(text: str) -> str:
    return BAD.sub("", text)


def crop(photo: bytes, shape: float) -> bytes:
    """The middle of a picture in the wanted shape, small enough to send by mail."""
    from PIL import Image, ImageOps

    picture = ImageOps.exif_transpose(Image.open(io.BytesIO(photo))).convert("RGB")
    wide, high = picture.size
    if wide / high > shape:
        part = round(high * shape)
        left = (wide - part) // 2
        picture = picture.crop((left, 0, left + part, high))
    else:
        part = round(wide / shape)
        top = (high - part) // 2
        picture = picture.crop((0, top, wide, top + part))
    picture.thumbnail((1600, 1600))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=88)
    return out.getvalue()
