from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # mcp < 2.0 fallback
    from mcp.server.fastmcp import FastMCP as _MCPServer

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv()

BACKEND_API_URL = (
    os.getenv("BACKEND_API_URL")
    or os.getenv("BACKEND_PUBLIC_URL")
    or "http://localhost:4000"
).rstrip("/")

MCP_BEARER_TOKEN = (
    os.getenv("MCP_BEARER_TOKEN") or os.getenv("MCP_STATIC_BEARER_TOKEN") or ""
)
DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")

mcp = _MCPServer("shared-calendar-stdio-mcp")


def _call_backend(
    method: str, path: str, json_body: Optional[dict[str, Any]] = None
) -> tuple[int, dict[str, Any]]:
    if not MCP_BEARER_TOKEN:
        raise RuntimeError(
            "MCP_BEARER_TOKEN is not set. Copy your user-scoped token from the web UI MCP Setup modal."
        )
    headers = {"Authorization": f"Bearer {MCP_BEARER_TOKEN}"}
    with httpx.Client(timeout=20.0) as client:
        resp = client.request(
            method=method,
            url=f"{BACKEND_API_URL}{path}",
            headers=headers,
            json=json_body,
        )
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text}
    return resp.status_code, data


def _format_resp(payload: Any, summary: str = "") -> str:
    body = json.dumps(payload, indent=2)
    return f"{summary}\n\n{body}" if summary else body


def _resolve_events_by_query(
    match_title: str, match_date: Optional[str] = None, time_zone: str = DEFAULT_TIMEZONE
) -> list[dict[str, Any]]:
    status, data = _call_backend("GET", "/events?sync=true")
    if status >= 400:
        raise RuntimeError(data.get("message") or "Failed to list events")
    events = data.get("events", [])
    needle = match_title.strip().lower()
    zone = ZoneInfo(time_zone)

    matches: list[dict[str, Any]] = []
    for ev in events:
        if needle not in str(ev.get("title", "")).lower():
            continue
        if match_date:
            ev_day = (
                datetime.fromisoformat(ev["start"]).astimezone(zone).date().isoformat()
            )
            if ev_day != match_date:
                continue
        matches.append(ev)
    return matches


@mcp.tool()
def list_events(
    timeMin: Optional[str] = None,
    timeMax: Optional[str] = None,
    timeZone: Optional[str] = None,
) -> str:
    """Fetch events from the shared Google Calendar via the FastAPI backend."""
    params = ["sync=true"]
    if timeMin:
        params.append(f"timeMin={timeMin}")
    if timeMax:
        params.append(f"timeMax={timeMax}")
    status, data = _call_backend("GET", f"/events?{'&'.join(params)}")
    if status >= 400:
        return _format_resp(data, data.get("message", "Failed to list events"))
    tz = timeZone or DEFAULT_TIMEZONE
    events = data.get("events", [])
    return _format_resp({"timeZone": tz, "events": events}, f"Found {len(events)} event(s).")


@mcp.tool()
def check_availability(
    start: str,
    end: str,
    timeZone: Optional[str] = None,
    excludeEventId: Optional[str] = None,
) -> str:
    """Check whether a proposed time range conflicts with existing events."""
    _, data = _call_backend(
        "POST",
        "/events/check",
        {
            "start": start,
            "end": end,
            "timeZone": timeZone or DEFAULT_TIMEZONE,
            "excludeEventId": excludeEventId,
        },
    )
    return _format_resp(data, data.get("message", ""))


@mcp.tool()
def add_event(
    title: str,
    start: str,
    end: str,
    timeZone: Optional[str] = None,
    description: Optional[str] = None,
) -> str:
    """Create an event on the shared Google Calendar with real-time conflict detection."""
    status, data = _call_backend(
        "POST",
        "/events",
        {
            "title": title,
            "start": start,
            "end": end,
            "timeZone": timeZone or DEFAULT_TIMEZONE,
            "description": description,
        },
    )
    if status == 409:
        return _format_resp({"status": "conflict", **data}, f"CONFLICT DETECTED: {data.get('message')}")
    if status >= 400:
        return _format_resp({"status": "error", **data}, data.get("message", "Create failed"))
    return _format_resp({"status": "created", "event": data.get("event")}, f'Booked "{data.get("event", {}).get("title")}".')


@mcp.tool()
def edit_event(
    eventId: Optional[str] = None,
    matchTitle: Optional[str] = None,
    matchDate: Optional[str] = None,
    title: Optional[str] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    timeZone: Optional[str] = None,
    description: Optional[str] = None,
) -> str:
    """Update or reschedule an existing event by eventId or matchTitle."""
    tz = timeZone or DEFAULT_TIMEZONE
    target_id = eventId
    duration_sec: Optional[float] = None

    if not target_id:
        if not matchTitle:
            return _format_resp({"status": "error", "message": "Provide eventId or matchTitle."})
        matches = _resolve_events_by_query(matchTitle, matchDate, tz)
        if not matches:
            return _format_resp({"status": "not_found", "message": f'No event matching "{matchTitle}".'})
        if len(matches) > 1:
            return _format_resp({"status": "ambiguous", "matches": matches})
        target_id = matches[0]["id"]
        duration_sec = (
            datetime.fromisoformat(matches[0]["end"]).timestamp()
            - datetime.fromisoformat(matches[0]["start"]).timestamp()
        )

    resolved_end = end
    if start and not resolved_end and duration_sec and duration_sec > 0:
        zone = ZoneInfo(tz)
        resolved_end = (
            datetime.fromisoformat(start).astimezone(zone) + timedelta(seconds=duration_sec)
        ).isoformat()

    status, data = _call_backend(
        "PATCH",
        f"/events/{target_id}",
        {
            "title": title,
            "start": start,
            "end": resolved_end,
            "timeZone": tz,
            "description": description,
        },
    )
    if status == 409:
        return _format_resp({"status": "conflict", **data}, f"CONFLICT DETECTED: {data.get('message')}")
    if status >= 400:
        return _format_resp({"status": "error", **data}, data.get("message", "Update failed"))
    return _format_resp({"status": "updated", "event": data.get("event")}, f'Updated "{data.get("event", {}).get("title")}".')


@mcp.tool()
def remove_event(
    eventId: Optional[str] = None,
    matchTitle: Optional[str] = None,
    matchDate: Optional[str] = None,
    timeZone: Optional[str] = None,
) -> str:
    """Delete an event by eventId or matchTitle."""
    target_id = eventId
    if not target_id:
        if not matchTitle:
            return _format_resp({"status": "error", "message": "Provide eventId or matchTitle."})
        matches = _resolve_events_by_query(matchTitle, matchDate, timeZone or DEFAULT_TIMEZONE)
        if not matches:
            return _format_resp({"status": "not_found", "message": f'No event matching "{matchTitle}".'})
        if len(matches) > 1:
            return _format_resp({"status": "ambiguous", "matches": matches})
        target_id = matches[0]["id"]

    status, data = _call_backend("DELETE", f"/events/{target_id}")
    if status >= 400:
        return _format_resp({"status": "error", **data}, data.get("message", "Delete failed"))
    return _format_resp({"status": "deleted", **data}, f'Removed event "{data.get("title")}".')


if __name__ == "__main__":
    mcp.run(transport="stdio")
