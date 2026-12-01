"""PDF generation: renders a ``ReportDocument`` as a print-ready US Letter report with ReportLab.

Same content and order as the PowerPoint deck: cover with headline, KPI tiles, narrative with
evidence references, tables, vector charts and prioritized recommendations.
"""

import io
import math
from typing import Any
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.charts.legends import Legend
from reportlab.graphics.charts.linecharts import HorizontalLineChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas import ReportDocument, Section

NAVY = colors.HexColor("#0B1B33")
INK = colors.HexColor("#1F2937")
MUTED = colors.HexColor("#6B7280")
LINE = colors.HexColor("#E5E7EB")
PANEL = colors.HexColor("#F5F7FB")
ACCENT = colors.HexColor("#4F46E5")
TEAL = colors.HexColor("#14B8A6")
AMBER = colors.HexColor("#F59E0B")
TONES = {"good": colors.HexColor("#059669"), "bad": colors.HexColor("#DC2626"), "neutral": MUTED}
PRIORITY = {
    "P1": colors.HexColor("#DC2626"),
    "P2": colors.HexColor("#D97706"),
    "P3": colors.HexColor("#2563EB"),
}
SERIES = [ACCENT, TEAL, AMBER, colors.HexColor("#64748B")]

PAGE_W, PAGE_H = LETTER
MARGIN = 0.7 * inch
BODY_W = PAGE_W - 2 * MARGIN


def _style(
    name: str,
    size: float,
    color: Any = INK,
    *,
    bold: bool = False,
    leading: float | None = None,
    space_after: float = 0,
    italic: bool = False,
) -> ParagraphStyle:
    font = (
        "Helvetica-BoldOblique"
        if bold and italic
        else "Helvetica-Bold"
        if bold
        else "Helvetica-Oblique"
        if italic
        else "Helvetica"
    )
    return ParagraphStyle(
        name,
        fontName=font,
        fontSize=size,
        leading=leading or size * 1.3,
        textColor=color,
        spaceAfter=space_after,
        alignment=TA_LEFT,
    )


S = {
    "eyebrow": _style("eyebrow", 8.5, ACCENT, bold=True),
    "h1": _style("h1", 17, NAVY, bold=True, space_after=2),
    "sub": _style("sub", 9.5, MUTED, space_after=8),
    "body": _style("body", 10.5, INK, leading=15, space_after=3),
    "lead": _style("lead", 11.5, NAVY, bold=True, leading=16, space_after=3),
    "src": _style("src", 7.5, MUTED, italic=True, space_after=7),
    "cell": _style("cell", 8, INK, leading=10),
    "cellb": _style("cellb", 8, INK, bold=True, leading=10),
    "head": _style("head", 8, colors.white, bold=True, leading=10),
    "kpil": _style("kpil", 8, MUTED, leading=10),
    "kpiv": _style("kpiv", 18, NAVY, bold=True, leading=22),
    "rec": _style("rec", 10, NAVY, bold=True, leading=13),
    "small": _style("small", 8.5, INK, leading=11),
}


def _p(text: str, style: str) -> Paragraph:
    return Paragraph(escape(text), S[style])


