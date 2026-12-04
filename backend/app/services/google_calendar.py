from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, Protocol

# Allow Google OAuth to include/reorder "openid" or granted scopes without failing token exchange
os.environ.setdefault("OAUTHLIB_RELAX_TOKEN_SCOPE", "1")

from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from googleapiclient.discovery import build

from app.config import GOOGLE_CALENDAR_SCOPES, pick_color_for_email, settings
from app.models import CalendarEvent, UserRecord
from app.services.db import DatabaseStore


class CalendarProvider(Protocol):
    def list_events(
        self,
        user: UserRecord,
        calendar_id: str,
        time_min: Optional[str] = None,
        time_max: Optional[str] = None,
    ) -> list[CalendarEvent]: ...

    def create_event(
        self,
        user: UserRecord,
        calendar_id: str,
        payload: dict[str, Any],
    ) -> CalendarEvent: ...

    def update_event(
        self,
        user: UserRecord,
        calendar_id: str,
        event_id: str,
        patch: dict[str, Any],
    ) -> CalendarEvent: ...

    def delete_event(
        self,
        user: UserRecord,
        calendar_id: str,
        event_id: str,
    ) -> None: ...


def create_oauth_flow(
    state: Optional[str] = None,
    code_verifier: Optional[str] = None,
    redirect_uri: Optional[str] = None,
) -> Flow:
    effective_redirect = (
        redirect_uri
        or settings.google_redirect_uri
        or f"{settings.backend_public_url}/auth/google/callback"
    )
    client_config = {
        "web": {
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [effective_redirect],
        }
    }
    flow = Flow.from_client_config(
        client_config=client_config,
        scopes=GOOGLE_CALENDAR_SCOPES,
        state=state,
        code_verifier=code_verifier,
        autogenerate_code_verifier=False,
    )
    flow.redirect_uri = effective_redirect
    return flow


def build_google_auth_url(
    state: str,
    code_verifier: Optional[str] = None,
    redirect_uri: Optional[str] = None,
) -> str:
    flow = create_oauth_flow(
        state=state, code_verifier=code_verifier, redirect_uri=redirect_uri
    )
    auth_url, _ = flow.authorization_url(
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )
    return auth_url


def _map_google_event(
    item: dict[str, Any], calendar_id: str, fallback_timezone: str
) -> Optional[CalendarEvent]:
    event_id = item.get("id")
    if not event_id or item.get("status") == "cancelled":
        return None

    start_obj = item.get("start") or {}
    end_obj = item.get("end") or {}
    is_all_day = bool(start_obj.get("date") and not start_obj.get("dateTime"))
    start = start_obj.get("dateTime") or (
        f"{start_obj['date']}T00:00:00" if start_obj.get("date") else None
    )
    end = end_obj.get("dateTime") or (
        f"{end_obj['date']}T23:59:59" if end_obj.get("date") else None
    )
    if not start or not end:
        return None

    shared_props = (item.get("extendedProperties") or {}).get("shared") or {}
    creator_obj = item.get("creator") or {}
    organizer_obj = item.get("organizer") or {}
    creator_email = (
        shared_props.get("creatorEmail")
        or creator_obj.get("email")
        or organizer_obj.get("email")
        or "unknown@calendar.local"
    ).lower()
    creator_name = (
        shared_props.get("creatorName")
        or creator_obj.get("displayName")
        or organizer_obj.get("displayName")
        or creator_email.split("@")[0]
    )
    user_color = shared_props.get("userColor") or pick_color_for_email(creator_email)
    source = (
        "mcp"
        if shared_props.get("source") == "mcp"
        else ("app" if shared_props.get("creatorEmail") else "google_calendar")
    )
    now_iso = datetime.now(timezone.utc).isoformat()

    return CalendarEvent(
        id=event_id,
        googleEventId=event_id,
        calendarId=calendar_id,
        title=item.get("summary") or "(Untitled Event)",
        description=item.get("description") or None,
        start=start,
        end=end,
        timeZone=start_obj.get("timeZone") or fallback_timezone,
        creatorEmail=creator_email,
        creatorName=creator_name,
        userColor=user_color,
        isAllDay=is_all_day,
        source=source,
        createdAt=item.get("created") or now_iso,
        updatedAt=item.get("updated") or now_iso,
    )


