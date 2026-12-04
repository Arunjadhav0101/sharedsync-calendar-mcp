from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Literal, Optional

from app.config import pick_color_for_email, settings
from app.models import (
    AuthUserContext,
    CalendarEvent,
    ConflictDetail,
    ConflictLog,
    CreateEventInput,
    UpdateEventInput,
    UserRecord,
)
from app.services.conflict_engine import detect_conflicts, parse_iso_in_zone
from app.services.db import DatabaseStore
from app.services.google_calendar import CalendarProvider


class ConflictDetectedError(Exception):
    def __init__(self, conflict: ConflictDetail) -> None:
        super().__init__(conflict.message)
        self.status_code = 409
        self.conflict = conflict


class NotFoundError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.status_code = 404


class ValidationError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.status_code = 400


class CalendarCoordinator:
    def __init__(
        self,
        db: DatabaseStore,
        calendar_provider: CalendarProvider,
        calendar_id: Optional[str] = None,
    ) -> None:
        self.db = db
        self.calendar_provider = calendar_provider
        self.calendar_id = calendar_id or settings.shared_calendar_id

    def _resolve_acting_user(self, actor: AuthUserContext) -> UserRecord:
        existing = self.db.get_user(actor.email)
        if existing:
            return existing
        return UserRecord(
            email=actor.email.lower(),
            name=actor.name,
            picture=actor.picture,
            color=actor.color or pick_color_for_email(actor.email),
            updatedAt=datetime.now(timezone.utc).isoformat(),
        )

    def _get_preview_sync_user(self) -> Optional[UserRecord]:
        users = self.db.list_users()
        for u in users:
            if u.accessToken or u.refreshToken:
                return u
        return users[0] if users else None

    def sync_and_list_events(
        self,
        actor: Optional[AuthUserContext],
        time_min: Optional[str] = None,
        time_max: Optional[str] = None,
        sync: bool = True,
    ) -> list[CalendarEvent]:
        if sync:
            sync_user = (
                self._resolve_acting_user(actor)
                if actor and actor.authType != "preview"
                else self._get_preview_sync_user()
            )
            if sync_user:
                try:
                    remote_events = self.calendar_provider.list_events(
                        sync_user, self.calendar_id, time_min, time_max
                    )
                    if not time_min and not time_max:
                        return self.db.reconcile_events(self.calendar_id, remote_events)
                    for ev in remote_events:
                        self.db.upsert_event(ev)
                except Exception:
                    if actor and actor.authType != "preview":
                        raise

        cached = self.db.list_events(self.calendar_id)
        if not time_min and not time_max:
            return cached

        min_ts = datetime.fromisoformat(time_min).timestamp() if time_min else None
        max_ts = datetime.fromisoformat(time_max).timestamp() if time_max else None
        filtered: list[CalendarEvent] = []
        for ev in cached:
            s_ts = datetime.fromisoformat(ev.start).timestamp()
            e_ts = datetime.fromisoformat(ev.end).timestamp()
            if min_ts is not None and e_ts <= min_ts:
                continue
            if max_ts is not None and s_ts >= max_ts:
                continue
            filtered.append(ev)
        return filtered

    def check_slot(
        self,
        actor: AuthUserContext,
        start: str,
        end: str,
        time_zone: Optional[str] = None,
        exclude_event_id: Optional[str] = None,
    ) -> ConflictDetail:
        tz = time_zone or settings.default_timezone
        all_events = self.sync_and_list_events(actor, sync=True)
        try:
            return detect_conflicts(
                existing_events=all_events,
                start=start,
                end=end,
                time_zone=tz,
                exclude_event_id=exclude_event_id,
                working_hours_start_hour=settings.working_hours_start_hour,
                working_hours_end_hour=settings.working_hours_end_hour,
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    def create_event(
        self, actor: AuthUserContext, data: CreateEventInput
    ) -> CalendarEvent:
        title = data.title.strip()
        if not title:
            raise ValidationError("Event title is required.")

        tz = data.timeZone or settings.default_timezone
        try:
            s_dt = parse_iso_in_zone(data.start, tz)
            e_dt = parse_iso_in_zone(data.end, tz)
            if e_dt <= s_dt:
                raise ValidationError("End time must be strictly after start time.")
            norm_start = s_dt.isoformat()
            norm_end = e_dt.isoformat()
        except ValidationError:
            raise
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        all_events = self.sync_and_list_events(actor, sync=True)

        conflict = detect_conflicts(
            existing_events=all_events,
            start=norm_start,
            end=norm_end,
            time_zone=tz,
            working_hours_start_hour=settings.working_hours_start_hour,
            working_hours_end_hour=settings.working_hours_end_hour,
        )
        if conflict.hasConflict:
            self._record_conflict(
                actor=actor,
                attempted_title=title,
                requested_start=norm_start,
                requested_end=norm_end,
                time_zone=tz,
                conflict=conflict,
                source="mcp" if data.source == "mcp" else "web",
            )
            raise ConflictDetectedError(conflict)

        acting_user = self._resolve_acting_user(actor)
        created = self.calendar_provider.create_event(
            acting_user,
            self.calendar_id,
            {
                "title": title,
                "description": data.description.strip() if data.description else None,
                "start": norm_start,
                "end": norm_end,
                "timeZone": tz,
                "creatorEmail": acting_user.email,
                "creatorName": acting_user.name,
                "userColor": acting_user.color or pick_color_for_email(acting_user.email),
                "source": data.source,
            },
        )
        return self.db.upsert_event(created)

    def update_event(
        self,
        actor: AuthUserContext,
        event_id: str,
        patch: UpdateEventInput,
        source: Literal["web", "mcp"] = "web",
    ) -> CalendarEvent:
        all_events = self.sync_and_list_events(actor, sync=True)
        existing = next(
            (e for e in all_events if e.id == event_id or e.googleEventId == event_id),
            None,
        ) or self.db.get_event_by_id(event_id)

        if not existing:
            raise NotFoundError(f'Event "{event_id}" not found on the shared calendar.')

        tz = patch.timeZone or existing.timeZone or settings.default_timezone
        raw_start = patch.start if patch.start is not None else existing.start
        raw_end = patch.end if patch.end is not None else existing.end

        try:
            s_dt = parse_iso_in_zone(raw_start, tz)
            e_dt = parse_iso_in_zone(raw_end, tz)
            if e_dt <= s_dt:
                raise ValidationError("End time must be strictly after start time.")
            norm_start = s_dt.isoformat()
            norm_end = e_dt.isoformat()
        except ValidationError:
            raise
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

        next_title = patch.title.strip() if patch.title is not None else existing.title
        if not next_title:
            raise ValidationError("Event title cannot be empty.")

        conflict = detect_conflicts(
            existing_events=all_events,
            start=norm_start,
            end=norm_end,
            time_zone=tz,
            exclude_event_id=existing.id,
            working_hours_start_hour=settings.working_hours_start_hour,
            working_hours_end_hour=settings.working_hours_end_hour,
        )
        if conflict.hasConflict:
            self._record_conflict(
                actor=actor,
                attempted_title=next_title,
                requested_start=norm_start,
                requested_end=norm_end,
                time_zone=tz,
                conflict=conflict,
                source=source,
            )
            raise ConflictDetectedError(conflict)

        acting_user = self._resolve_acting_user(actor)
        next_desc = patch.description if patch.description is not None else existing.description
        updated = self.calendar_provider.update_event(
            acting_user,
            self.calendar_id,
            existing.googleEventId or existing.id,
            {
                "title": next_title,
                "description": next_desc,
                "start": norm_start,
                "end": norm_end,
                "timeZone": tz,
            },
        )

        merged = existing.model_copy(
            update={
                "title": updated.title,
                "description": updated.description,
                "start": updated.start,
                "end": updated.end,
                "timeZone": updated.timeZone,
                "updatedAt": datetime.now(timezone.utc).isoformat(),
            }
        )
        return self.db.upsert_event(merged)

    def delete_event(self, actor: AuthUserContext, event_id: str) -> dict[str, str]:
        all_events = self.sync_and_list_events(actor, sync=True)
        existing = next(
            (e for e in all_events if e.id == event_id or e.googleEventId == event_id),
            None,
        ) or self.db.get_event_by_id(event_id)

        if not existing:
            raise NotFoundError(f'Event "{event_id}" not found on the shared calendar.')

        acting_user = self._resolve_acting_user(actor)
        self.calendar_provider.delete_event(
            acting_user,
            self.calendar_id,
            existing.googleEventId or existing.id,
        )
        self.db.delete_event(existing.id)
        return {"deletedId": existing.id, "title": existing.title}

    def find_matching_events(
        self,
        actor: AuthUserContext,
        query_title: str,
        date_hint: Optional[str] = None,
        time_zone: Optional[str] = None,
    ) -> list[CalendarEvent]:
        tz = time_zone or settings.default_timezone
        events = self.sync_and_list_events(actor, sync=True)
        needle = query_title.strip().lower()

        matches: list[CalendarEvent] = []
        hint_day = parse_iso_in_zone(date_hint, tz).date() if date_hint else None
        for ev in events:
            if needle not in ev.title.lower():
                continue
            if hint_day is not None:
                ev_day = parse_iso_in_zone(ev.start, tz).date()
                if ev_day != hint_day:
                    continue
            matches.append(ev)
        return matches

    def list_conflict_logs(self, limit: int = 50) -> list[ConflictLog]:
        return self.db.list_conflict_logs(limit)

    def _record_conflict(
        self,
        actor: AuthUserContext,
        attempted_title: str,
        requested_start: str,
        requested_end: str,
        time_zone: str,
        conflict: ConflictDetail,
        source: Literal["web", "mcp", "api"],
    ) -> None:
        log = ConflictLog(
            id=f"cfl_{secrets.token_hex(6)}",
            attemptedByEmail=actor.email,
            attemptedByName=actor.name,
            attemptedTitle=attempted_title,
            requestedStart=requested_start,
            requestedEnd=requested_end,
            timeZone=time_zone,
            conflictingEvents=conflict.conflictingEvents,
            suggestedSlots=conflict.suggestedSlots,
            source=source,
            createdAt=datetime.now(timezone.utc).isoformat(),
        )
        self.db.add_conflict_log(log)
