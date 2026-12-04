from __future__ import annotations

import re
from datetime import datetime
from typing import Optional, Protocol
from urllib.parse import quote, unquote

from pymongo import ASCENDING, DESCENDING, MongoClient

from app.models import CalendarEvent, ConflictLog, UserRecord


class DatabaseStore(Protocol):
    def get_user(self, email: str) -> Optional[UserRecord]: ...
    def upsert_user(self, user: UserRecord) -> UserRecord: ...
    def list_users(self) -> list[UserRecord]: ...
    def list_events(self, calendar_id: str) -> list[CalendarEvent]: ...
    def get_event_by_id(self, event_id: str) -> Optional[CalendarEvent]: ...
    def upsert_event(self, event: CalendarEvent) -> CalendarEvent: ...
    def reconcile_events(
        self, calendar_id: str, synced_events: list[CalendarEvent]
    ) -> list[CalendarEvent]: ...
    def delete_event(self, event_id: str) -> bool: ...
    def add_conflict_log(self, log: ConflictLog) -> ConflictLog: ...
    def list_conflict_logs(self, limit: int = 50) -> list[ConflictLog]: ...


class InMemoryDatabaseStore:
    """Thread-safe-enough in-memory store for automated tests and DEMO_MOCK_MODE."""

    def __init__(self) -> None:
        self._users: dict[str, UserRecord] = {}
        self._events: dict[str, CalendarEvent] = {}
        self._conflict_logs: list[ConflictLog] = []

    def get_user(self, email: str) -> Optional[UserRecord]:
        return self._users.get(email.lower())

    def upsert_user(self, user: UserRecord) -> UserRecord:
        normalized = user.model_copy(update={"email": user.email.lower()})
        self._users[normalized.email] = normalized
        return normalized

    def list_users(self) -> list[UserRecord]:
        return list(self._users.values())

    def list_events(self, calendar_id: str) -> list[CalendarEvent]:
        events = [e for e in self._events.values() if e.calendarId == calendar_id]
        return sorted(events, key=lambda e: datetime.fromisoformat(e.start).timestamp())

    def get_event_by_id(self, event_id: str) -> Optional[CalendarEvent]:
        for ev in self._events.values():
            if ev.id == event_id or ev.googleEventId == event_id:
                return ev
        return None

    def upsert_event(self, event: CalendarEvent) -> CalendarEvent:
        self._events[event.id] = event
        return event

    def reconcile_events(
        self, calendar_id: str, synced_events: list[CalendarEvent]
    ) -> list[CalendarEvent]:
        synced_ids = {e.id for e in synced_events}
        stale_ids = [
            eid
            for eid, existing in self._events.items()
            if existing.calendarId == calendar_id and eid not in synced_ids
        ]
        for eid in stale_ids:
            del self._events[eid]

        for ev in synced_events:
            prev = self._events.get(ev.id)
            if prev:
                merged = prev.model_copy(update=ev.model_dump())
                self._events[ev.id] = merged
            else:
                self._events[ev.id] = ev

        return self.list_events(calendar_id)

    def delete_event(self, event_id: str) -> bool:
        existing = self.get_event_by_id(event_id)
        if not existing:
            return False
        self._events.pop(existing.id, None)
        return True

    def add_conflict_log(self, log: ConflictLog) -> ConflictLog:
        self._conflict_logs.insert(0, log)
        if len(self._conflict_logs) > 200:
            self._conflict_logs = self._conflict_logs[:200]
        return log

    def list_conflict_logs(self, limit: int = 50) -> list[ConflictLog]:
        return self._conflict_logs[:limit]


_cached_mongo_clients: dict[str, MongoClient] = {}


def sanitize_mongo_uri(uri: str) -> str:
    """Escapes username and password in a MongoDB URI per RFC 3986 if unescaped."""
    trimmed = uri.strip()
    match = re.match(r"^(mongodb(?:\+srv)?://)(.+)$", trimmed)
    if not match:
        return trimmed

    scheme, rest = match.groups()
    if "@" not in rest:
        return trimmed

    userinfo, host_and_path = rest.rsplit("@", 1)
    if ":" in userinfo:
        username, password = userinfo.split(":", 1)
        safe_user = quote(unquote(username), safe="")
        safe_pass = quote(unquote(password), safe="")
        return f"{scheme}{safe_user}:{safe_pass}@{host_and_path}"

    safe_user = quote(unquote(userinfo), safe="")
    return f"{scheme}{safe_user}@{host_and_path}"


