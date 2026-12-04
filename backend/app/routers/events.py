from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from app.auth_utils import (
    get_current_user_optional_preview,
    get_current_user_required,
)
from app.models import (
    AuthUserContext,
    CheckSlotInput,
    CreateEventInput,
    UpdateEventInput,
)
from app.services.calendar_coordinator import (
    CalendarCoordinator,
    ConflictDetectedError,
    NotFoundError,
    ValidationError,
)

router = APIRouter(prefix="/events", tags=["events"])


def get_coordinator(request: Request) -> CalendarCoordinator:
    return request.app.state.coordinator


@router.get("")
@router.get("/")
def list_events(
    timeMin: Optional[str] = Query(default=None),
    timeMax: Optional[str] = Query(default=None),
    sync: bool = Query(default=True),
    user: AuthUserContext = Depends(get_current_user_optional_preview),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        events = coordinator.sync_and_list_events(
            actor=user, time_min=timeMin, time_max=timeMax, sync=sync
        )
        return {
            "events": [e.model_dump() for e in events],
            "syncedAt": datetime.now(timezone.utc).isoformat(),
            "authMode": user.authType,
        }
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                "error": "sync_failed",
                "message": str(exc) or "Failed to fetch shared calendar events.",
            },
        )


@router.get("/conflicts")
def list_conflicts(
    limit: int = Query(default=20, ge=1, le=100),
    _user: AuthUserContext = Depends(get_current_user_optional_preview),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    logs = coordinator.list_conflict_logs(limit=limit)
    return {"conflicts": [c.model_dump() for c in logs]}


@router.post("/check")
def check_slot(
    body: CheckSlotInput,
    user: AuthUserContext = Depends(get_current_user_required),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        detail = coordinator.check_slot(
            actor=user,
            start=body.start,
            end=body.end,
            time_zone=body.timeZone,
            exclude_event_id=body.excludeEventId,
        )
        return detail.model_dump()
    except ValidationError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "validation_error", "message": str(exc)},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={"error": "server_error", "message": str(exc)},
        )


@router.post("", status_code=201)
@router.post("/", status_code=201)
def create_event(
    body: CreateEventInput,
    user: AuthUserContext = Depends(get_current_user_required),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        payload = body.model_copy(
            update={"source": "mcp" if user.authType == "mcp" else "app"}
        )
        created = coordinator.create_event(actor=user, data=payload)
        return {"event": created.model_dump()}
    except ConflictDetectedError as exc:
        return JSONResponse(
            status_code=409,
            content={"error": "conflict_detected", **exc.conflict.model_dump()},
        )
    except ValidationError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "validation_error", "message": str(exc)},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                "error": "create_failed",
                "message": str(exc) or "Failed to create event.",
            },
        )


@router.patch("/{event_id}")
def update_event(
    event_id: str,
    body: UpdateEventInput,
    user: AuthUserContext = Depends(get_current_user_required),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        updated = coordinator.update_event(
            actor=user,
            event_id=event_id,
            patch=body,
            source="mcp" if user.authType == "mcp" else "web",
        )
        return {"event": updated.model_dump()}
    except ConflictDetectedError as exc:
        return JSONResponse(
            status_code=409,
            content={"error": "conflict_detected", **exc.conflict.model_dump()},
        )
    except NotFoundError as exc:
        return JSONResponse(
            status_code=404,
            content={"error": "not_found", "message": str(exc)},
        )
    except ValidationError as exc:
        return JSONResponse(
            status_code=400,
            content={"error": "validation_error", "message": str(exc)},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                "error": "update_failed",
                "message": str(exc) or "Failed to update event.",
            },
        )


@router.delete("/{event_id}")
def delete_event(
    event_id: str,
    user: AuthUserContext = Depends(get_current_user_required),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        res = coordinator.delete_event(actor=user, event_id=event_id)
        return {"ok": True, **res}
    except NotFoundError as exc:
        return JSONResponse(
            status_code=404,
            content={"error": "not_found", "message": str(exc)},
        )
    except Exception as exc:
        return JSONResponse(
            status_code=500,
            content={
                "error": "delete_failed",
                "message": str(exc) or "Failed to delete event.",
            },
        )
