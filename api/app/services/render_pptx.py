"""PowerPoint automation: renders a ``ReportDocument`` as a 16:9 board deck with python-pptx.

Charts are native PowerPoint charts (editable by the presenter), tables paginate instead of
overflowing, and every narrative slide carries its evidence references in the footer area.
"""

import io
import re
import zipfile
from datetime import datetime
from typing import cast
from xml.sax.saxutils import escape

from pptx import Presentation
from pptx.chart.data import CategoryChartData, ChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.slide import Slide
from pptx.util import Emu, Inches, Length, Pt

from app.schemas import ReportDocument, Section, StatementOut
from app.services.render_pdf import axis_range

NAVY = RGBColor(0x0B, 0x1B, 0x33)
INK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x6B, 0x72, 0x80)
LINE = RGBColor(0xE5, 0xE7, 0xEB)
PANEL = RGBColor(0xF5, 0xF7, 0xFB)
ACCENT = RGBColor(0x4F, 0x46, 0xE5)
TEAL = RGBColor(0x14, 0xB8, 0xA6)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TONES = {"good": RGBColor(0x05, 0x96, 0x69), "bad": RGBColor(0xDC, 0x26, 0x26), "neutral": MUTED}
PRIORITY = {
    "P1": RGBColor(0xDC, 0x26, 0x26),
    "P2": RGBColor(0xD9, 0x77, 0x06),
    "P3": RGBColor(0x25, 0x63, 0xEB),
}
SERIES_COLORS = [ACCENT, TEAL, RGBColor(0xF5, 0x9E, 0x0B), RGBColor(0x64, 0x74, 0x8B)]

W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.6)
BODY_TOP = Inches(1.75)
BODY_W = W - 2 * MARGIN
TABLE_ROWS_PER_SLIDE = 7
RECS_PER_SLIDE = 4


def E(value: float) -> Length:
    """python-pptx wants integer EMU lengths; layout math here is done in floats."""
    return Emu(int(value))