class MongoDatabaseStore:
    """MongoDB Atlas DatabaseStore with connection caching for serverless/cloud deployments."""

    def __init__(self, uri: str, db_name: str = "shared_calendar") -> None:
        self._uri = sanitize_mongo_uri(uri)
        self._db_name = db_name
        self._indexes_ready = False

    def _get_db(self):
        client = _cached_mongo_clients.get(self._uri)
        if client is None:
            client = MongoClient(
                self._uri,
                maxPoolSize=10,
                serverSelectionTimeoutMS=5000,
            )
            _cached_mongo_clients[self._uri] = client
        db = client[self._db_name]
        if not self._indexes_ready:
            self._indexes_ready = True
            try:
                db["users"].create_index([("email", ASCENDING)], unique=True)
                db["events"].create_index([("id", ASCENDING)], unique=True)
                db["events"].create_index([("calendarId", ASCENDING), ("start", ASCENDING)])
                db["conflict_logs"].create_index([("createdAt", DESCENDING)])
            except Exception:
                pass
        return db

    def get_user(self, email: str) -> Optional[UserRecord]:
        doc = self._get_db()["users"].find_one({"email": email.lower()}, {"_id": 0})
        return UserRecord(**doc) if doc else None

    def upsert_user(self, user: UserRecord) -> UserRecord:
        normalized = user.model_copy(update={"email": user.email.lower()})
        self._get_db()["users"].update_one(
            {"email": normalized.email},
            {"$set": normalized.model_dump()},
            upsert=True,
        )
        return normalized

    def list_users(self) -> list[UserRecord]:
        docs = self._get_db()["users"].find({}, {"_id": 0})
        return [UserRecord(**d) for d in docs]

    def list_events(self, calendar_id: str) -> list[CalendarEvent]:
        docs = list(self._get_db()["events"].find({"calendarId": calendar_id}, {"_id": 0}))
        events = [CalendarEvent(**d) for d in docs]
        return sorted(events, key=lambda e: datetime.fromisoformat(e.start).timestamp())

    def get_event_by_id(self, event_id: str) -> Optional[CalendarEvent]:
        doc = self._get_db()["events"].find_one(
            {"$or": [{"id": event_id}, {"googleEventId": event_id}]},
            {"_id": 0},
        )
        return CalendarEvent(**doc) if doc else None

    def upsert_event(self, event: CalendarEvent) -> CalendarEvent:
        self._get_db()["events"].update_one(
            {"id": event.id},
            {"$set": event.model_dump()},
            upsert=True,
        )
        return event

    def reconcile_events(
        self, calendar_id: str, synced_events: list[CalendarEvent]
    ) -> list[CalendarEvent]:
        col = self._get_db()["events"]
        synced_ids = [e.id for e in synced_events]
        if not synced_ids:
            col.delete_many({"calendarId": calendar_id})
        else:
            col.delete_many({"calendarId": calendar_id, "id": {"$nin": synced_ids}})
            for ev in synced_events:
                col.update_one({"id": ev.id}, {"$set": ev.model_dump()}, upsert=True)
        return self.list_events(calendar_id)

    def delete_event(self, event_id: str) -> bool:
        res = self._get_db()["events"].delete_one(
            {"$or": [{"id": event_id}, {"googleEventId": event_id}]}
        )
        return res.deleted_count > 0

    def add_conflict_log(self, log: ConflictLog) -> ConflictLog:
        self._get_db()["conflict_logs"].insert_one(log.model_dump())
        return log

    def list_conflict_logs(self, limit: int = 50) -> list[ConflictLog]:
        docs = (
            self._get_db()["conflict_logs"]
            .find({}, {"_id": 0})
            .sort("createdAt", DESCENDING)
            .limit(limit)
        )
        return [ConflictLog(**d) for d in docs]


def create_database_store(mongodb_uri: str) -> DatabaseStore:
    if mongodb_uri and mongodb_uri.strip():
        return MongoDatabaseStore(mongodb_uri)
    return InMemoryDatabaseStore()
