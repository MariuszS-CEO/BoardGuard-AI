"""Every report type builds from the same facts and renders to valid PowerPoint and PDF."""

import io
import zipfile

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from pptx import Presentation

from app.ai.engine import NarrativeEngine
from app.schemas import ReportDocument
from app.services.analytics import TenantData
from app.services.render_pdf import render_pdf
from app.services.render_pptx import render_pptx
from app.services.reports import SPECS, build_report


@pytest.mark.parametrize("report_type", list(SPECS))
def test_every_report_type_renders(data: TenantData, report_type: str) -> None:
    doc = build_report(data, report_type)
    assert doc.is_sample and "fictional sample organization" in doc.disclaimer
    assert "not an audit opinion" in doc.disclaimer
    assert doc.headline.text.startswith("Cybersecurity maturity improved significantly")
    # Round-trips through JSON, as stored in the reports table.
    doc = ReportDocument.model_validate(doc.model_dump(mode="json"))

    deck = Presentation(io.BytesIO(render_pptx(doc)))
    assert len(deck.slides) >= len(doc.sections) + 2
    props = deck.core_properties
    assert props.author == "BoardGuard AI / Brightpath Cloud (sample)"
    assert props.last_modified_by == "BoardGuard AI"
    text = " ".join(sh.text_frame.text for s in deck.slides for sh in s.shapes if sh.has_text_frame)
    assert doc.title in text and "SAMPLE DATA" in text

    pdf = render_pdf(doc)
    assert pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF")
    assert b"BoardGuard AI" in pdf


def test_board_report_content(data: TenantData) -> None:
    doc = build_report(data, "board_report")
    headings = [s.heading for s in doc.sections]
    assert headings[:3] == ["Headline indicators", "Executive summary", "Board Security Index trend"]
    assert "Decisions and support requested from the board" in headings
    kpis = {k.label: k.value for k in doc.sections[0].kpis}
    assert kpis["Board Security Index"] == "82.8"
    assert kpis["Residual risk exposure"] == "121"
    chart = next(s for s in doc.sections if s.kind == "chart")
    assert chart.series[0].values[-1] == 82.8
    narrative = doc.sections[1].statements
    assert all(st.citations for st in narrative)


def test_pptx_metadata_has_no_tool_defaults(data: TenantData) -> None:
    payload = render_pptx(build_report(data, "investor_report"))
    with zipfile.ZipFile(io.BytesIO(payload)) as z:
        core = z.read("docProps/core.xml").decode()
        app_xml = z.read("docProps/app.xml").decode()
        names = z.namelist()
        rels = z.read("_rels/.rels").decode()
    assert "python-pptx" not in core and "BoardGuard AI" in core
    assert "<Application>BoardGuard AI</Application>" in app_xml and "Microsoft" not in app_xml
    assert "docProps/thumbnail.jpeg" not in names and "thumbnail" not in rels
    assert Presentation(io.BytesIO(payload)).slides


def test_llm_polished_report_keeps_citations(data: TenantData) -> None:
    # The fake model echoes nothing useful, so every rewrite is rejected and local text is kept.
    engine = NarrativeEngine(FakeListChatModel(responses=["Invented 999% improvement."]), "fake")
    doc = build_report(data, "executive_summary", engine)
    assert doc.narrative_engine == "local-rules-v1"
    assert doc.headline.text.startswith("Cybersecurity maturity improved significantly")
