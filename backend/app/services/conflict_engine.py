from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models import (
    AlternativeSlot,
    CalendarEvent,
    ConflictDetail,
    ConflictingEventInfo,
)


def get_zone(time_zone: str) -> ZoneInfo:
    """Validates and returns an IANA ZoneInfo instance."""
    try:
        return ZoneInfo(time_zone)
    except (ZoneInfoNotFoundError, ValueError, KeyError) as exc:
        raise ValueError(f"Invalid IANA timezone: {time_zone}") from exc


def parse_iso_in_zone(iso_str: str, target_zone: str) -> datetime:
    """
    Parses an ISO-8601 timestamp string and converts it to target_zone.
    Naive timestamps are interpreted in target_zone.
    """
    zone = get_zone(target_zone)
    raw = iso_str.strip()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid ISO timestamp: {iso_str}") from exc

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=zone)
    return parsed.astimezone(zone)


def format_time_12h(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def format_time_range(start_dt: datetime, end_dt: datetime, time_zone: str) -> str:
    """Formats an interval cleanly for UI banners and AI voice/text responses."""
    zone = get_zone(time_zone)
    s = start_dt.astimezone(zone)
    e = end_dt.astimezone(zone)
    tz_abbr = s.tzname() or time_zone

    if s.date() == e.date():
        day_label = s.strftime("%a, %b ") + str(s.day)
        return f"{day_label}, {format_time_12h(s)} – {format_time_12h(e)} ({tz_abbr})"

    s_label = s.strftime("%a, %b ") + str(s.day) + f", {format_time_12h(s)}"
    e_label = e.strftime("%a, %b ") + str(e.day) + f", {format_time_12h(e)}"
    return f"{s_label} – {e_label} ({tz_abbr})"


def intervals_overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    """
    Half-open interval overlap check [a_start, a_end) vs [b_start, b_end).
    Exact back-to-back boundaries (14:00-15:00 and 15:00-16:00) return False.
    """
    return a_start < b_end and b_start < a_end


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda iv: iv[0])
    merged: list[list[int]] = [[ordered[0][0], ordered[0][1]]]
    for s, e in ordered[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged]


def compute_alternative_slots(
    existing_events: list[CalendarEvent],
    requested_start: datetime,
    duration_ms: int,
    time_zone: str,
    exclude_event_id: Optional[str] = None,
    working_hours_start_hour: int = 9,
    working_hours_end_hour: int = 18,
    max_suggestions: int = 4,
    now_ms: int = 0,
) -> list[AlternativeSlot]:
    """
    Computes at least 2 available alternative slots on the same day within working hours
    (default 09:00-18:00 local time), sorted closest to the requested start time.
    Falls back to subsequent days if fewer than 2 slots exist on the requested day.
    """
    zone = get_zone(time_zone)
    max_suggestions = max(2, max_suggestions)

    busy_intervals: list[tuple[int, int]] = []
    for ev in existing_events:
        if exclude_event_id and (
            ev.id == exclude_event_id or ev.googleEventId == exclude_event_id
        ):
            continue
        s_ms = int(parse_iso_in_zone(ev.start, time_zone).timestamp() * 1000)
        e_ms = int(parse_iso_in_zone(ev.end, time_zone).timestamp() * 1000)
        if e_ms > s_ms:
            busy_intervals.append((s_ms, e_ms))

    requested_start_ms = int(requested_start.timestamp() * 1000)
    candidates: list[tuple[bool, int, int, AlternativeSlot]] = []
    seen_starts: set[int] = set()
    step_ms = 30 * 60 * 1000

    for day_offset in range(0, 4):
        if day_offset > 0 and len(candidates) >= 2:
            break

        target_day = (requested_start + timedelta(days=day_offset)).astimezone(zone).date()
        work_start = datetime(
            target_day.year,
            target_day.month,
            target_day.day,
            working_hours_start_hour,
            0,
            0,
            tzinfo=zone,
        )
        work_end = datetime(
            target_day.year,
            target_day.month,
            target_day.day,
            working_hours_end_hour,
            0,
            0,
            tzinfo=zone,
        )

        window_start_ms = max(int(work_start.timestamp() * 1000), now_ms)
        window_end_ms = int(work_end.timestamp() * 1000)
        if window_end_ms - window_start_ms < duration_ms:
            continue

        day_busy = _merge_intervals(
            [
                (max(s, window_start_ms), min(e, window_end_ms))
                for s, e in busy_intervals
                if intervals_overlap(s, e, window_start_ms, window_end_ms)
            ]
        )

        free_gaps: list[tuple[int, int]] = []
        cursor = window_start_ms
        for b_start, b_end in day_busy:
            if b_start > cursor:
                free_gaps.append((cursor, b_start))
            cursor = max(cursor, b_end)
        if cursor < window_end_ms:
            free_gaps.append((cursor, window_end_ms))

        for gap_start, gap_end in free_gaps:
            if gap_end - gap_start < duration_ms:
                continue

            try_starts: list[int] = [gap_start]
            first_half_hour = int(math.ceil(gap_start / step_ms) * step_ms)
            t = first_half_hour
            while t + duration_ms <= gap_end:
                try_starts.append(t)
                t += step_ms

            for cand_start_ms in try_starts:
                if cand_start_ms + duration_ms > gap_end or cand_start_ms in seen_starts:
                    continue
                seen_starts.add(cand_start_ms)

                cand_start_dt = datetime.fromtimestamp(cand_start_ms / 1000, tz=zone)
                cand_end_dt = datetime.fromtimestamp(
                    (cand_start_ms + duration_ms) / 1000, tz=zone
                )
                slot = AlternativeSlot(
                    start=cand_start_dt.isoformat(),
                    end=cand_end_dt.isoformat(),
                    timeZone=time_zone,
                    label=format_time_range(cand_start_dt, cand_end_dt, time_zone),
                    sameDay=(day_offset == 0),
                )
                candidates.append(
                    (
                        day_offset == 0,
                        abs(cand_start_ms - requested_start_ms),
                        cand_start_ms,
                        slot,
                    )
                )

    # Sort: sameDay first, then closest to requested start time, then chronological
    candidates.sort(key=lambda item: (not item[0], item[1], item[2]))

    selected: list[AlternativeSlot] = []
    min_spacing = min(duration_ms, 30 * 60 * 1000)

    for _, _, cand_start_ms, slot in candidates:
        if len(selected) >= max_suggestions:
            break
        too_close = any(
            abs(int(datetime.fromisoformat(s.start).timestamp() * 1000) - cand_start_ms)
            < min_spacing
            for s in selected
        )
        if not too_close:
            selected.append(slot)

    if len(selected) < 2:
        chosen_starts = {s.start for s in selected}
        for _, _, _, slot in candidates:
            if len(selected) >= min(max_suggestions, 2):
                break
            if slot.start not in chosen_starts:
                selected.append(slot)
                chosen_starts.add(slot.start)

    return selected