class GoogleCalendarProvider:
    """Production Google Calendar API provider with automatic OAuth token refresh."""

    def __init__(self, db: DatabaseStore) -> None:
        self._db = db

    def _get_service(self, user: UserRecord):
        if not user.accessToken and not user.refreshToken:
            raise ValueError(
                f"User {user.email} has no Google OAuth tokens. Please sign in with Google again."
            )

        expiry = (
            datetime.fromtimestamp(user.tokenExpiryDate / 1000, tz=timezone.utc).replace(
                tzinfo=None
            )
            if user.tokenExpiryDate
            else None
        )

        creds = Credentials(
            token=user.accessToken,
            refresh_token=user.refreshToken,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            scopes=GOOGLE_CALENDAR_SCOPES,
            expiry=expiry,
        )

        if creds.expired and creds.refresh_token:
            creds.refresh(GoogleAuthRequest())
            updated = user.model_copy(
                update={
                    "accessToken": creds.token,
                    "refreshToken": creds.refresh_token or user.refreshToken,
                    "tokenExpiryDate": (
                        int(creds.expiry.replace(tzinfo=timezone.utc).timestamp() * 1000)
                        if creds.expiry
                        else user.tokenExpiryDate
                    ),
                    "updatedAt": datetime.now(timezone.utc).isoformat(),
                }
            )
            self._db.upsert_user(updated)

        return build("calendar", "v3", credentials=creds, cache_discovery=False)

    def list_events(
        self,
        user: UserRecord,
        calendar_id: str,
        time_min: Optional[str] = None,
        time_max: Optional[str] = None,
    ) -> list[CalendarEvent]:
        service = self._get_service(user)
        effective_time_min = time_min or (
            datetime.now(timezone.utc) - timedelta(days=30)
        ).isoformat()
        mapped: list[CalendarEvent] = []
        page_token: Optional[str] = None

        for _ in range(5):
            kwargs: dict[str, Any] = {
                "calendarId": calendar_id,
                "singleEvents": True,
                "orderBy": "startTime",
                "maxResults": 250,
                "timeMin": effective_time_min,
            }
            if time_max:
                kwargs["timeMax"] = time_max
            if page_token:
                kwargs["pageToken"] = page_token

            resp = service.events().list(**kwargs).execute()
            for item in resp.get("items", []):
                ev = _map_google_event(item, calendar_id, settings.default_timezone)
                if ev:
                    mapped.append(ev)

            page_token = resp.get("nextPageToken")
            if not page_token:
                break

        return mapped

    def create_event(
        self,
        user: UserRecord,
        calendar_id: str,
        payload: dict[str, Any],
    ) -> CalendarEvent:
        service = self._get_service(user)
        body = {
            "summary": payload["title"],
            "description": payload.get("description"),
            "start": {"dateTime": payload["start"], "timeZone": payload["timeZone"]},
            "end": {"dateTime": payload["end"], "timeZone": payload["timeZone"]},
            "extendedProperties": {
                "shared": {
                    "creatorEmail": payload["creatorEmail"],
                    "creatorName": payload["creatorName"],
                    "userColor": payload["userColor"],
                    "source": payload["source"],
                }
            },
        }
        resp = service.events().insert(calendarId=calendar_id, body=body).execute()
        created = _map_google_event(resp, calendar_id, payload["timeZone"])
        if not created:
            raise RuntimeError("Google Calendar API returned an invalid event object.")
        return created

    def update_event(
        self,
        user: UserRecord,
        calendar_id: str,
        event_id: str,
        patch: dict[str, Any],
    ) -> CalendarEvent:
        service = self._get_service(user)
        body: dict[str, Any] = {}
        if patch.get("title") is not None:
            body["summary"] = patch["title"]
        if patch.get("description") is not None:
            body["description"] = patch["description"]
        if patch.get("start") is not None:
            body["start"] = {"dateTime": patch["start"], "timeZone": patch.get("timeZone")}
        if patch.get("end") is not None:
            body["end"] = {"dateTime": patch["end"], "timeZone": patch.get("timeZone")}

        resp = (
            service.events()
            .patch(calendarId=calendar_id, eventId=event_id, body=body)
            .execute()
        )
        updated = _map_google_event(
            resp, calendar_id, patch.get("timeZone") or settings.default_timezone
        )
        if not updated:
            raise RuntimeError("Google Calendar API returned an invalid updated event.")
        return updated

    def delete_event(self, user: UserRecord, calendar_id: str, event_id: str) -> None:
        service = self._get_service(user)
        service.events().delete(calendarId=calendar_id, eventId=event_id).execute()


class MockCalendarProvider:
    """In-memory mock provider for automated tests and offline DEMO_MOCK_MODE."""

    def __init__(self, db: DatabaseStore) -> None:
        self._db = db

    def list_events(
        self,
        user: UserRecord,
        calendar_id: str,
        time_min: Optional[str] = None,
        time_max: Optional[str] = None,
    ) -> list[CalendarEvent]:
        events = self._db.list_events(calendar_id)
        if not time_min and not time_max:
            return events

        min_ts = datetime.fromisoformat(time_min).timestamp() if time_min else None
        max_ts = datetime.fromisoformat(time_max).timestamp() if time_max else None
        filtered: list[CalendarEvent] = []
        for ev in events:
            s_ts = datetime.fromisoformat(ev.start).timestamp()
            e_ts = datetime.fromisoformat(ev.end).timestamp()
            if min_ts is not None and e_ts <= min_ts:
                continue
            if max_ts is not None and s_ts >= max_ts:
                continue
            filtered.append(ev)
        return filtered

    def create_event(
        self,
        user: UserRecord,
        calendar_id: str,
        payload: dict[str, Any],
    ) -> CalendarEvent:
        event_id = f"evt_{secrets.token_hex(6)}"
        now_iso = datetime.now(timezone.utc).isoformat()
        return CalendarEvent(
            id=event_id,
            googleEventId=event_id,
            calendarId=calendar_id,
            title=payload["title"],
            description=payload.get("description"),
            start=payload["start"],
            end=payload["end"],
            timeZone=payload["timeZone"],
            creatorEmail=payload["creatorEmail"],
            creatorName=payload["creatorName"],
            userColor=payload["userColor"],
            source=payload.get("source", "app"),
            createdAt=now_iso,
            updatedAt=now_iso,
        )

    def update_event(
        self,
        user: UserRecord,
        calendar_id: str,
        event_id: str,
        patch: dict[str, Any],
    ) -> CalendarEvent:
        existing = self._db.get_event_by_id(event_id)
        if not existing:
            raise KeyError(f"Event not found: {event_id}")
        updates = {k: v for k, v in patch.items() if v is not None}
        updates["updatedAt"] = datetime.now(timezone.utc).isoformat()
        return existing.model_copy(update=updates)

    def delete_event(self, user: UserRecord, calendar_id: str, event_id: str) -> None:
        return None
