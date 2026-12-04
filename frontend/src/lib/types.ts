export interface CalendarEvent {
  id: string;
  googleEventId?: string;
  calendarId: string;
  title: string;
  description?: string;
  start: string;
  end: string;
  timeZone: string;
  creatorEmail: string;
  creatorName: string;
  userColor: string;
  isAllDay?: boolean;
  source: "app" | "google_calendar" | "mcp";
  createdAt: string;
  updatedAt: string;
}

export interface ConflictingEventInfo {
  id: string;
  title: string;
  creatorEmail: string;
  creatorName: string;
  start: string;
  end: string;
  formattedRange: string;
}

export interface AlternativeSlot {
  start: string;
  end: string;
  timeZone: string;
  label: string;
  sameDay: boolean;
}

export interface ConflictResponse {
  error: "conflict_detected";
  hasConflict: boolean;
  conflictingEvents: ConflictingEventInfo[];
  suggestedSlots: AlternativeSlot[];
  message: string;
}

export interface AuthUser {
  email: string;
  name: string;
  picture?: string;
  color: string;
  authType: "session" | "mcp" | "preview" | "demo";
}

export interface AuthConfig {
  googleOAuthConfigured: boolean;
  demoMockMode: boolean;
  allowPublicPreview: boolean;
  sharedCalendarId: string;
  defaultTimeZone: string;
}