def detect_conflicts(
    existing_events: list[CalendarEvent],
    start: str,
    end: str,
    time_zone: str = "UTC",
    exclude_event_id: Optional[str] = None,
    working_hours_start_hour: int = 9,
    working_hours_end_hour: int = 18,
    max_suggestions: int = 4,
    now_ms: int = 0,
) -> ConflictDetail:
    """
    Evaluates a proposed time range against all existing shared calendar events.
    Returns conflict status, owners of conflicting slots, and >= 2 alternative slots.
    """
    zone = get_zone(time_zone)
    req_start = parse_iso_in_zone(start, time_zone)
    req_end = parse_iso_in_zone(end, time_zone)
    req_start_ms = int(req_start.timestamp() * 1000)
    req_end_ms = int(req_end.timestamp() * 1000)

    if req_end_ms <= req_start_ms:
        raise ValueError("Event end time must be strictly after start time.")

    conflicting: list[ConflictingEventInfo] = []

    for ev in existing_events:
        if exclude_event_id and (
            ev.id == exclude_event_id or ev.googleEventId == exclude_event_id
        ):
            continue

        ev_start_dt = parse_iso_in_zone(ev.start, time_zone)
        ev_end_dt = parse_iso_in_zone(ev.end, time_zone)
        ev_start_ms = int(ev_start_dt.timestamp() * 1000)
        ev_end_ms = int(ev_end_dt.timestamp() * 1000)

        if intervals_overlap(req_start_ms, req_end_ms, ev_start_ms, ev_end_ms):
            conflicting.append(
                ConflictingEventInfo(
                    id=ev.id,
                    title=ev.title,
                    creatorEmail=ev.creatorEmail,
                    creatorName=ev.creatorName,
                    start=ev_start_dt.astimezone(zone).isoformat(),
                    end=ev_end_dt.astimezone(zone).isoformat(),
                    formattedRange=format_time_range(ev_start_dt, ev_end_dt, time_zone),
                )
            )

    if not conflicting:
        return ConflictDetail(
            hasConflict=False,
            conflictingEvents=[],
            suggestedSlots=[],
            message="No conflicts detected.",
        )

    duration_ms = req_end_ms - req_start_ms
    suggested_slots = compute_alternative_slots(
        existing_events=existing_events,
        requested_start=req_start,
        duration_ms=duration_ms,
        time_zone=time_zone,
        exclude_event_id=exclude_event_id,
        working_hours_start_hour=working_hours_start_hour,
        working_hours_end_hour=working_hours_end_hour,
        max_suggestions=max_suggestions,
        now_ms=now_ms,
    )

    primary = conflicting[0]
    message = (
        f"Time slot overlaps with {primary.creatorName} ({primary.creatorEmail})'s event "
        f'"{primary.title}" from {primary.formattedRange}.'
    )

    return ConflictDetail(
        hasConflict=True,
        conflictingEvents=conflicting,
        suggestedSlots=suggested_slots,
        message=message,
    )
