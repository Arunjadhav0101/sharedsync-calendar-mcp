---
name: shared-calendar-scheduler
description: Manage a multi-user shared Google Calendar via the Shared Calendar MCP server. Supports voice and text commands to list, add, edit/reschedule, and remove events with real-time timezone-aware conflict detection and interactive alternative slot booking.
---

# Shared Calendar Scheduler Skill

Use this skill whenever the user asks to view, schedule, reschedule/move, check availability for, or cancel/remove meetings or events on the **Shared Google Calendar**.

## Connected MCP Tools

You have access to these tools on the `shared-calendar` MCP server:

1. `list_events` — List events from the shared Google Calendar for a date range and timezone.
2. `check_availability` — Check whether a proposed time range is free before booking.
3. `add_event` — Create a new event on the shared Google Calendar (automatically enforces cross-user conflict detection).
4. `edit_event` — Update or reschedule an existing event (supports `eventId` or `matchTitle` + `matchDate`).
5. `remove_event` — Delete/cancel an existing event (supports `eventId` or `matchTitle` + `matchDate`).

## Core Rules

1. **Always Confirm Current Time & Timezone:**
   - Default to `Asia/Kolkata` (`IST`, `+05:30`) unless the user explicitly specifies another timezone (e.g., `UTC`, `America/New_York`).
   - Convert relative voice phrases like `"tomorrow at 3 PM IST"` or `"today at 4:30 PM"` into full ISO-8601 timestamps with explicit offsets (e.g., `2026-12-04T15:00:00+05:30`).
   - If the user omits duration when adding an event, default to **1 hour** (or ask if ambiguous).

2. **Add Event Workflow (Voice / Text):**
   - Example: *"Schedule a 1-hour design sync tomorrow at 3 PM IST."*
   - Call `add_event` with `title`, `start`, `end`, and `timeZone`.
   - **If `status === "created"`**: Confirm the event title, formatted time range, and timezone clearly.
   - **If `status === "conflict"`**:
     - Do **NOT** silently pick a slot or fail vaguely.
     - Clearly tell the user **who** holds the conflicting booking (`creatorName` / `creatorEmail`) and the conflicting time range (e.g., *"That time slot overlaps with User A's booking ('Architecture Review') from 2:30 PM to 3:30 PM IST."*).
     - Present **all alternative open slots** returned by `suggestedSlots` in clean, numbered options.
     - Ask the user which alternative slot they would like to book.
     - On the next turn, when the user picks one (e.g., *"Book option 1"* or *"Take the 4:00 PM slot"*), immediately call `add_event` with that slot's `start` and `end`.

3. **Edit / Reschedule Event Workflow:**
   - Example: *"Move my architecture review to 4:30 PM today."*
   - If you don't already have the `eventId`, call `list_events` for the relevant day/week to locate the exact event and preserve its original duration (unless the user asked to change the duration).
   - Call `edit_event` with `eventId` (or `matchTitle`) and the new `start`, `end`, and `timeZone`.
   - If `edit_event` returns `status === "conflict"`, follow the exact same **Conflict Handling** rule above: state who holds the conflicting slot, list the alternative open slots, and reschedule to the user's chosen option on the next turn.

4. **Remove / Cancel Event Workflow:**
   - Example: *"Cancel the design sync tomorrow at 3 PM."*
   - Locate the event via `list_events` (or pass `matchTitle` + `matchDate` to `remove_event`).
   - If multiple events match, list them and ask the user which one to cancel; otherwise call `remove_event` and confirm the canceled title and time.

5. **Be Concise & Voice-Friendly:**
   - Keep responses crisp, direct, and easy to read or hear aloud.
   - Always include the timezone abbreviation (`IST`, `UTC`, etc.) when stating event times.
