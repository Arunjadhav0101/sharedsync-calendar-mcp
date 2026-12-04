from fastapi.testclient import TestClient

from app.auth_utils import sign_mcp_token, sign_session_token
from app.main import create_app
from app.services.db import InMemoryDatabaseStore
from app.services.google_calendar import MockCalendarProvider


def setup_test_client():
    db = InMemoryDatabaseStore()
    provider = MockCalendarProvider(db)
    app = create_app(db=db, calendar_provider=provider)
    client = TestClient(app)

    user_a_token = sign_session_token(
        email="usera@gmail.com", name="User A", color="#2563EB"
    )
    user_b_token = sign_session_token(
        email="userb@gmail.com", name="User B", color="#059669"
    )
    user_b_mcp_token = sign_mcp_token(
        email="userb@gmail.com", name="User B", color="#059669"
    )
    return client, user_a_token, user_b_token, user_b_mcp_token


def test_auth_required_for_mutations_and_mcp():
    client, _, _, _ = setup_test_client()

    post_res = client.post(
        "/events",
        json={
            "title": "Unauth Event",
            "start": "2026-12-05T10:00:00+05:30",
            "end": "2026-12-05T11:00:00+05:30",
        },
    )
    assert post_res.status_code == 401

    mcp_res = client.post("/mcp", json={})
    assert mcp_res.status_code == 401


def test_google_login_always_populates_redirect_uri(monkeypatch):
    from dataclasses import replace
    from app import config as cfg
    from app.routers import auth as auth_router
    from app.services import google_calendar as gcal_svc

    patched = replace(
        cfg.settings,
        google_client_id="dummy-id",
        google_client_secret="dummy-secret",
        google_redirect_uri="",
    )
    monkeypatch.setattr(auth_router, "settings", patched)
    monkeypatch.setattr(gcal_svc, "settings", patched)
    client, _, _, _ = setup_test_client()

    resp = client.get(
        "/auth/google/login?redirect=https://sharedsync-calendar-mcp.vercel.app",
        headers={"x-forwarded-proto": "https", "x-forwarded-host": "backend-sharedsync.vercel.app"},
        follow_redirects=False,
    )
    assert resp.status_code == 307
    assert (
        "redirect_uri=https%3A%2F%2Fbackend-sharedsync.vercel.app%2Fauth%2Fgoogle%2Fcallback"
        in resp.headers["location"]
    )


def test_cross_user_conflict_resolution_edit_and_delete():
    client, user_a_token, user_b_token, _ = setup_test_client()

    # 1. User A books 14:30 - 15:30 IST
    create_a = client.post(
        "/events",
        headers={"Authorization": f"Bearer {user_a_token}"},
        json={
            "title": "Architecture Review",
            "start": "2026-12-05T14:30:00+05:30",
            "end": "2026-12-05T15:30:00+05:30",
            "timeZone": "Asia/Kolkata",
        },
    )
    assert create_a.status_code == 201
    assert create_a.json()["event"]["creatorEmail"] == "usera@gmail.com"

    # 2. User B tries overlapping 14:00 - 15:00 IST -> 409 Conflict + >=2 slots
    conflict_b = client.post(
        "/events",
        headers={"Authorization": f"Bearer {user_b_token}"},
        json={
            "title": "Design Sync",
            "start": "2026-12-05T14:00:00+05:30",
            "end": "2026-12-05T15:00:00+05:30",
            "timeZone": "Asia/Kolkata",
        },
    )
    assert conflict_b.status_code == 409
    body = conflict_b.json()
    assert body["error"] == "conflict_detected"
    assert body["conflictingEvents"][0]["creatorEmail"] == "usera@gmail.com"
    assert len(body["suggestedSlots"]) >= 2

    # 3. User B books the first suggested alternative slot
    alt = body["suggestedSlots"][0]
    create_b = client.post(
        "/events",
        headers={"Authorization": f"Bearer {user_b_token}"},
        json={
            "title": "Design Sync",
            "start": alt["start"],
            "end": alt["end"],
            "timeZone": alt["timeZone"],
        },
    )
    assert create_b.status_code == 201
    event_b_id = create_b.json()["event"]["id"]

    # 4. Conflict log recorded
    logs_res = client.get("/events/conflicts")
    assert logs_res.status_code == 200
    assert len(logs_res.json()["conflicts"]) == 1
    assert logs_res.json()["conflicts"][0]["attemptedByEmail"] == "userb@gmail.com"

    # 5. User B edits their event title
    patch_res = client.patch(
        f"/events/{event_b_id}",
        headers={"Authorization": f"Bearer {user_b_token}"},
        json={"title": "Design Sync (Updated)"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["event"]["title"] == "Design Sync (Updated)"

    # 6. User B deletes their event
    del_res = client.delete(
        f"/events/{event_b_id}",
        headers={"Authorization": f"Bearer {user_b_token}"},
    )
    assert del_res.status_code == 200

    list_res = client.get("/events")
    assert list_res.status_code == 200
    assert len(list_res.json()["events"]) == 1


def test_streamable_http_mcp_tools():
    client, user_a_token, _, user_b_mcp_token = setup_test_client()

    # Seed User A event at 15:00-16:00 IST
    client.post(
        "/events",
        headers={"Authorization": f"Bearer {user_a_token}"},
        json={
            "title": "Platform Sync",
            "start": "2026-12-06T15:00:00+05:30",
            "end": "2026-12-06T16:00:00+05:30",
            "timeZone": "Asia/Kolkata",
        },
    )

    tools_res = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {user_b_mcp_token}"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
    )
    assert tools_res.status_code == 200
    tool_names = [t["name"] for t in tools_res.json()["result"]["tools"]]
    assert {"list_events", "check_availability", "add_event", "edit_event", "remove_event"} <= set(
        tool_names
    )

    # Overlapping add_event via MCP returns conflict details
    conflict_res = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {user_b_mcp_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "add_event",
                "arguments": {
                    "title": "Voice Sync",
                    "start": "2026-12-06T15:30:00+05:30",
                    "end": "2026-12-06T16:30:00+05:30",
                    "timeZone": "Asia/Kolkata",
                },
            },
        },
    )
    assert conflict_res.status_code == 200
    assert "CONFLICT DETECTED" in conflict_res.json()["result"]["content"][0]["text"]
    assert "User A" in conflict_res.json()["result"]["content"][0]["text"]

    # Free add_event via MCP
    add_res = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {user_b_mcp_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "add_event",
                "arguments": {
                    "title": "Voice Sync",
                    "start": "2026-12-06T16:00:00+05:30",
                    "end": "2026-12-06T17:00:00+05:30",
                    "timeZone": "Asia/Kolkata",
                },
            },
        },
    )
    assert "Voice Sync" in add_res.json()["result"]["content"][0]["text"]

    # Edit via matchTitle
    edit_res = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {user_b_mcp_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "edit_event",
                "arguments": {
                    "matchTitle": "Voice Sync",
                    "start": "2026-12-06T17:00:00+05:30",
                    "timeZone": "Asia/Kolkata",
                },
            },
        },
    )
    assert "Updated" in edit_res.json()["result"]["content"][0]["text"]

    # Remove via matchTitle
    rem_res = client.post(
        "/mcp",
        headers={"Authorization": f"Bearer {user_b_mcp_token}"},
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "remove_event",
                "arguments": {"matchTitle": "Voice Sync"},
            },
        },
    )
    assert "Removed event" in rem_res.json()["result"]["content"][0]["text"]
