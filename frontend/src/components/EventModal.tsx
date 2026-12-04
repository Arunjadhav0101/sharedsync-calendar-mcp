"use client";

import React, { useEffect, useState } from "react";
import { DateTime } from "luxon";
import { AlertTriangle, Calendar, Clock, Trash2, X, CheckCircle2 } from "lucide-react";
import type { AlternativeSlot, CalendarEvent, ConflictResponse } from "@/lib/types";

export const COMMON_TIMEZONES = [
  { value: "Asia/Kolkata", label: "Asia/Kolkata (IST, UTC+5:30)" },
  { value: "UTC", label: "UTC (Coordinated Universal Time)" },
  { value: "America/New_York", label: "America/New_York (ET)" },
  { value: "America/Los_Angeles", label: "America/Los_Angeles (PT)" },
  { value: "Europe/London", label: "Europe/London (UK)" },
  { value: "Asia/Singapore", label: "Asia/Singapore (SGT)" },
];

interface EventModalProps {
  isOpen: boolean;
  mode: "create" | "edit";
  initialEvent?: CalendarEvent | null;
  initialDate?: string; // YYYY-MM-DD
  initialStartTime?: string; // HH:mm
  defaultTimeZone: string;
  readOnly?: boolean;
  onClose: () => void;
  onSave: (payload: {
    id?: string;
    title: string;
    description?: string;
    start: string;
    end: string;
    timeZone: string;
  }) => Promise<void>;
  onDelete?: (id: string) => Promise<void>;
}

