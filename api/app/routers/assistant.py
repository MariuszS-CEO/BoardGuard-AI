"""Board Assistant: natural-language questions answered from the tenant's own records."""

from fastapi import APIRouter

from app.ai import assistant
from app.ai.engine import example_questions, get_engine
from app.deps import AssistantUser, DbSession, record_audit
from app.routers.insights import tenant_data
from app.schemas import AskRequest, AskResponse, CitationOut

router = APIRouter(prefix="/api/v1/assistant", tags=["assistant"])


@router.get("/examples")
def examples(_: AssistantUser) -> list[dict[str, str]]:
    return example_questions()


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, principal: AssistantUser, db: DbSession) -> AskResponse:
    data = tenant_data(db, principal.tenant_id)
    result = assistant.ask(data, body.question, get_engine() if body.use_llm else None)
    # Questions can contain sensitive context; the audit trail keeps the intent, not the text.
    record_audit(
        db,
        principal,
        "assistant.asked",
        "assistant",
        None,
        {"intent": result.intent, "engine": result.engine},
    )
    db.commit()
    return AskResponse(
        question=body.question,
        intent=result.intent,
        answer=result.answer,
        bullets=result.bullets,
        citations=[CitationOut(ref=c.ref, kind=c.kind, label=c.label) for c in result.citations],
        table=result.table,
        engine=result.engine,
        follow_ups=result.follow_ups,
    )
