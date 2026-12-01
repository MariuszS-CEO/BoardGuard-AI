"""Analytics, the local narrative engine, the Board Assistant and the optional LangChain path."""

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

from app.ai import assistant, narrative
from app.ai.engine import LOCAL_ENGINE, NarrativeEngine, is_grounded
from app.services.analytics import (
    TenantData,
    audit_readiness,
    incident_summary,
    quarter_end,
    quarters_back,
    risk_trend,
    security_index,
    vendor_exposure,
)
from app.services.recommendations import recommendations

HEADLINE = (
    "Cybersecurity maturity improved significantly through accelerated vulnerability remediation "
    "and stronger vendor governance practices."
)


def test_quarter_helpers() -> None:
    assert quarters_back("2026-Q1", 3) == ["2025-Q3", "2025-Q4", "2026-Q1"]
    assert quarter_end("2026-Q4").isoformat() == "2026-12-31"
    assert quarter_end("2026-Q1").isoformat() == "2026-03-31"


def test_board_security_index(data: TenantData) -> None:
    assert data.periods == ["2025-Q3", "2025-Q4", "2026-Q1", "2026-Q2", "2026-Q3", "2026-Q4"]
    assert security_index(data).score == 82.8
    assert security_index(data, data.prior).score == 76.7
    assert security_index(data, data.periods[0]).score == 62.7
    assert security_index(data).dimensions["third_party"] == 87.5


def test_headline_matches_reference_sentence(data: TenantData) -> None:
    head = narrative.maturity_headline(data)
    assert head.text == HEADLINE
    refs = {c.ref for c in head.citations}
    assert {"patch_sla_pct@2026-Q4", "vendors_assessed_pct@2026-Q4", "maturity_score@2026-Q4"} <= refs


def test_headline_reports_decline(data: TenantData) -> None:
    for key in ("patch_sla_pct", "mfa_coverage_pct", "vendors_assessed_pct"):
        data.series[key][data.current] = data.series[key][data.prior] - 20
    text = narrative.maturity_headline(data).text
    assert text.startswith("Cybersecurity maturity declined significantly as a result of")
    assert "slower vulnerability remediation" in text


def test_risk_trend_and_statements(data: TenantData) -> None:
    t = risk_trend(data)
    assert (t.first, t.prior, t.current) == (182, 135, 121)
    assert t.qoq_pct == -10.4
    assert [v.risk.ref for v in t.increased] == ["R-009", "R-007"]
    assert [v.risk.ref for v in t.above_appetite] == ["R-003", "R-001", "R-002", "R-005"]
    texts = [s.text for s in narrative.risk_statements(data)]
    assert texts[0] == (
        "Aggregate residual risk exposure fell 10% quarter over quarter (135 to 121) and is 34% lower than Q3 2025."
    )


def test_audit_readiness(data: TenantData) -> None:
    r = audit_readiness(data)
    by = {f.framework: f for f in r.frameworks}
    assert by["SOC 2"].score == 80.0 and by["SOC 2"].status == "Ready with exceptions"
    assert by["ISO 27001"].score == 93.8 and by["ISO 27001"].status == "Audit ready"
    assert r.overall == "Ready with exceptions"
    assert [f.ref for f in r.overdue_findings] == ["F-102"]


def test_vendor_exposure_ranking(data: TenantData) -> None:
    ranked = vendor_exposure(data)
    assert [(e.vendor.ref, e.score) for e in ranked[:3]] == [("V-03", 85), ("V-01", 77), ("V-02", 65)]
    assert "assessment older than 12 months" in ranked[0].drivers


def test_incidents_in_quarter(data: TenantData) -> None:
    s = incident_summary(data)
    assert [i.ref for i in s.incidents] == ["INC-0415", "INC-0412", "INC-0409", "INC-0405"]
    assert s.customer_impacting == []
    assert len(s.open) == 1


