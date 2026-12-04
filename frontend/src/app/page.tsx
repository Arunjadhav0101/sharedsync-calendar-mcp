"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { DateTime } from "luxon";
import {
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  KeyRound,
  LogIn,
  LogOut,
  Plus,
  RefreshCw,
  Users,
} from "lucide-react";
import { CalendarGrid } from "@/components/CalendarGrid";
import { COMMON_TIMEZONES, EventModal } from "@/components/EventModal";
import { McpSetupModal } from "@/components/McpSetupModal";
import {
  createEvent,
  deleteEvent,
  demoLogin,
  fetchAuthConfig,
  fetchCurrentUser,
  fetchEvents,
  getGoogleLoginUrl,
  logout,
  setStoredToken,
  updateEvent,
} from "@/lib/api";
import type { AuthConfig, AuthUser, CalendarEvent } from "@/lib/types";

const POLL_INTERVAL_MS = 4000;

export default function SharedCalendarPage() {
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null);
  const [user, setUser] = useState<AuthUser | null>(null);
  const [mcpToken, setMcpToken] = useState<string | null>(null);
  const [mcpEndpoint, setMcpEndpoint] = useState<string>(
    `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:4000"}/mcp`
  );

  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [syncedAt, setSyncedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [authBannerError, setAuthBannerError] = useState<string | null>(null);

  const [viewMode, setViewMode] = useState<"day" | "week">("week");
  const [timeZone, setTimeZone] = useState("Asia/Kolkata");
  const [anchorDate, setAnchorDate] = useState(() =>
    DateTime.now().setZone("Asia/Kolkata")
  );

  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<"create" | "edit">("create");
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null);
  const [draftDate, setDraftDate] = useState<string | undefined>(undefined);
  const [draftStartTime, setDraftStartTime] = useState<string | undefined>(undefined);
  const [mcpModalOpen, setMcpModalOpen] = useState(false);

  const loadSession = useCallback(async () => {
    const cfg = await fetchAuthConfig().catch(() => null);
    if (cfg) {
      setAuthConfig(cfg);
      if (cfg.defaultTimeZone) {
        setTimeZone(cfg.defaultTimeZone);
        setAnchorDate(DateTime.now().setZone(cfg.defaultTimeZone));
      }
    }
    const me = await fetchCurrentUser();
    if (me) {
      setUser(me.user);
      setMcpToken(me.mcpToken);
      setMcpEndpoint(me.mcpEndpoint);
    } else {
      setUser(null);
      setMcpToken(null);
    }
  }, []);

  const refreshEvents = useCallback(async (showSpinner = false) => {
    if (showSpinner) setSyncing(true);
    try {
      const res = await fetchEvents({ sync: true });
      setEvents(res.events);
      setSyncedAt(res.syncedAt);
      setBannerError(null);
    } catch (err: any) {
      setBannerError(err?.message || "Unable to sync shared calendar events.");
    } finally {
      setLoading(false);
      if (showSpinner) setSyncing(false);
    }
  }, []);

  // Capture OAuth token returned on redirect (?token=...)
  useEffect(() => {
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    const token = url.searchParams.get("token");
    const authError = url.searchParams.get("auth_error");
    if (token) {
      setStoredToken(token);
      setAuthBannerError(null);
      url.searchParams.delete("token");
      window.history.replaceState({}, "", url.toString());
    }
    if (authError) {
      setAuthBannerError(`Google Sign-In failed: ${authError}`);
      url.searchParams.delete("auth_error");
      window.history.replaceState({}, "", url.toString());
    }

    loadSession().then(() => refreshEvents(true));
  }, [loadSession, refreshEvents]);

  // Automatic polling every 4 seconds so external Gemini/Claude/GCal changes reflect live
  useEffect(() => {
    const timer = setInterval(() => {
      refreshEvents(false);
    }, POLL_INTERVAL_MS);
    const onFocus = () => refreshEvents(false);
    window.addEventListener("focus", onFocus);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [refreshEvents]);

  const participants = useMemo(() => {
    const map = new Map<string, { email: string; name: string; color: string }>();
    for (const ev of events) {
      if (!map.has(ev.creatorEmail)) {
        map.set(ev.creatorEmail, {
          email: ev.creatorEmail,
          name: ev.creatorName,
          color: ev.userColor,
        });
      }
    }
    return Array.from(map.values());
  }, [events]);

  const handleSaveEvent = async (payload: {
    id?: string;
    title: string;
    description?: string;
    start: string;
    end: string;
    timeZone: string;
  }) => {
    if (modalMode === "create") {
      await createEvent({
        title: payload.title,
        description: payload.description,
        start: payload.start,
        end: payload.end,
        timeZone: payload.timeZone,
      });
    } else if (payload.id) {
      await updateEvent(payload.id, {
        title: payload.title,
        description: payload.description,
        start: payload.start,
        end: payload.end,
        timeZone: payload.timeZone,
      });
    }
    await refreshEvents(true);
  };

  const handleDeleteEvent = async (id: string) => {
    await deleteEvent(id);
    await refreshEvents(true);
  };

  const handleDemoSwitch = async (email: string, name: string) => {
    const res = await demoLogin(email, name);
    setUser(res.user);
    setMcpToken(res.mcpToken);
    await refreshEvents(true);
  };

  const handleLogout = async () => {
    await logout();
    setUser(null);
    setMcpToken(null);
    await refreshEvents(true);
  };

  const handleStepDate = (direction: -1 | 1) => {
    setAnchorDate((prev) =>
      viewMode === "day" ? prev.plus({ days: direction }) : prev.plus({ weeks: direction })
    );
  };

  const canModify = Boolean(user && user.authType !== "preview");

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Top Navigation */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm">
              <CalendarIcon className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-base font-bold text-slate-900 sm:text-lg">
                SharedSync Calendar
              </h1>
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <span className="inline-flex items-center gap-1">
                  <span className="h-2 w-2 animate-pulse rounded-full bg-emerald-500" />
                  Live Sync (4s)
                </span>
                {syncedAt && (
                  <span>
                    · Updated{" "}
                    {DateTime.fromISO(syncedAt).setZone(timeZone).toFormat("h:mm:ss a")}
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => refreshEvents(true)}
              disabled={syncing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
              Refresh
            </button>

            <button
              type="button"
              onClick={() => setMcpModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
            >
              <KeyRound className="h-3.5 w-3.5" />
              MCP Setup
            </button>

            {canModify ? (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setModalMode("create");
                    setSelectedEvent(null);
                    setDraftDate(anchorDate.toISODate() || undefined);
                    setDraftStartTime("10:00");
                    setModalOpen(true);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-blue-700"
                >
                  <Plus className="h-4 w-4" />
                  New Event
                </button>
                <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-slate-50 px-2.5 py-1.5">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: user?.color || "#2563EB" }}
                  />
                  <span className="max-w-[140px] truncate text-xs font-medium text-slate-800">
                    {user?.email}
                  </span>
                  <button
                    type="button"
                    onClick={handleLogout}
                    title="Sign out"
                    className="rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                  </button>
                </div>
              </>
            ) : (
              <div className="flex items-center gap-2">
                {authConfig?.demoMockMode && (
                  <div className="flex items-center gap-1 rounded-xl border border-amber-200 bg-amber-50 p-1">
                    <button
                      type="button"
                      onClick={() => handleDemoSwitch("usera@demo.local", "User A")}
                      className="rounded-lg px-2 py-1 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                    >
                      Demo User A
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDemoSwitch("userb@demo.local", "User B")}
                      className="rounded-lg px-2 py-1 text-xs font-semibold text-amber-900 hover:bg-amber-100"
                    >
                      Demo User B
                    </button>
                  </div>
                )}
                <a
                  href={getGoogleLoginUrl()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-slate-800"
                >
                  <LogIn className="h-3.5 w-3.5" />
                  Sign in with Google
                </a>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl space-y-4 px-4 py-5 sm:px-6">
        {!canModify && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs text-blue-900">
            <span>
              <strong>Preview Mode:</strong> You are viewing the shared calendar read-only. Sign
              in with Google (User A or User B) to create, edit, or remove events.
            </span>
          </div>
        )}

        {(authBannerError || bannerError) && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-2.5 text-xs font-medium text-red-700">
            {authBannerError || bannerError}
          </div>
        )}

        {/* Controls Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-sm">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setAnchorDate(DateTime.now().setZone(timeZone))}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
            >
              Today
            </button>
            <div className="flex items-center rounded-lg border border-slate-200">
              <button
                type="button"
                onClick={() => handleStepDate(-1)}
                className="p-1.5 text-slate-600 hover:bg-slate-50"
                aria-label="Previous"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => handleStepDate(1)}
                className="border-l border-slate-200 p-1.5 text-slate-600 hover:bg-slate-50"
                aria-label="Next"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>
            <h2 className="ml-1 text-sm font-bold text-slate-900 sm:text-base">
              {viewMode === "day"
                ? anchorDate.toFormat("cccc, LLL d, yyyy")
                : `${anchorDate.startOf("week").toFormat("LLL d")} – ${anchorDate
                    .endOf("week")
                    .toFormat("LLL d, yyyy")}`}
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {/* User Color Legend */}
            {participants.length > 0 && (
              <div className="hidden items-center gap-2 rounded-xl bg-slate-50 px-3 py-1.5 text-xs text-slate-600 md:flex">
                <Users className="h-3.5 w-3.5 text-slate-400" />
                {participants.map((p) => (
                  <span key={p.email} className="inline-flex items-center gap-1 font-medium">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: p.color }}
                    />
                    {p.name}
                  </span>
                ))}
              </div>
            )}

            <select
              value={timeZone}
              onChange={(e) => {
                const nextTz = e.target.value;
                setTimeZone(nextTz);
                setAnchorDate((prev) => prev.setZone(nextTz));
              }}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700"
            >
              {COMMON_TIMEZONES.map((tz) => (
                <option key={tz.value} value={tz.value}>
                  {tz.label}
                </option>
              ))}
            </select>

            <div className="flex rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setViewMode("day")}
                className={`rounded-md px-3 py-1 ${
                  viewMode === "day"
                    ? "bg-white text-slate-900 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Day
              </button>
              <button
                type="button"
                onClick={() => setViewMode("week")}
                className={`rounded-md px-3 py-1 ${
                  viewMode === "week"
                    ? "bg-white text-slate-900 shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Week
              </button>
            </div>
          </div>
        </div>

        {/* Calendar Grid */}
        {loading ? (
          <div className="flex h-96 items-center justify-center rounded-2xl border border-slate-200 bg-white text-sm text-slate-500">
            Loading shared calendar events...
          </div>
        ) : (
          <CalendarGrid
            events={events}
            viewMode={viewMode}
            anchorDate={anchorDate}
            timeZone={timeZone}
            canCreate={canModify}
            onSelectSlot={(dateIso, startStr) => {
              setModalMode("create");
              setSelectedEvent(null);
              setDraftDate(dateIso);
              setDraftStartTime(startStr);
              setModalOpen(true);
            }}
            onSelectEvent={(ev) => {
              setModalMode("edit");
              setSelectedEvent(ev);
              setModalOpen(true);
            }}
          />
        )}
      </main>

      <EventModal
        isOpen={modalOpen}
        mode={modalMode}
        initialEvent={selectedEvent}
        initialDate={draftDate}
        initialStartTime={draftStartTime}
        defaultTimeZone={timeZone}
        readOnly={!canModify}
        onClose={() => setModalOpen(false)}
        onSave={handleSaveEvent}
        onDelete={handleDeleteEvent}
      />

      <McpSetupModal
        isOpen={mcpModalOpen}
        onClose={() => setMcpModalOpen(false)}
        mcpEndpoint={mcpEndpoint}
        mcpToken={mcpToken}
        userEmail={user?.email}
      />
    </div>
  );
}
