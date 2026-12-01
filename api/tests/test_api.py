"""API behaviour: authentication, RBAC, tenant isolation, admin, assistant and report endpoints."""

import io

from fastapi.testclient import TestClient
from pptx import Presentation

from app.cli import main as cli_main
from app.models import Tenant
from tests.conftest import PASSWORD, login


def test_health_and_openapi(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}
    spec = client.get("/api/openapi.json").json()
    assert spec["info"]["title"] == "BoardGuard AI API"
    assert "/api/v1/assistant/ask" in spec["paths"]
    assert client.get("/api/v1/summary").status_code == 401


def test_login_me_logout(client: TestClient, sample: Tenant) -> None:
    headers = login(client, "ciso@brightpath.example")
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["user"]["role"] == "security_lead"
    assert me["is_sample"] is True
    assert "reports:generate" in me["permissions"]
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_bad_password_and_lockout(client: TestClient, sample: Tenant) -> None:
    body = {"tenant": "brightpath", "email": "cfo@brightpath.example", "password": "wrong-password"}
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json=body).status_code == 401
    body["password"] = PASSWORD
    assert client.post("/api/v1/auth/login", json=body).status_code == 429
    unknown = {"tenant": "brightpath", "email": "nobody@brightpath.example", "password": PASSWORD}
    assert client.post("/api/v1/auth/login", json=unknown).status_code == 401


def test_board_member_rbac(client: TestClient, sample: Tenant) -> None:
    headers = login(client, "board@brightpath.example")
    assert client.get("/api/v1/summary", headers=headers).status_code == 200
    assert (
        client.post(
            "/api/v1/assistant/ask", json={"question": "Are we audit ready?"}, headers=headers
        ).status_code
        == 200
    )
    assert client.get("/api/v1/evidence/risks", headers=headers).status_code == 403
    assert (
        client.post("/api/v1/reports", json={"report_type": "board_report"}, headers=headers).status_code
        == 403
    )
    assert client.get("/api/v1/admin/users", headers=headers).status_code == 403


def test_analyst_cannot_generate_but_can_read_evidence(client: TestClient, sample: Tenant) -> None:
    headers = login(client, "analyst@brightpath.example")
    assert (
        client.post("/api/v1/reports", json={"report_type": "board_report"}, headers=headers).status_code
        == 403
    )
    res = client.get("/api/v1/evidence/findings", headers=headers).json()
    assert res["count"] == 5
    assert [f["ref"] for f in res["items"] if f["overdue"]] == ["F-102"]
    for kind in ("risks", "controls", "incidents", "vendors", "metrics"):
        assert client.get(f"/api/v1/evidence/{kind}", headers=headers).json()["count"] > 0


def test_summary_figures(client: TestClient, sample: Tenant) -> None:
    res = client.get("/api/v1/summary", headers=login(client, "cfo@brightpath.example")).json()
    assert res["headline"]["text"].startswith("Cybersecurity maturity improved significantly")
    assert res["trend"][-1]["score"] == 82.8
    assert res["audit_status"] == "Ready with exceptions"
    assert res["top_risks"][0]["ref"] == "R-003"
    assert res["top_vendors"][0]["name"] == "Signalbox Support"
    assert res["narrative_engine"] == "local-rules-v1"
    assert res["llm_configured"] is False


def test_generate_preview_download(client: TestClient, sample: Tenant) -> None:
    lead = login(client, "ciso@brightpath.example")
    res = client.post("/api/v1/reports", json={"report_type": "investor_report"}, headers=lead)
    assert res.status_code == 201, res.text
    report = res.json()
    assert report["document"]["report_type"] == "investor_report"
    assert "investment advice" in report["document"]["disclaimer"]
    board = login(client, "board@brightpath.example")
    history = client.get("/api/v1/reports", headers=board).json()
    assert history[0]["id"] == report["id"]
    assert history[0]["created_by_name"] == "Security Lead (sample)"
    assert client.get(f"/api/v1/reports/{report['id']}", headers=board).status_code == 200

    pptx = client.get(f"/api/v1/reports/{report['id']}/download?format=pptx", headers=board)
    assert pptx.status_code == 200
    assert "attachment" in pptx.headers["content-disposition"]
    deck = Presentation(io.BytesIO(pptx.content))
    assert len(deck.slides) >= 6
    assert deck.core_properties.author.startswith("BoardGuard AI")
    pdf = client.get(f"/api/v1/reports/{report['id']}/download?format=pdf", headers=board)
    assert pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf"

    types = client.get("/api/v1/report-types", headers=board).json()
    assert len(types) == 7