def test_recommendations_are_prioritized_and_cited(data: TenantData) -> None:
    recs = recommendations(data, 8)
    assert [r.priority for r in recs] == sorted(r.priority for r in recs)
    assert recs[0].title.startswith("Bring R-003")
    assert all(r.citations for r in recs)
    assert any("Signalbox Support" in r.title for r in recs)


@pytest.mark.parametrize(
    ("question", "intent", "first_ref"),
    [
        ("What are our top risks?", "top_risks", "R-003"),
        ("Are we audit ready?", "audit_readiness", "F-101"),
        ("What vendors create the most exposure?", "vendor_exposure", "V-03"),
        ("How has risk changed over time?", "risk_trend", "risk_exposure@2025-Q3"),
        ("Did we have any significant incidents this quarter?", "incidents", "INC-0415"),
        ("How mature is our security program?", "posture", "maturity_score@2026-Q4"),
    ],
)
def test_assistant_intents(data: TenantData, question: str, intent: str, first_ref: str) -> None:
    a = assistant.ask(data, question)
    assert a.intent == intent
    assert a.citations[0].ref == first_ref
    assert len({c.ref for c in a.citations}) == len(a.citations)
    assert a.follow_ups and a.engine == LOCAL_ENGINE


def test_assistant_answers(data: TenantData) -> None:
    assert assistant.ask(data, "What are our top risks?").answer.startswith(
        "Your top risk is R-003 critical vendor breach exposing customer data"
    )
    assert assistant.ask(data, "Are we audit ready?").answer.startswith(
        "Mostly, with exceptions to close first."
    )
    assert "not an audit opinion" in assistant.ask(data, "Are we audit ready?").answer
    assert "34% reduction" in assistant.ask(data, "How has risk changed over time?").answer
    unknown = assistant.ask(data, "What is the weather?")
    assert unknown.intent == "unknown" and unknown.citations == []


def test_grounding_guard() -> None:
    src = "Exposure fell 10% (135 to 121); see R-003."
    assert is_grounded(src, "Residual exposure dropped 10%, from 135 to 121 (R-003).")
    assert not is_grounded(src, "Exposure fell 12% from 135 to 121.")
    assert not is_grounded(src, "Exposure fell 10%; R-004 also improved.")
    assert not is_grounded(src, "")


def test_llm_rewrite_keeps_only_grounded_output(data: TenantData) -> None:
    statements = narrative.risk_statements(data)[:2]
    fake = FakeListChatModel(
        responses=[
            "Residual risk exposure fell 10% this quarter, from 135 to 121, and is 34% below Q3 2025.",
            "Our top risk improved by 50%.",  # invented figure: must be rejected
        ]
    )
    engine = NarrativeEngine(fake, "fake-model")
    out, used = engine.rewrite(statements, tenant=data.tenant.name, audience="board")
    assert used == "langchain:fake-model"
    assert out[0].text.startswith("Residual risk exposure fell 10% this quarter")
    assert out[0].citations == statements[0].citations
    assert out[1].text == statements[1].text


def test_llm_failure_falls_back_to_local(data: TenantData) -> None:
    class Broken(FakeListChatModel):
        def _call(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("provider down")

    engine = NarrativeEngine(Broken(responses=["x"]), "broken")
    statements = narrative.audit_statements(data)
    out, used = engine.rewrite(statements, tenant="t", audience="board")
    assert used == LOCAL_ENGINE and out == statements
    answer = assistant.ask(data, "Are we audit ready?", engine)
    assert answer.engine == LOCAL_ENGINE


def test_llm_assistant_answer_grounded(data: TenantData) -> None:
    fake = FakeListChatModel(responses=["Signalbox Support (V-03) is the largest exposure at 85 of 100."])
    a = assistant.ask(data, "What vendors create the most exposure?", NarrativeEngine(fake, "fake"))
    assert a.engine == "langchain:fake"
    assert a.answer.startswith("Signalbox Support (V-03)")