def _text(
    slide: Slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    size: float,
    *,
    color: RGBColor = INK,
    bold: bool = False,
    italic: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
) -> None:
    box = slide.shapes.add_textbox(E(x), E(y), E(w), E(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    run.font.name = "Calibri"


def _rect(
    slide: Slide, x: float, y: float, w: float, h: float, fill: RGBColor, *, rounded: bool = False
) -> None:
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE, E(x), E(y), E(w), E(h)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    shape.shadow.inherit = False
    if rounded:
        shape.adjustments[0] = 0.08


class DeckBuilder:
    def __init__(self, doc: ReportDocument) -> None:
        self.doc = doc
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = W, H
        self.blank = self.prs.slide_layouts[6]
        self.page = 0

    # ------------------------------------------------------------------ frame
    def _slide(self, heading: str, subheading: str = "") -> Slide:
        slide = self.prs.slides.add_slide(self.blank)
        self.page += 1
        _rect(slide, 0, 0, W, Inches(0.12), NAVY)
        _rect(slide, 0, Inches(0.12), Inches(2.2), Inches(0.05), TEAL)
        _text(
            slide,
            MARGIN,
            Inches(0.35),
            BODY_W,
            Inches(0.3),
            self.doc.title.upper(),
            10,
            color=ACCENT,
            bold=True,
        )
        _text(slide, MARGIN, Inches(0.62), BODY_W, Inches(0.6), heading, 26, color=NAVY, bold=True)
        if subheading:
            _text(slide, MARGIN, Inches(1.2), BODY_W, Inches(0.4), subheading, 13, color=MUTED)
        _rect(slide, MARGIN, Inches(6.95), BODY_W, Emu(9525), LINE)
        footer = f"{self.doc.tenant_name}  ·  {self.doc.period_label}  ·  Internal management metrics, not an audit opinion"
        _text(slide, MARGIN, Inches(7.0), Inches(10), Inches(0.3), footer, 9, color=MUTED)
        _text(
            slide,
            W - MARGIN - Inches(2.5),
            Inches(7.0),
            Inches(2.5),
            Inches(0.3),
            f"BoardGuard AI  |  {self.page}",
            9,
            color=MUTED,
            align=PP_ALIGN.RIGHT,
        )
        return slide

    def _sources(self, slide: Slide, statements: list[StatementOut]) -> None:
        refs = list(dict.fromkeys(c.ref for s in statements for c in s.citations))
        if refs:
            shown = ", ".join(refs[:14]) + (f" and {len(refs) - 14} more" if len(refs) > 14 else "")
            _text(
                slide,
                MARGIN,
                Inches(6.55),
                BODY_W,
                Inches(0.35),
                f"Evidence: {shown}",
                9,
                color=MUTED,
                italic=True,
            )

    # ------------------------------------------------------------------ slides
    def cover(self) -> None:
        d = self.doc
        slide = self.prs.slides.add_slide(self.blank)
        self.page += 1
        _rect(slide, 0, 0, W, H, NAVY)
        _rect(slide, MARGIN, Inches(1.05), Inches(0.9), Inches(0.08), TEAL)
        _text(slide, MARGIN, Inches(0.55), Inches(6), Inches(0.4), "BOARDGUARD AI", 13, color=TEAL, bold=True)
        _text(slide, MARGIN, Inches(1.45), Inches(11), Inches(1.0), d.title, 44, color=WHITE, bold=True)
        _text(
            slide,
            MARGIN,
            Inches(2.45),
            Inches(11),
            Inches(0.5),
            d.subtitle,
            20,
            color=RGBColor(0xC7, 0xD2, 0xFE),
        )
        _text(
            slide,
            MARGIN,
            Inches(3.0),
            Inches(11),
            Inches(0.4),
            f"Prepared for: {d.audience}",
            14,
            color=RGBColor(0x94, 0xA3, 0xB8),
        )
        _rect(slide, MARGIN, Inches(3.85), BODY_W, Inches(1.55), RGBColor(0x13, 0x2A, 0x4D), rounded=True)
        _text(
            slide,
            MARGIN + Inches(0.35),
            Inches(3.98),
            BODY_W - Inches(0.7),
            Inches(0.3),
            "HEADLINE",
            10,
            color=TEAL,
            bold=True,
        )
        _text(
            slide,
            MARGIN + Inches(0.35),
            Inches(4.3),
            BODY_W - Inches(0.7),
            Inches(1.0),
            d.headline.text,
            20,
            color=WHITE,
        )
        generated = d.generated_at.strftime("%d %B %Y")
        _text(
            slide,
            MARGIN,
            Inches(6.35),
            Inches(8),
            Inches(0.35),
            f"Generated {generated} from data as of {d.as_of:%d %B %Y}  ·  Narrative engine: {d.narrative_engine}",
            11,
            color=RGBColor(0x94, 0xA3, 0xB8),
        )
        if d.is_sample:
            _rect(
                slide,
                W - MARGIN - Inches(4.1),
                Inches(6.3),
                Inches(4.1),
                Inches(0.45),
                RGBColor(0xF5, 0x9E, 0x0B),
                rounded=True,
            )
            _text(
                slide,
                W - MARGIN - Inches(4.1),
                Inches(6.3),
                Inches(4.1),
                Inches(0.45),
                "SAMPLE DATA · FICTIONAL ORGANIZATION",
                11,
                color=NAVY,
                bold=True,
                align=PP_ALIGN.CENTER,
                anchor=MSO_ANCHOR.MIDDLE,
            )

    def kpis(self, s: Section) -> None:
        slide = self._slide(s.heading, s.subheading)
        n = max(len(s.kpis), 1)
        gap = Inches(0.25)
        cw = int((BODY_W - gap * (n - 1)) / n)
        top, ch = Inches(2.1), Inches(2.4)
        for i, k in enumerate(s.kpis):
            x = MARGIN + i * (cw + gap)
            _rect(slide, x, top, cw, ch, PANEL, rounded=True)
            _rect(slide, x, top, cw, Inches(0.07), TONES[k.tone] if k.tone != "neutral" else ACCENT)
            _text(
                slide,
                x + Inches(0.2),
                top + Inches(0.3),
                cw - Inches(0.4),
                Inches(0.6),
                k.label,
                13,
                color=MUTED,
            )
            _text(
                slide,
                x + Inches(0.2),
                top + Inches(0.85),
                cw - Inches(0.4),
                Inches(0.8),
                k.value,
                34,
                color=NAVY,
                bold=True,
            )
            _text(
                slide,
                x + Inches(0.2),
                top + Inches(1.7),
                cw - Inches(0.4),
                Inches(0.6),
                k.caption,
                12,
                color=TONES[k.tone],
                bold=k.tone != "neutral",
            )
        _text(
            slide,
            MARGIN,
            Inches(4.9),
            BODY_W,
            Inches(1.3),
            self.doc.headline.text,
            18,
            color=INK,
            italic=True,
        )

    def statements(self, s: Section) -> None:
        slide = self._slide(s.heading, s.subheading)
        items = s.statements
        size = 18 if len(items) <= 3 else 16 if len(items) <= 5 else 14
        box = slide.shapes.add_textbox(E(MARGIN), E(BODY_TOP), E(BODY_W), Inches(4.7))
        tf = box.text_frame
        tf.word_wrap = True
        for i, st in enumerate(items):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(12)
            if s.kind == "bullets":
                marker = p.add_run()
                marker.text = "■  "
                marker.font.size = Pt(size - 4)
                marker.font.color.rgb = TEAL
            run = p.add_run()
            run.text = st.text
            run.font.size = Pt(size)
            run.font.color.rgb = INK
            run.font.bold = s.kind == "narrative" and i == 0
        if not items:
            _text(
                slide,
                MARGIN,
                BODY_TOP,
                BODY_W,
                Inches(0.5),
                "Nothing to report for this period.",
                16,
                color=MUTED,
            )
        self._sources(slide, items)

    def table(self, s: Section) -> None:
        rows = s.rows or [["No records for this period."] + [""] * (len(s.columns) - 1)]
        chunks = [rows[i : i + TABLE_ROWS_PER_SLIDE] for i in range(0, len(rows), TABLE_ROWS_PER_SLIDE)]
        lengths = [max([len(s.columns[c])] + [len(r[c]) for r in rows]) for c in range(len(s.columns))]
        weights = [min(max(n, 6), 60) for n in lengths]
        for idx, chunk in enumerate(chunks):
            heading = s.heading + (" (continued)" if idx else "")
            slide = self._slide(heading, s.subheading)
            top: float = BODY_TOP
            if s.statements and idx == 0:
                box = slide.shapes.add_textbox(E(MARGIN), E(BODY_TOP), E(BODY_W), Inches(1.3))
                box.text_frame.word_wrap = True
                for i, st in enumerate(s.statements):
                    p = box.text_frame.paragraphs[0] if i == 0 else box.text_frame.add_paragraph()
                    p.space_after = Pt(6)
                    marker = p.add_run()
                    marker.text = "■  "
                    marker.font.size = Pt(11)
                    marker.font.color.rgb = TEAL
                    run = p.add_run()
                    run.text = st.text
                    run.font.size = Pt(14)
                    run.font.color.rgb = INK
                self._sources(slide, s.statements)
                top = BODY_TOP + Inches(0.62) * len(s.statements) + Inches(0.25)
            shape = slide.shapes.add_table(
                len(chunk) + 1, len(s.columns), E(MARGIN), E(top), E(BODY_W), Inches(0.4)
            )
            table = shape.table
            for c, wgt in enumerate(weights):
                table.columns[c].width = E(BODY_W * wgt / sum(weights))
            size = 11 if len(s.columns) <= 6 else 10
            for c, name in enumerate(s.columns):
                cell = table.cell(0, c)
                cell.fill.solid()
                cell.fill.fore_color.rgb = NAVY
                self._cell(cell, name, size, WHITE, bold=True)
            for r, row in enumerate(chunk, start=1):
                for c, value in enumerate(row):
                    cell = table.cell(r, c)
                    cell.fill.solid()
                    cell.fill.fore_color.rgb = PANEL if r % 2 == 0 else WHITE
                    color = INK
                    if value in ("Above", "Not ready", "Yes") or "overdue" in value.lower():
                        color = TONES["bad"]
                    elif value in ("Audit ready", "On target", "Within", "Improved"):
                        color = TONES["good"]
                    self._cell(cell, value, size, color, bold=c == 0)

    @staticmethod
    def _cell(cell: object, value: str, size: float, color: RGBColor, *, bold: bool = False) -> None:
        tf = cell.text_frame  # type: ignore[attr-defined]
        tf.word_wrap = True
        cell.margin_left = cell.margin_right = Inches(0.08)  # type: ignore[attr-defined]
        cell.margin_top = cell.margin_bottom = Inches(0.04)  # type: ignore[attr-defined]
        p = tf.paragraphs[0]
        p.text = ""
        run = p.add_run()
        run.text = value
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color

    def chart(self, s: Section) -> None:
        slide = self._slide(s.heading, s.subheading)
        data = CategoryChartData()
        data.categories = s.categories
        for series in s.series:
            data.add_series(series.name, series.values)
        kind = XL_CHART_TYPE.LINE_MARKERS if s.chart_type == "line" else XL_CHART_TYPE.COLUMN_CLUSTERED
        frame = slide.shapes.add_chart(
            kind, E(MARGIN), E(BODY_TOP), E(BODY_W), Inches(4.9), cast(ChartData, data)
        )
        chart = frame.chart  # type: ignore[attr-defined]
        chart.font.size = Pt(12)
        chart.font.color.rgb = INK
        chart.has_title = False
        chart.has_legend = len(s.series) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.TOP
            chart.legend.include_in_layout = False
        values = [v for ser in s.series for v in ser.values]
        low, high = axis_range(values, s.chart_type == "line")
        chart.value_axis.minimum_scale, chart.value_axis.maximum_scale = low, high
        chart.value_axis.tick_labels.number_format = "0"
        chart.value_axis.tick_labels.number_format_is_linked = False
        chart.value_axis.has_major_gridlines = True
        chart.value_axis.major_gridlines.format.line.color.rgb = LINE
        chart.value_axis.format.line.fill.background()
        chart.category_axis.format.line.color.rgb = LINE
        plot = chart.plots[0]
        plot.has_data_labels = True
        labels = plot.data_labels
        labels.font.size = Pt(11)
        labels.font.color.rgb = MUTED
        labels.number_format = "0.0" if any(v % 1 for ser in s.series for v in ser.values) else "0"
        labels.number_format_is_linked = False
        if s.chart_type == "bar":
            plot.gap_width = 80
        for i, series in enumerate(chart.series):
            color = SERIES_COLORS[i % len(SERIES_COLORS)]
            if s.chart_type == "line":
                series.format.line.color.rgb = color
                series.format.line.width = Pt(3)
                series.smooth = False
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb = color
            else:
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = color

    def recommendations(self, s: Section) -> None:
        recs = s.recommendations
        chunks = [recs[i : i + RECS_PER_SLIDE] for i in range(0, len(recs), RECS_PER_SLIDE)] or [[]]
        for idx, chunk in enumerate(chunks):
            slide = self._slide(s.heading + (" (continued)" if idx else ""), s.subheading)
            y: float = BODY_TOP
            row_h = Inches(1.15)
            for r in chunk:
                _rect(slide, MARGIN, y, BODY_W, row_h - Inches(0.12), PANEL, rounded=True)
                _rect(
                    slide,
                    MARGIN + Inches(0.2),
                    y + Inches(0.3),
                    Inches(0.6),
                    Inches(0.38),
                    PRIORITY.get(r.priority, MUTED),
                    rounded=True,
                )
                _text(
                    slide,
                    MARGIN + Inches(0.2),
                    y + Inches(0.3),
                    Inches(0.6),
                    Inches(0.38),
                    r.priority,
                    12,
                    color=WHITE,
                    bold=True,
                    align=PP_ALIGN.CENTER,
                    anchor=MSO_ANCHOR.MIDDLE,
                )
                _text(
                    slide,
                    MARGIN + Inches(1.0),
                    y + Inches(0.1),
                    Inches(8.2),
                    Inches(0.4),
                    r.title,
                    15,
                    color=NAVY,
                    bold=True,
                )
                _text(
                    slide,
                    MARGIN + Inches(1.0),
                    y + Inches(0.48),
                    Inches(8.2),
                    Inches(0.55),
                    r.rationale,
                    11,
                    color=INK,
                )
                _text(
                    slide,
                    MARGIN + Inches(9.4),
                    y + Inches(0.12),
                    Inches(2.6),
                    Inches(0.35),
                    r.owner,
                    11,
                    color=INK,
                    bold=True,
                )
                _text(
                    slide,
                    MARGIN + Inches(9.4),
                    y + Inches(0.45),
                    Inches(2.6),
                    Inches(0.35),
                    r.horizon,
                    11,
                    color=MUTED,
                )
                refs = ", ".join(c.ref for c in r.citations[:4])
                _text(
                    slide,
                    MARGIN + Inches(9.4),
                    y + Inches(0.72),
                    Inches(2.6),
                    Inches(0.3),
                    refs,
                    9,
                    color=MUTED,
                    italic=True,
                )
                y += row_h

    def closing(self) -> None:
        d = self.doc
        slide = self._slide("Basis of preparation")
        _text(slide, MARGIN, BODY_TOP, BODY_W, Inches(1.6), d.disclaimer, 14, color=INK)
        refs: dict[str, str] = {}
        for sec in d.sections:
            for st in sec.statements:
                for c in st.citations:
                    refs.setdefault(c.ref, c.label)
            for rec in sec.recommendations:
                for c in rec.citations:
                    refs.setdefault(c.ref, c.label)
        for c in d.headline.citations:
            refs.setdefault(c.ref, c.label)
        _text(
            slide,
            MARGIN,
            Inches(3.3),
            BODY_W,
            Inches(0.35),
            "EVIDENCE REFERENCED IN THIS REPORT",
            10,
            color=ACCENT,
            bold=True,
        )
        items = sorted(refs.items())[:24]
        col_w = int(BODY_W / 2)
        for i, (ref, label) in enumerate(items):
            x = MARGIN + (i // 12) * col_w
            y = E(Inches(3.7) + (i % 12) * Inches(0.25))
            _text(slide, x, y, col_w, Inches(0.25), f"{ref}  {label}"[:95], 9, color=MUTED)

    def build(self) -> bytes:
        self.cover()
        for s in self.doc.sections:
            {
                "kpis": self.kpis,
                "narrative": self.statements,
                "bullets": self.statements,
                "table": self.table,
                "chart": self.chart,
                "recommendations": self.recommendations,
            }[s.kind](s)
        self.closing()
        props = self.prs.core_properties
        props.title = f"{self.doc.title}: {self.doc.subtitle}"
        props.subject = f"{self.doc.title} for {self.doc.period_label}"
        props.author = f"BoardGuard AI / {self.doc.tenant_name}"
        props.last_modified_by = "BoardGuard AI"
        props.keywords = f"BoardGuard AI; {self.doc.report_type}; {self.doc.period}"
        props.comments = (
            "Internal management metrics. Not an audit opinion, legal advice or investment advice."
        )
        props.category = "Board reporting"
        stamp = datetime.combine(self.doc.as_of, datetime.min.time())
        props.created = props.modified = stamp
        props.revision = 1
        buf = io.BytesIO()
        self.prs.save(buf)
        return _finalize(buf.getvalue(), len(self.prs.slides))


APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    "<Application>BoardGuard AI</Application><PresentationFormat>Widescreen</PresentationFormat>"
    "<Slides>{slides}</Slides><Company>{company}</Company><AppVersion>1.0000</AppVersion></Properties>"
)


def _finalize(payload: bytes, slides: int, company: str = "BoardGuard AI") -> bytes:
    """Replace the template's extended properties and drop its placeholder thumbnail."""
    src = zipfile.ZipFile(io.BytesIO(payload))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            if item.filename == "docProps/thumbnail.jpeg":
                continue
            data = src.read(item.filename)
            if item.filename == "docProps/app.xml":
                data = APP_XML.format(slides=slides, company=escape(company)).encode()
            elif item.filename == "_rels/.rels":
                data = re.sub(rb"<Relationship[^>]*thumbnail\.jpeg\"/>", b"", data)
            dst.writestr(item, data)
    return out.getvalue()


def render_pptx(doc: ReportDocument) -> bytes:
    return DeckBuilder(doc).build()
