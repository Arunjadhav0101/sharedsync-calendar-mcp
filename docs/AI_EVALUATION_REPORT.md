# AI Code Evaluation & Testing Report

## 1. AI Coding Assistant & Architecture Strategy

- **AI Assistant Used:** Antigravity (Google DeepMind agentic coding assistant)
- **Architecture:**
  - **Backend (`backend/`):** **Python 3.12 + FastAPI + Uvicorn + Pydantic v2**, backed by **MongoDB Atlas (`pymongo`)** with an `InMemoryDatabaseStore` fallback for tests and offline `DEMO_MOCK_MODE=true`. Uses `google-api-python-client` + `google-auth-oauthlib` for Google Calendar sync & token refresh, `zoneinfo.ZoneInfo` for timezone normalization, `PyJWT` for session & user-scoped MCP Bearer tokens, and `mcp` (`FastMCP` + stateless Streamable HTTP `/mcp`) for AI integration.
  - **Frontend (`frontend/`):** **Next.js 15 + React 19 + Tailwind CSS** visual Day/Week calendar with 4-second polling, Google Sign-In, manual Add/Edit/Delete modals, and one-click conflict slot suggestions (zero AI chatbots or prompt boxes).

---

## 2. Edge Cases & Bugs Caught and Fixed During Implementation

### Bug 1: Exclusion Filter Bug When `excludeEventId` Was Unset
- **Symptom:** In the initial conflict engine implementation, when creating a new event (`excludeEventId=None`), comparing `ev.googleEventId != excludeEventId` caused events without a `googleEventId` (`None != None` -> `False` in JS `undefined !== undefined`) to be dropped from busy intervals.
- **Fix:** Guarded the exclusion check explicitly on `if exclude_event_id and (ev.id == exclude_event_id or ev.googleEventId == exclude_event_id): continue` in `backend/app/services/conflict_engine.py`.

### Bug 2: Docker Compose `environment:` Overriding `backend/.env`
- **Symptom:** Putting `${DEMO_MOCK_MODE:-true}` in `docker-compose.yml`'s `environment:` block would override `DEMO_MOCK_MODE=false` inside `backend/.env` whenever the host shell didn't export `DEMO_MOCK_MODE`.
- **Fix:** Kept `env_file` (`./backend/.env`, `required: false`) as the source of truth for application toggles so switching `DEMO_MOCK_MODE=false` in `backend/.env` works immediately.

### Bug 3: `mcp` v2 SDK `FastMCP` -> `MCPServer` Rename
- **Symptom:** Importing `backend/app/mcp/stdio.py` with `mcp==2.3.0` raised `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` because `FastMCP` was renamed to `MCPServer` (`mcp.server.mcpserver.MCPServer`) in `mcp` 2.x.
- **Fix:** Added a version-compatible import in `backend/app/mcp/stdio.py` trying `mcp.server.mcpserver.MCPServer` first with a fallback to `mcp.server.fastmcp.FastMCP`.

### Edge Cases Handled by Design
- **Timezone Mismatches:** All ISO-8601 timestamps (with explicit offsets like `Z` or `+05:30`, or naive local timestamps paired with an IANA `timeZone`) are normalized via `parse_iso_in_zone` (`zoneinfo.ZoneInfo`) before epoch comparison.
- **Back-to-Back Boundaries:** `14:00–15:00` and `15:00–16:00` evaluate `a_start < b_end and b_start < a_end` (`15:00 < 15:00 == False`) and are treated as non-conflicting.
- **OAuth Token Refresh:** `GoogleCalendarProvider._get_service` refreshes expired `Credentials` using `refresh_token` and persists updated tokens back into MongoDB.
- **Sync Race Conditions / External Edits:** `CalendarCoordinator` syncs against the shared Google Calendar right before conflict detection in `create_event` and `update_event`.

---

## 3. Automated Test Suites

Executed via `backend\venv\Scripts\python.exe -m pytest backend\tests -v` (`pytest` 9.2.0, Python 3.12.10) using `InMemoryDatabaseStore` and `MockCalendarProvider`:

| Test File | Cases | Status | Scope |
| --- | --- | --- | --- |
| `backend/tests/test_conflict_engine.py` | 5 | **5 Passed** | Back-to-back boundaries (`14:00–15:00` vs `15:00–16:00`), cross-timezone `UTC` vs `Asia/Kolkata` overlap & owner attribution, `exclude_event_id` on edits, next-day fallback when day is full, validation errors (`end <= start`, invalid IANA timezone) |
| `backend/tests/test_api_and_mcp.py` | 3 | **3 Passed** | `401` enforcement on unauthenticated `POST /events` & `POST /mcp`, multi-user REST CRUD + `409 Conflict` + alternative slot booking + conflict log audit, Streamable HTTP `POST /mcp` (`tools/list`, `add_event` conflict & create, `edit_event` by `matchTitle`, `remove_event` by `matchTitle`) |
| **Total** | **8** | **8 Passed (0 Failed)** | Duration: 1.44s |

### Verification Commands
```bash
# Backend Pytest suite (requires Python 3.12+ with backend/requirements.txt installed)
pytest backend/tests

# Frontend production build
npm --workspace=frontend run build

# Single-command Docker Compose (starts frontend first, then FastAPI backend)
docker compose up --build
```
