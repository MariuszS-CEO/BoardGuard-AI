"""FastAPI application factory."""

import logging
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app import __version__
from app.config import get_settings
from app.db import Base, get_engine
from app.routers import admin, assistant, auth, insights, reports

DESCRIPTION = """
BoardGuard AI turns security, compliance, risk, incident and operational metrics into board-ready
PowerPoint decks, PDF reports and grounded answers to directors' questions.

Every figure is an internal management metric calculated from the tenant's own records, and every
narrative statement carries citations to those records. Nothing produced is an audit opinion, a
certification, legal advice or investment advice.
"""

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level)
    if settings.auto_create_schema:
        Base.metadata.create_all(get_engine())

    application = FastAPI(
        title="BoardGuard AI API",
        version=__version__,
        description=DESCRIPTION,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH"],
        expose_headers=["Content-Disposition"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response: Response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        return response

    @application.get("/healthz", tags=["ops"], include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/readyz", tags=["ops"], include_in_schema=False)
    def readyz() -> dict[str, str]:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    for module in (auth, insights, reports, assistant, admin):
        application.include_router(module.router)
    return application


app = create_app()