def test_tenant_isolation(client: TestClient, sample: Tenant, other_tenant: Tenant) -> None:
    lead = login(client, "ciso@brightpath.example")
    report_id = client.post("/api/v1/reports", json={"report_type": "board_report"}, headers=lead).json()[
        "id"
    ]
    other = login(client, "admin@otherco.example", tenant="otherco")
    assert client.get(f"/api/v1/reports/{report_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/reports/{report_id}/download", headers=other).status_code == 404
    assert client.get("/api/v1/reports", headers=other).json() == []
    # A tenant without data gets a clear conflict, never another tenant's numbers.
    assert client.get("/api/v1/summary", headers=other).status_code == 409


def test_assistant_endpoint(client: TestClient, sample: Tenant) -> None:
    headers = login(client, "cfo@brightpath.example")
    examples = client.get("/api/v1/assistant/examples", headers=headers).json()
    assert {"What are our top risks?", "Are we audit ready?"} <= {e["text"] for e in examples}
    res = client.post(
        "/api/v1/assistant/ask", json={"question": "What vendors create the most exposure?"}, headers=headers
    ).json()
    assert res["intent"] == "vendor_exposure"
    assert res["citations"][0]["ref"] == "V-03"
    assert res["table"]["rows"][0][1] == "Signalbox Support"


def test_admin_users_and_audit_log(client: TestClient, sample: Tenant) -> None:
    admin = login(client, "admin@brightpath.example")
    new = client.post(
        "/api/v1/admin/users",
        json={
            "email": "director2@brightpath.example",
            "display_name": "Second Director (sample)",
            "role": "board_member",
            "password": "a-long-sample-password",
        },
        headers=admin,
    )
    assert new.status_code == 201
    dup = client.post(
        "/api/v1/admin/users",
        json={
            "email": "director2@brightpath.example",
            "display_name": "x",
            "role": "admin",
            "password": "x" * 12,
        },
        headers=admin,
    )
    assert dup.status_code == 409
    me = client.get("/api/v1/auth/me", headers=admin).json()["user"]["id"]
    assert (
        client.patch(f"/api/v1/admin/users/{me}", json={"role": "analyst"}, headers=admin).status_code == 400
    )
    res = client.patch(f"/api/v1/admin/users/{new.json()['id']}", json={"is_active": False}, headers=admin)
    assert res.json()["is_active"] is False
    assert "board_member" in client.get("/api/v1/admin/roles", headers=admin).json()
    actions = {e["action"] for e in client.get("/api/v1/admin/audit-log", headers=admin).json()}
    assert {"auth.login", "user.created", "user.updated"} <= actions
    lead = login(client, "ciso@brightpath.example")
    assert client.get("/api/v1/admin/audit-log", headers=lead).status_code == 200
    assert client.get("/api/v1/admin/users", headers=lead).status_code == 403


def test_cli_refuses_sample_in_production(monkeypatch, capsys) -> None:  # type: ignore[no-untyped-def]
    from app.config import get_settings

    monkeypatch.setenv("BG_ENVIRONMENT", "production")
    get_settings.cache_clear()
    try:
        assert cli_main(["load-sample"]) == 2
        assert "Refusing" in capsys.readouterr().err
    finally:
        monkeypatch.setenv("BG_ENVIRONMENT", "test")
        get_settings.cache_clear()


def test_cli_load_and_render(tmp_path, capsys) -> None:  # type: ignore[no-untyped-def]
    assert cli_main(["load-sample", "--as-of", "2026-12-01"]) == 0
    assert cli_main(["load-sample"]) == 1
    assert (
        cli_main(["render", "--tenant", "brightpath", "--type", "board_report", "--out", str(tmp_path)]) == 0
    )
    assert (tmp_path / "board-report.pptx").stat().st_size > 10_000
    assert (tmp_path / "board-report.pdf").read_bytes().startswith(b"%PDF")
    assert cli_main(["render", "--tenant", "nope", "--type", "board_report", "--out", str(tmp_path)]) == 1
    assert cli_main(["render", "--tenant", "brightpath", "--type", "nope", "--out", str(tmp_path)]) == 1
