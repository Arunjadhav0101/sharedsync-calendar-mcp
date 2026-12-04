"use client";

import React from "react";
import { DateTime } from "luxon";
import type { CalendarEvent } from "@/lib/types";

interface CalendarGridProps {
  events: CalendarEvent[];
  viewMode: "day" | "week";
  anchorDate: DateTime; // in active timeZone
  timeZone: string;
  canCreate: boolean;
  onSelectSlot: (dateIso: string, startTime: string) => void;
  onSelectEvent: (event: CalendarEvent) => void;
}

const HOURS = Array.from({ length: 15 }, (_, i) => i + 7); // 07:00 - 21:00
const HOUR_HEIGHT_PX = 56;

export function CalendarGrid({
  events,
  viewMode,
  anchorDate,
  timeZone,
  canCreate,
  onSelectSlot,
  onSelectEvent,
}: CalendarGridProps) {
  const days: DateTime[] =
    viewMode === "day"
      ? [anchorDate.startOf("day")]
      : Array.from({ length: 7 }, (_, idx) =>
          anchorDate.startOf("week").plus({ days: idx })
        );

  const now = DateTime.now().setZone(timeZone);

  const getEventsForDay = (day: DateTime) => {
    const dayStart = day.startOf("day");
    const dayEnd = day.endOf("day");

    return events.filter((ev) => {
      const s = DateTime.fromISO(ev.start, { setZone: true }).setZone(timeZone);
      const e = DateTime.fromISO(ev.end, { setZone: true }).setZone(timeZone);
      return e > dayStart && s < dayEnd;
    });
  };

  return (
    <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
      {/* Header Row */}
      <div
        className="grid border-b border-slate-200 bg-slate-50/80"
        style={{
          gridTemplateColumns: `72px repeat(${days.length}, minmax(120px, 1fr))`,
        }}
      >
        <div className="border-r border-slate-200 px-2 py-3 text-center text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          {DateTime.now().setZone(timeZone).toFormat("ZZZZ")}
        </div>
        {days.map((day) => {
          const isToday = day.hasSame(now, "day");
          return (
            <div
              key={day.toISODate()}
              className={`border-r border-slate-200 px-3 py-2.5 text-center last:border-r-0 ${
                isToday ? "bg-blue-50/70" : ""
              }`}
            >
              <div className="text-xs font-medium uppercase tracking-wide text-slate-500">
                {day.toFormat("ccc")}
              </div>
              <div
                className={`mx-auto mt-0.5 flex h-7 w-7 items-center justify-center rounded-full text-sm font-bold ${
                  isToday ? "bg-blue-600 text-white" : "text-slate-800"
                }`}
              >
                {day.day}
              </div>
            </div>
          );
        })}
      </div>

      {/* Time Grid */}
      <div className="max-h-[680px] overflow-y-auto">
        <div
          className="relative grid"
          style={{
            gridTemplateColumns: `72px repeat(${days.length}, minmax(120px, 1fr))`,
          }}
        >
          {/* Left Hour Axis */}
          <div className="border-r border-slate-200 bg-slate-50/40">
            {HOURS.map((hour) => (
              <div
                key={hour}
                style={{ height: `${HOUR_HEIGHT_PX}px` }}
                className="relative border-b border-slate-100 pr-2 text-right text-[11px] font-medium text-slate-400"
              >
                <span className="-top-2 relative">
                  {DateTime.fromObject({ hour, minute: 0 }).toFormat("h a")}
                </span>
              </div>
            ))}
          </div>

          {/* Day Columns */}
          {days.map((day) => {
            const dayIso = day.toISODate()!;
            const dayEvents = getEventsForDay(day);

            return (
              <div
                key={dayIso}
                className="relative border-r border-slate-200 last:border-r-0"
              >
                {/* Hour Slot Cells */}
                {HOURS.map((hour) => {
                  const isWorkingHour = hour >= 9 && hour < 18;
                  const timeStr = `${String(hour).padStart(2, "0")}:00`;
                  return (
                    <div
                      key={hour}
                      style={{ height: `${HOUR_HEIGHT_PX}px` }}
                      onClick={() => {
                        if (canCreate) onSelectSlot(dayIso, timeStr);
                      }}
                      title={
                        canCreate
                          ? `Click to schedule at ${timeStr} (${timeZone})`
                          : "Sign in with Google to schedule events"
                      }
                      className={`border-b border-slate-100 transition ${
                        isWorkingHour ? "bg-white" : "bg-slate-50/60"
                      } ${canCreate ? "cursor-pointer hover:bg-blue-50/50" : ""}`}
                    />
                  );
                })}

                {/* Rendered Events */}
                {dayEvents.map((ev) => {
                  const s = DateTime.fromISO(ev.start, { setZone: true }).setZone(timeZone);
                  const e = DateTime.fromISO(ev.end, { setZone: true }).setZone(timeZone);

                  const dayStartGrid = day.set({ hour: HOURS[0], minute: 0, second: 0 });
                  const gridEnd = day.set({
                    hour: HOURS[HOURS.length - 1] + 1,
                    minute: 0,
                    second: 0,
                  });

                  const clampedStart = s < dayStartGrid ? dayStartGrid : s;
                  const clampedEnd = e > gridEnd ? gridEnd : e;
                  if (clampedEnd <= clampedStart) return null;

                  const topMinutes = clampedStart.diff(dayStartGrid, "minutes").minutes;
                  const durationMinutes = Math.max(
                    24,
                    clampedEnd.diff(clampedStart, "minutes").minutes
                  );

                  const topPx = (topMinutes / 60) * HOUR_HEIGHT_PX;
                  const heightPx = (durationMinutes / 60) * HOUR_HEIGHT_PX;

                  return (
                    <button
                      key={ev.id}
                      type="button"
                      onClick={(eClick) => {
                        eClick.stopPropagation();
                        onSelectEvent(ev);
                      }}
                      style={{
                        top: `${topPx + 2}px`,
                        height: `${heightPx - 4}px`,
                        borderLeftColor: ev.userColor,
                        backgroundColor: `${ev.userColor}14`,
                      }}
                      className="absolute inset-x-1 z-10 flex flex-col overflow-hidden rounded-lg border border-slate-200/80 border-l-4 px-2 py-1 text-left shadow-sm transition hover:z-20 hover:shadow-md"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="truncate text-xs font-semibold text-slate-900">
                          {ev.title}
                        </span>
                        <span
                          className="shrink-0 rounded px-1 py-0.5 text-[10px] font-semibold text-white"
                          style={{ backgroundColor: ev.userColor }}
                        >
                          {ev.creatorName.split(" ")[0]}
                        </span>
                      </div>
                      <div className="truncate text-[11px] text-slate-600">
                        {s.toFormat("h:mm a")} – {e.toFormat("h:mm a")}
                      </div>
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
