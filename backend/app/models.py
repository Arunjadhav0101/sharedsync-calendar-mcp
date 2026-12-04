from typing import Literal, Optional
from pydantic import BaseModel, Field


class UserRecord(BaseModel):
    email: str
    name: str
    picture: Optional[str] = None
    color: str
    accessToken: Optional[str] = None
    refreshToken: Optional[str] = None
    tokenExpiryDate: Optional[int] = None
    updatedAt: str


class CalendarEvent(BaseModel):
    id: str
    googleEventId: Optional[str] = None
    calendarId: str
    title: str
    description: Optional[str] = None
    start: str
    end: str
    timeZone: str
    creatorEmail: str
    creatorName: str
    userColor: str
    isAllDay: Optional[bool] = False
    source: Literal["app", "google_calendar", "mcp"] = "app"
    createdAt: str
    updatedAt: str


class ConflictingEventInfo(BaseModel):
    id: str
    title: str
    creatorEmail: str
    creatorName: str
    start: str
    end: str
    formattedRange: str


class AlternativeSlot(BaseModel):
    start: str
    end: str
    timeZone: str
    label: str
    sameDay: bool


class ConflictDetail(BaseModel):
    hasConflict: bool
    conflictingEvents: list[ConflictingEventInfo]
    suggestedSlots: list[AlternativeSlot]
    message: str


class ConflictLog(BaseModel):
    id: str
    attemptedByEmail: str
    attemptedByName: str
    attemptedTitle: str
    requestedStart: str
    requestedEnd: str
    timeZone: str
    conflictingEvents: list[ConflictingEventInfo]
    suggestedSlots: list[AlternativeSlot]
    source: Literal["web", "mcp", "api"] = "web"
    createdAt: str


class CreateEventInput(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    start: str = Field(..., min_length=1)
    end: str = Field(..., min_length=1)
    timeZone: Optional[str] = None
    source: Literal["app", "mcp"] = "app"


class UpdateEventInput(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    start: Optional[str] = None
    end: Optional[str] = None
    timeZone: Optional[str] = None


class CheckSlotInput(BaseModel):
    start: str = Field(..., min_length=1)
    end: str = Field(..., min_length=1)
    timeZone: Optional[str] = None
    excludeEventId: Optional[str] = None


class DemoLoginInput(BaseModel):
    email: str = Field(..., min_length=1)
    name: Optional[str] = None


class AuthUserContext(BaseModel):
    email: str
    name: str
    picture: Optional[str] = None
    color: str
    authType: Literal["session", "mcp", "preview", "demo"]