export function EventModal({
  isOpen,
  mode,
  initialEvent,
  initialDate,
  initialStartTime,
  defaultTimeZone,
  readOnly = false,
  onClose,
  onSave,
  onDelete,
}: EventModalProps) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [date, setDate] = useState("");
  const [startTime, setStartTime] = useState("10:00");
  const [endTime, setEndTime] = useState("11:00");
  const [timeZone, setTimeZone] = useState(defaultTimeZone);
  const [submitting, setSubmitting] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [conflict, setConflict] = useState<ConflictResponse | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setErrorMsg(null);
    setConflict(null);

    if (mode === "edit" && initialEvent) {
      const tz = initialEvent.timeZone || defaultTimeZone;
      const s = DateTime.fromISO(initialEvent.start, { setZone: true }).setZone(tz);
      const e = DateTime.fromISO(initialEvent.end, { setZone: true }).setZone(tz);
      setTitle(initialEvent.title);
      setDescription(initialEvent.description || "");
      setDate(s.toISODate() || DateTime.now().setZone(tz).toISODate()!);
      setStartTime(s.toFormat("HH:mm"));
      setEndTime(e.toFormat("HH:mm"));
      setTimeZone(tz);
    } else {
      const tz = defaultTimeZone;
      const d = initialDate || DateTime.now().setZone(tz).toISODate()!;
      const st = initialStartTime || "10:00";
      const parsedStart = DateTime.fromFormat(`${d} ${st}`, "yyyy-MM-dd HH:mm", { zone: tz });
      const parsedEnd = parsedStart.plus({ hours: 1 });
      setTitle("");
      setDescription("");
      setDate(d);
      setStartTime(parsedStart.toFormat("HH:mm"));
      setEndTime(parsedEnd.toFormat("HH:mm"));
      setTimeZone(tz);
    }
  }, [isOpen, mode, initialEvent, initialDate, initialStartTime, defaultTimeZone]);

  if (!isOpen) return null;

  const buildIsoRange = (d: string, st: string, et: string, tz: string) => {
    const startDt = DateTime.fromFormat(`${d} ${st}`, "yyyy-MM-dd HH:mm", { zone: tz });
    const endDt = DateTime.fromFormat(`${d} ${et}`, "yyyy-MM-dd HH:mm", { zone: tz });
    if (!startDt.isValid || !endDt.isValid) {
      throw new Error("Please enter a valid date and time.");
    }
    if (endDt <= startDt) {
      throw new Error("End time must be after start time.");
    }
    return { start: startDt.toISO()!, end: endDt.toISO()! };
  };

  const submitRange = async (startIso: string, endIso: string, tz: string) => {
    setSubmitting(true);
    setErrorMsg(null);
    setConflict(null);
    try {
      await onSave({
        id: initialEvent?.id,
        title: title.trim(),
        description: description.trim() || undefined,
        start: startIso,
        end: endIso,
        timeZone: tz,
      });
      onClose();
    } catch (err: any) {
      if (err?.status === 409 && err?.payload?.error === "conflict_detected") {
        setConflict(err.payload as ConflictResponse);
      } else {
        setErrorMsg(err?.message || "Failed to save event.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) {
      setErrorMsg("Event title is required.");
      return;
    }
    try {
      const { start, end } = buildIsoRange(date, startTime, endTime, timeZone);
      await submitRange(start, end, timeZone);
    } catch (err: any) {
      setErrorMsg(err?.message || "Invalid event date/time.");
    }
  };

  const handlePickAlternative = async (slot: AlternativeSlot) => {
    const s = DateTime.fromISO(slot.start, { setZone: true }).setZone(slot.timeZone);
    const e = DateTime.fromISO(slot.end, { setZone: true }).setZone(slot.timeZone);
    setDate(s.toISODate() || date);
    setStartTime(s.toFormat("HH:mm"));
    setEndTime(e.toFormat("HH:mm"));
    setTimeZone(slot.timeZone);

    if (!title.trim()) {
      setConflict(null);
      setErrorMsg("Slot selected. Enter an event title and click Save.");
      return;
    }
    await submitRange(slot.start, slot.end, slot.timeZone);
  };

  const handleDelete = async () => {
    if (!initialEvent || !onDelete) return;
    setDeleting(true);
    setErrorMsg(null);
    try {
      await onDelete(initialEvent.id);
      onClose();
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to delete event.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <Calendar className="h-5 w-5 text-blue-600" />
            <h2 className="text-lg font-semibold text-slate-900">
              {readOnly
                ? "Event Details (Read-Only)"
                : mode === "create"
                  ? "Schedule Shared Event"
                  : "Edit Shared Event"}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-600"
            aria-label="Close modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-6 py-5">
          {mode === "edit" && initialEvent && (
            <div className="flex items-center justify-between rounded-xl bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
              <div className="flex items-center gap-2">
                <span
                  className="inline-block h-2.5 w-2.5 rounded-full"
                  style={{ backgroundColor: initialEvent.userColor }}
                />
                <span>
                  Booked by <strong className="text-slate-800">{initialEvent.creatorName}</strong> (
                  {initialEvent.creatorEmail})
                </span>
              </div>
              <span className="rounded-md bg-slate-200/70 px-2 py-0.5 font-medium uppercase tracking-wide text-slate-700">
                {initialEvent.source === "mcp"
                  ? "AI MCP"
                  : initialEvent.source === "google_calendar"
                    ? "Google Cal"
                    : "Web UI"}
              </span>
            </div>
          )}

          {conflict && (
            <div className="rounded-xl border border-amber-300 bg-amber-50 p-4">
              <div className="flex items-start gap-2.5">
                <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
                <div className="space-y-2 text-sm">
                  <p className="font-semibold text-amber-900">
                    Scheduling Conflict Detected
                  </p>
                  <p className="text-amber-800">{conflict.message}</p>

                  {conflict.conflictingEvents.length > 0 && (
                    <ul className="space-y-1 rounded-lg bg-white/80 p-2.5 text-xs text-slate-700">
                      {conflict.conflictingEvents.map((ce) => (
                        <li key={ce.id}>
                          <strong>{ce.title}</strong> — held by{" "}
                          <span className="font-medium">{ce.creatorName}</span> ({ce.creatorEmail}) ·{" "}
                          {ce.formattedRange}
                        </li>
                      ))}
                    </ul>
                  )}

                  {conflict.suggestedSlots.length > 0 && (
                    <div className="pt-1">
                      <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-amber-900">
                        Available Alternative Slots (Click to Book):
                      </p>
                      <div className="flex flex-col gap-1.5">
                        {conflict.suggestedSlots.map((slot, idx) => (
                          <button
                            key={`${slot.start}-${idx}`}
                            type="button"
                            disabled={submitting || readOnly}
                            onClick={() => handlePickAlternative(slot)}
                            className="flex items-center justify-between rounded-lg border border-emerald-300 bg-white px-3 py-2 text-left text-xs font-medium text-emerald-900 transition hover:bg-emerald-50 disabled:opacity-50"
                          >
                            <span className="flex items-center gap-1.5">
                              <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                              {slot.label}
                            </span>
                            <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                              {slot.sameDay ? "Same Day · Book" : "Next Day · Book"}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-700">
              {errorMsg}
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">
              Event Title
            </label>
            <input
              type="text"
              value={title}
              disabled={readOnly}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., Design Sync with Team"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none focus:ring-2 focus:ring-blue-500/20 disabled:bg-slate-50"
              required
            />
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Date
              </label>
              <input
                type="date"
                value={date}
                disabled={readOnly}
                onChange={(e) => setDate(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
                required
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                Start Time
              </label>
              <div className="relative">
                <input
                  type="time"
                  value={startTime}
                  disabled={readOnly}
                  onChange={(e) => setStartTime(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
                  required
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">
                End Time
              </label>
              <input
                type="time"
                value={endTime}
                disabled={readOnly}
                onChange={(e) => setEndTime(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
                required
              />
            </div>
          </div>

          <div>
            <label className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-slate-600">
              <Clock className="h-3.5 w-3.5" />
              Time Zone
            </label>
            <select
              value={timeZone}
              disabled={readOnly}
              onChange={(e) => setTimeZone(e.target.value)}
              className="w-full rounded-xl border border-slate-300 bg-white px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
            >
              {COMMON_TIMEZONES.map((tz) => (
                <option key={tz.value} value={tz.value}>
                  {tz.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-semibold uppercase tracking-wide text-slate-600">
              Description (Optional)
            </label>
            <textarea
              rows={2}
              value={description}
              disabled={readOnly}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Agenda, meeting link, or notes..."
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm text-slate-900 focus:border-blue-500 focus:outline-none disabled:bg-slate-50"
            />
          </div>

          <div className="flex items-center justify-between border-t border-slate-100 pt-4">
            {mode === "edit" && initialEvent && !readOnly && onDelete ? (
              <button
                type="button"
                onClick={handleDelete}
                disabled={deleting || submitting}
                className="inline-flex items-center gap-1.5 rounded-xl border border-red-200 px-3.5 py-2 text-sm font-medium text-red-600 hover:bg-red-50 disabled:opacity-50"
              >
                <Trash2 className="h-4 w-4" />
                {deleting ? "Deleting..." : "Delete Event"}
              </button>
            ) : (
              <div />
            )}

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                {readOnly ? "Close" : "Cancel"}
              </button>
              {!readOnly && (
                <button
                  type="submit"
                  disabled={submitting || deleting}
                  className="rounded-xl bg-blue-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-50"
                >
                  {submitting
                    ? "Checking & Saving..."
                    : mode === "create"
                      ? "Create Event"
                      : "Save Changes"}
                </button>
              )}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