class _Cover(Flowable):
    def __init__(self, doc: ReportDocument) -> None:
        super().__init__()
        self.doc = doc
        self.width, self.height = PAGE_W, PAGE_H

    def wrap(self, *_: Any) -> tuple[float, float]:
        return 0, 0

    def draw(self) -> None:
        c, d = self.canv, self.doc
        c.saveState()
        c.translate(-MARGIN, -(PAGE_H - MARGIN))
        c.setFillColor(NAVY)
        c.rect(0, 0, PAGE_W, PAGE_H, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.rect(MARGIN, PAGE_H - 1.55 * inch, 0.8 * inch, 4, stroke=0, fill=1)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(MARGIN, PAGE_H - 1.25 * inch, "BOARDGUARD AI")
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 30)
        y = PAGE_H - 2.5 * inch
        for line in _wrap(d.title, 28):
            c.drawString(MARGIN, y, line)
            y -= 36
        c.setFillColor(colors.HexColor("#C7D2FE"))
        c.setFont("Helvetica", 15)
        c.drawString(MARGIN, y - 4, d.subtitle)
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.setFont("Helvetica", 11)
        c.drawString(MARGIN, y - 26, f"Prepared for: {d.audience}")
        box_y = PAGE_H / 2 - 1.6 * inch
        c.setFillColor(colors.HexColor("#132A4D"))
        c.roundRect(MARGIN, box_y, BODY_W, 1.7 * inch, 8, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(MARGIN + 18, box_y + 1.7 * inch - 22, "HEADLINE")
        c.setFillColor(colors.white)
        c.setFont("Helvetica", 15)
        ty = box_y + 1.7 * inch - 46
        for line in _wrap(d.headline.text, 62):
            c.drawString(MARGIN + 18, ty, line)
            ty -= 20
        c.setFillColor(colors.HexColor("#94A3B8"))
        c.setFont("Helvetica", 9)
        c.drawString(
            MARGIN, 1.15 * inch, f"Generated {d.generated_at:%d %B %Y} from data as of {d.as_of:%d %B %Y}"
        )
        c.drawString(MARGIN, 0.95 * inch, f"Narrative engine: {d.narrative_engine}")
        if d.is_sample:
            c.setFillColor(AMBER)
            c.roundRect(
                PAGE_W - MARGIN - 3.2 * inch, 0.9 * inch, 3.2 * inch, 0.38 * inch, 6, stroke=0, fill=1
            )
            c.setFillColor(NAVY)
            c.setFont("Helvetica-Bold", 9)
            c.drawCentredString(
                PAGE_W - MARGIN - 1.6 * inch, 1.03 * inch, "SAMPLE DATA · FICTIONAL ORGANIZATION"
            )
        c.restoreState()


def _wrap(text: str, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for w in words:
        if len(line) + len(w) + 1 > width and line:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    return [*lines, line] if line else lines


def _kpis(s: Section) -> Table:
    n = max(len(s.kpis), 1)
    cells = [
        [
            [
                _p(k.label, "kpil"),
                Spacer(1, 3),
                _p(k.value, "kpiv"),
                Spacer(1, 2),
                Paragraph(
                    escape(k.caption),
                    _style(f"cap{i}", 8, TONES[k.tone], bold=k.tone != "neutral", leading=10),
                ),
            ]
            for i, k in enumerate(s.kpis)
        ]
    ]
    t = Table(cells, colWidths=[BODY_W / n] * n)
    style = [
        ("BACKGROUND", (0, 0), (-1, -1), PANEL),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBEFORE", (1, 0), (-1, -1), 4, colors.white),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
    ]
    for i, k in enumerate(s.kpis):
        style.append(("LINEABOVE", (i, 0), (i, 0), 2.5, TONES[k.tone] if k.tone != "neutral" else ACCENT))
    t.setStyle(TableStyle(style))
    return t


def _table(s: Section) -> Table:
    rows = s.rows or [["No records for this period."] + [""] * (len(s.columns) - 1)]
    lengths = [max([len(s.columns[c])] + [len(r[c]) for r in rows]) for c in range(len(s.columns))]
    weights = [min(max(n, 9), 55) for n in lengths]
    widths = [BODY_W * w / sum(weights) for w in weights]
    data: list[list[Any]] = [[_p(c, "head") for c in s.columns]]
    for row in rows:
        out = []
        for c, value in enumerate(row):
            color = INK
            if value in ("Above", "Not ready", "Yes") or "overdue" in value.lower():
                color = TONES["bad"]
            elif value in ("Audit ready", "On target", "Within", "Improved"):
                color = TONES["good"]
            out.append(Paragraph(escape(value), _style("c", 8, color, bold=c == 0, leading=10)))
        data.append(out)
    t = Table(data, colWidths=widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PANEL]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def _chart(s: Section) -> Drawing:
    width, height = BODY_W, 2.9 * inch
    d = Drawing(width, height)
    chart: Any = HorizontalLineChart() if s.chart_type == "line" else VerticalBarChart()
    chart.x, chart.y = 40, 34
    chart.width, chart.height = width - 60, height - 70
    chart.data = [tuple(ser.values) for ser in s.series]
    chart.categoryAxis.categoryNames = [c if len(c) < 18 else c[:16] + "." for c in s.categories]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 7.5
    chart.categoryAxis.strokeColor = LINE
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 7.5
    chart.valueAxis.strokeColor = LINE
    chart.valueAxis.visibleGrid = True
    chart.valueAxis.gridStrokeColor = LINE
    values = [v for ser in s.series for v in ser.values]
    low, high = axis_range(values, s.chart_type == "line")
    chart.valueAxis.valueMin, chart.valueAxis.valueMax = low, high
    decimal = any(v % 1 for v in values)
    fmt = "%.1f" if decimal else "%.0f"
    if s.chart_type == "line":
        chart.lineLabelFormat = fmt
        chart.lineLabels.fontName = "Helvetica"
        chart.lineLabels.fontSize = 7
        chart.lineLabels.fillColor = MUTED
        chart.lineLabels.dy = 6
        for i in range(len(s.series)):
            chart.lines[i].strokeColor = SERIES[i % len(SERIES)]
            chart.lines[i].strokeWidth = 2.2
        chart.joinedLines = 1
    else:
        chart.barLabelFormat = fmt
        chart.barLabels.fontName = "Helvetica"
        chart.barLabels.fontSize = 7
        chart.barLabels.fillColor = MUTED
        chart.barLabels.nudge = 7
        chart.groupSpacing = 8
        for i in range(len(s.series)):
            chart.bars[i].fillColor = SERIES[i % len(SERIES)]
            chart.bars[i].strokeColor = None
    d.add(chart)
    if len(s.series) > 1:
        legend = Legend()
        legend.x, legend.y = 44, height - 8
        legend.fontName, legend.fontSize = "Helvetica", 8
        legend.alignment = "right"
        legend.columnMaximum = 1
        legend.deltax = 150
        legend.colorNamePairs = [(SERIES[i % len(SERIES)], ser.name) for i, ser in enumerate(s.series)]
        d.add(legend)
    return d


def _nice_step(raw: float) -> float:
    exp = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    f = raw / exp
    return (1 if f <= 1 else 2 if f <= 2 else 2.5 if f <= 2.5 else 5 if f <= 5 else 10) * exp


def axis_range(values: list[float], tight: bool) -> tuple[float, float]:
    """Line charts zoom to the data (trend shape matters); bar charts start at zero. Same rules as the web UI."""
    high = max([*values, 1.0])
    low = min(values) if values else 0.0
    span = max(high - low, high * 0.05, 0.1)
    lo_raw, hi_raw = (low - span * 0.6, high + span * 0.25) if tight else (0.0, high * 1.15)
    step = _nice_step((hi_raw - lo_raw) / 4)
    return max(0.0, math.floor(lo_raw / step) * step), math.ceil(hi_raw / step) * step


def _recs(s: Section) -> Table:
    data: list[list[Any]] = [[_p(h, "head") for h in ("", "Recommendation", "Owner and horizon")]]
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    for i, r in enumerate(s.recommendations, start=1):
        refs = ", ".join(c.ref for c in r.citations[:5])
        data.append(
            [
                Paragraph(f"<b>{r.priority}</b>", _style("pr", 9, colors.white, bold=True)),
                [_p(r.title, "rec"), Spacer(1, 2), _p(r.rationale, "small"), _p(f"Evidence: {refs}", "src")],
                [_p(r.owner, "cellb"), _p(r.horizon, "cell")],
            ]
        )
        style.append(("BACKGROUND", (0, i), (0, i), PRIORITY.get(r.priority, MUTED)))
    t = Table(data, colWidths=[0.45 * inch, BODY_W - 2.25 * inch, 1.8 * inch], repeatRows=1)
    t.setStyle(TableStyle(style))
    return t


def render_pdf(doc: ReportDocument) -> bytes:
    buf = io.BytesIO()

    def frame_page(canvas: Any, _doc: Any) -> None:
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, PAGE_H - 6, PAGE_W, 6, stroke=0, fill=1)
        canvas.setFillColor(TEAL)
        canvas.rect(0, PAGE_H - 8.5, 1.6 * inch, 2.5, stroke=0, fill=1)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(ACCENT)
        canvas.drawString(MARGIN, PAGE_H - 0.42 * inch, doc.title.upper())
        canvas.setStrokeColor(LINE)
        canvas.line(MARGIN, 0.6 * inch, PAGE_W - MARGIN, 0.6 * inch)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(
            MARGIN,
            0.42 * inch,
            f"{doc.tenant_name}  ·  {doc.period_label}  ·  Internal management metrics, not an audit opinion",
        )
        canvas.drawRightString(PAGE_W - MARGIN, 0.42 * inch, f"BoardGuard AI  |  {canvas.getPageNumber()}")
        canvas.restoreState()

    template = BaseDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=0.75 * inch,
        bottomMargin=0.85 * inch,
        title=f"{doc.title}: {doc.subtitle}",
        author=f"BoardGuard AI / {doc.tenant_name}",
        subject=f"{doc.title} for {doc.period_label}",
        creator="BoardGuard AI",
        producer="BoardGuard AI report engine",
        keywords=f"BoardGuard AI, {doc.report_type}, {doc.period}",
        lang="en-US",
    )
    frame = Frame(MARGIN, 0.85 * inch, BODY_W, PAGE_H - 1.6 * inch, id="body", showBoundary=0)
    template.addPageTemplates(
        [PageTemplate(id="cover", frames=[frame]), PageTemplate(id="body", frames=[frame], onPage=frame_page)]
    )
    story: list[Any] = [_Cover(doc), NextPageTemplate("body"), PageBreak()]
    for s in doc.sections:
        block: list[Any] = [_p(s.heading, "h1")]
        if s.subheading:
            block.append(_p(s.subheading, "sub"))
        else:
            block.append(Spacer(1, 6))
        if s.kind == "kpis":
            block += [_kpis(s), Spacer(1, 10), _p(doc.headline.text, "lead")]
        elif s.kind in ("narrative", "bullets"):
            for i, st in enumerate(s.statements):
                text = ("•  " if s.kind == "bullets" else "") + st.text
                block.append(_p(text, "lead" if s.kind == "narrative" and i == 0 else "body"))
                refs = ", ".join(dict.fromkeys(c.ref for c in st.citations))
                if refs:
                    block.append(_p(f"Evidence: {refs}", "src"))
        elif s.kind == "table":
            for st in s.statements:
                block.append(_p("•  " + st.text, "body"))
                refs = ", ".join(dict.fromkeys(c.ref for c in st.citations))
                if refs:
                    block.append(_p(f"Evidence: {refs}", "src"))
            block.append(_table(s))
        elif s.kind == "chart":
            block.append(_chart(s))
        elif s.kind == "recommendations":
            block.append(_recs(s))
        story += [KeepTogether(block[:3]), *block[3:], Spacer(1, 18)]
    story += [_p("Basis of preparation", "h1"), Spacer(1, 4), _p(doc.disclaimer, "body")]
    template.build(story)
    return buf.getvalue()
