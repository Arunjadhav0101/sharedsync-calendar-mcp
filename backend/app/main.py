from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import settings
from app.mcp.http_router import router as mcp_router
from app.routers.auth import router as auth_router
from app.routers.events import router as events_router
from app.services.calendar_coordinator import CalendarCoordinator
from app.services.db import DatabaseStore, create_database_store
from app.services.google_calendar import (
    CalendarProvider,
    GoogleCalendarProvider,
    MockCalendarProvider,
)


def create_app(
    db: Optional[DatabaseStore] = None,
    calendar_provider: Optional[CalendarProvider] = None,
) -> FastAPI:
    resolved_db = db or create_database_store(settings.mongodb_uri)
    resolved_provider = calendar_provider or (
        MockCalendarProvider(resolved_db)
        if settings.demo_mock_mode
        else GoogleCalendarProvider(resolved_db)
    )
    coordinator = CalendarCoordinator(
        db=resolved_db,
        calendar_provider=resolved_provider,
        calendar_id=settings.shared_calendar_id,
    )

    app = FastAPI(
        title="SharedSync — Multi-User Shared Google Calendar API",
        version="1.0.0",
    )
    app.state.db = resolved_db
    app.state.coordinator = coordinator

    allowed_origins = [
        settings.frontend_url,
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_origin_regex=r"^https://.*\.vercel\.app$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException):
        if isinstance(exc.detail, dict):
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": "http_error", "message": str(exc.detail)},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError):
        msgs = "; ".join(
            f"{'.'.join(str(x) for x in err.get('loc', []))}: {err.get('msg', '')}"
            for err in exc.errors()
        )
        return JSONResponse(
            status_code=400,
            content={"error": "validation_error", "message": msgs or "Invalid request payload"},
        )

    @app.get("/health")
    def health():
        return {
            "status": "ok",
            "service": "shared-calendar-fastapi-backend",
            "mode": "demo_mock" if settings.demo_mock_mode else "google_calendar_live",
            "database": "mongodb_atlas" if settings.mongodb_uri else "in_memory",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    app.include_router(auth_router)
    app.include_router(events_router)
    app.include_router(mcp_router)

    return app


app = create_app()
