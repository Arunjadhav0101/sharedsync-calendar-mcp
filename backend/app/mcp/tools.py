from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from app.config import settings
from app.models import AuthUserContext, CreateEventInput, UpdateEventInput
from app.services.calendar_coordinator import (
    CalendarCoordinator,
    ConflictDetectedError,
    NotFoundError,
    ValidationError,
)
from app.services.conflict_engine import format_time_range, parse_iso_in_zone

MCP_TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "list_events",
        "title": "List Shared Calendar Events",
        "description": (
            "Fetch events from the multi-user shared Google Calendar. "
            "Use this to inspect schedules or locate an event ID before editing or deleting."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "timeMin": {"type": "string", "description": "Optional ISO-8601 start filter"},
                "timeMax": {"type": "string", "description": "Optional ISO-8601 end filter"},
                "timeZone": {
                    "type": "string",
                    "description": "IANA timezone for display (default: Asia/Kolkata)",
                },
            },
        },
    },
    {
        "name": "check_availability",
        "title": "Check Time Slot Availability",
        "description": (
            "Check if a proposed time range has any cross-user conflicts on the shared "
            "Google Calendar without booking it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "start": {"type": "string", "description": "ISO-8601 start timestamp"},
                "end": {"type": "string", "description": "ISO-8601 end timestamp"},
                "timeZone": {"type": "string", "description": "IANA timezone (default: Asia/Kolkata)"},
                "excludeEventId": {"type": "string", "description": "Optional event ID to exclude"},
            },
            "required": ["start", "end"],
        },
    },
    {
        "name": "add_event",
        "title": "Add Shared Calendar Event",
        "description": (
            "Create a new event on the shared Google Calendar. Enforces timezone-aware "
            "conflict detection across all users and returns at least 2 alternative open slots "
            "if there is a conflict."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Event title/summary"},
                "start": {"type": "string", "description": "ISO-8601 start timestamp"},
                "end": {"type": "string", "description": "ISO-8601 end timestamp"},
                "timeZone": {"type": "string", "description": "IANA timezone (default: Asia/Kolkata)"},
                "description": {"type": "string", "description": "Optional event description"},
            },
            "required": ["title", "start", "end"],
        },
    },
    {
        "name": "edit_event",
        "title": "Edit or Reschedule Shared Calendar Event",
        "description": (
            "Update or reschedule an existing event on the shared Google Calendar by eventId "
            "or by matching title/date. Enforces conflict detection and proposes alternative "
            "slots on overlap."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "eventId": {"type": "string", "description": "Exact event ID if known"},
                "matchTitle": {"type": "string", "description": "Case-insensitive title substring"},
                "matchDate": {"type": "string", "description": "Optional ISO date (YYYY-MM-DD)"},
                "title": {"type": "string", "description": "New event title"},
                "start": {"type": "string", "description": "New ISO-8601 start timestamp"},
                "end": {
                    "type": "string",
                    "description": "New ISO-8601 end timestamp (defaults to preserving duration)",
                },
                "timeZone": {"type": "string", "description": "IANA timezone (default: Asia/Kolkata)"},
                "description": {"type": "string", "description": "Updated description"},
            },
        },
    },
    {
        "name": "remove_event",
        "title": "Remove Shared Calendar Event",
        "description": (
            "Delete/cancel an event from the shared Google Calendar by eventId or by matching "
            "title/date."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "eventId": {"type": "string", "description": "Exact event ID if known"},
                "matchTitle": {"type": "string", "description": "Case-insensitive title substring"},
                "matchDate": {"type": "string", "description": "Optional ISO date (YYYY-MM-DD)"},
                "timeZone": {"type": "string", "description": "IANA timezone (default: Asia/Kolkata)"},
            },
        },
    },
]


def _text_result(payload: Any, summary: str = "") -> dict[str, Any]:
    body = json.dumps(payload, indent=2)
    text = f"{summary}\n\n{body}" if summary else body
    return {"content": [{"type": "text", "text": text}]}


def dispatch_mcp_tool(
    coordinator: CalendarCoordinator,
    actor: AuthUserContext,
    name: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    tz = arguments.get("timeZone") or settings.default_timezone

    if name == "list_events":
        events = coordinator.sync_and_list_events(
            actor=actor,
            time_min=arguments.get("timeMin"),
            time_max=arguments.get("timeMax"),
            sync=True,
        )
        formatted = []
        for ev in events:
            s_dt = parse_iso_in_zone(ev.start, tz)
            e_dt = parse_iso_in_zone(ev.end, tz)
            formatted.append(
                {
                    "id": ev.id,
                    "title": ev.title,
                    "creatorName": ev.creatorName,
                    "creatorEmail": ev.creatorEmail,
                    "start": ev.start,
                    "end": ev.end,
                    "timeZone": tz,
                    "formattedRange": format_time_range(s_dt, e_dt, tz),
                    "description": ev.description,
                }
            )
        return _text_result(
            {"count": len(formatted), "timeZone": tz, "events": formatted},
            f"Found {len(formatted)} shared calendar event(s) in {tz}.",
        )

    if name == "check_availability":
        detail = coordinator.check_slot(
            actor=actor,
            start=arguments["start"],
            end=arguments["end"],
            time_zone=tz,
            exclude_event_id=arguments.get("excludeEventId"),
        )
        return _text_result(detail.model_dump(), detail.message)

    if name == "add_event":
        try:
            created = coordinator.create_event(
                actor=actor,
                data=CreateEventInput(
                    title=arguments["title"],
                    start=arguments["start"],
                    end=arguments["end"],
                    timeZone=tz,
                    description=arguments.get("description"),
                    source="mcp",
                ),
            )
            s_dt = parse_iso_in_zone(created.start, tz)
            e_dt = parse_iso_in_zone(created.end, tz)
            return _text_result(
                {"status": "created", "event": created.model_dump()},
                f'Booked "{created.title}" for {created.creatorName} ({created.creatorEmail}) '
                f"from {format_time_range(s_dt, e_dt, tz)}.",
            )
        except ConflictDetectedError as exc:
            slots_text = "\n".join(
                f"{idx + 1}. {s.label} ({s.start} to {s.end})"
                for idx, s in enumerate(exc.conflict.suggestedSlots)
            )
            return _text_result(
                {"status": "conflict", **exc.conflict.model_dump()},
                f"CONFLICT DETECTED: {exc.conflict.message}\n\n"
                f"Available alternative slots:\n{slots_text}\n\n"
                "Ask the user which alternative slot to book, then call add_event with that slot.",
            )
        except ValidationError as exc:
            return _text_result({"status": "error", "message": str(exc)}, str(exc))

    if name == "edit_event":
        try:
            target_id = arguments.get("eventId")
            existing_duration_sec: float | None = None

            if not target_id:
                match_title = arguments.get("matchTitle")
                if not match_title:
                    return _text_result(
                        {"status": "error", "message": "Provide either eventId or matchTitle."},
                        "Provide either eventId or matchTitle to locate the event.",
                    )
                matches = coordinator.find_matching_events(
                    actor=actor,
                    query_title=match_title,
                    date_hint=arguments.get("matchDate"),
                    time_zone=tz,
                )
                if not matches:
                    return _text_result(
                        {"status": "not_found", "message": f'No event matching "{match_title}" was found.'},
                        f'No event matching "{match_title}" was found.',
                    )
                if len(matches) > 1:
                    return _text_result(
                        {"status": "ambiguous", "matches": [m.model_dump() for m in matches]},
                        f'Multiple events matched "{match_title}". Ask the user to clarify which event ID to edit.',
                    )
                target_id = matches[0].id
                existing_duration_sec = (
                    datetime.fromisoformat(matches[0].end).timestamp()
                    - datetime.fromisoformat(matches[0].start).timestamp()
                )
            else:
                all_events = coordinator.sync_and_list_events(actor=actor, sync=False)
                found = next(
                    (e for e in all_events if e.id == target_id or e.googleEventId == target_id),
                    None,
                )
                if found:
                    existing_duration_sec = (
                        datetime.fromisoformat(found.end).timestamp()
                        - datetime.fromisoformat(found.start).timestamp()
                    )

            resolved_start = arguments.get("start")
            resolved_end = arguments.get("end")
            if resolved_start and not resolved_end and existing_duration_sec and existing_duration_sec > 0:
                resolved_end = (
                    parse_iso_in_zone(resolved_start, tz)
                    + timedelta(seconds=existing_duration_sec)
                ).isoformat()

            updated = coordinator.update_event(
                actor=actor,
                event_id=target_id,
                patch=UpdateEventInput(
                    title=arguments.get("title"),
                    description=arguments.get("description"),
                    start=resolved_start,
                    end=resolved_end,
                    timeZone=tz,
                ),
                source="mcp",
            )
            s_dt = parse_iso_in_zone(updated.start, tz)
            e_dt = parse_iso_in_zone(updated.end, tz)
            return _text_result(
                {"status": "updated", "event": updated.model_dump()},
                f'Updated "{updated.title}" to {format_time_range(s_dt, e_dt, tz)}.',
            )
        except ConflictDetectedError as exc:
            slots_text = "\n".join(
                f"{idx + 1}. {s.label} ({s.start} to {s.end})"
                for idx, s in enumerate(exc.conflict.suggestedSlots)
            )
            return _text_result(
                {"status": "conflict", **exc.conflict.model_dump()},
                f"CONFLICT DETECTED: {exc.conflict.message}\n\n"
                f"Available alternative slots:\n{slots_text}\n\n"
                "Ask the user which alternative slot to move the event to.",
            )
        except (NotFoundError, ValidationError) as exc:
            return _text_result({"status": "error", "message": str(exc)}, str(exc))

    if name == "remove_event":
        try:
            target_id = arguments.get("eventId")
            if not target_id:
                match_title = arguments.get("matchTitle")
                if not match_title:
                    return _text_result(
                        {"status": "error", "message": "Provide either eventId or matchTitle."},
                        "Provide either eventId or matchTitle to locate the event.",
                    )
                matches = coordinator.find_matching_events(
                    actor=actor,
                    query_title=match_title,
                    date_hint=arguments.get("matchDate"),
                    time_zone=tz,
                )
                if not matches:
                    return _text_result(
                        {"status": "not_found", "message": f'No event matching "{match_title}" was found.'},
                        f'No event matching "{match_title}" was found.',
                    )
                if len(matches) > 1:
                    return _text_result(
                        {"status": "ambiguous", "matches": [m.model_dump() for m in matches]},
                        f'Multiple events matched "{match_title}". Ask the user which one to cancel.',
                    )
                target_id = matches[0].id

            res = coordinator.delete_event(actor=actor, event_id=target_id)
            return _text_result(
                {"status": "deleted", **res},
                f'Removed event "{res["title"]}" (ID: {res["deletedId"]}) from the shared Google Calendar.',
            )
        except NotFoundError as exc:
            return _text_result({"status": "not_found", "message": str(exc)}, str(exc))

    raise KeyError(f"Unknown tool: {name}")
