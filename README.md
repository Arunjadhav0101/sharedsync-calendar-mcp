# SharedSync — Multi-User Shared Google Calendar with Real-Time Conflict Detection & AI Skill / MCP

A multi-user shared Google Calendar application featuring:
1. **Backend REST API & Cloud DB (`backend/`)**: **Python FastAPI** + Uvicorn + MongoDB Atlas (`pymongo`) + Google Calendar API (`google-api-python-client`) with timezone-aware conflict detection (`zoneinfo`), working-hours alternative slot recommendations (`09:00–18:00` local time), and automatic OAuth token refresh.
2. **Custom Frontend Web App (`frontend/`)**: Next.js 15 + Tailwind CSS visual Day/Week calendar deployed on Vercel, color-coded per user, with Google Sign-In, 4-second live polling + manual Refresh, manual Add/Edit/Delete modals, and one-click conflict resolution buttons. **Strictly contains zero AI chatbots or prompt boxes.**
3. **AI Skill & MCP Server (`backend/app/mcp/` + `.agents/skills/shared-calendar-scheduler/SKILL.md`)**:
   - **Streamable HTTP `/mcp` endpoint** for **Google Gemini (`gemini.google.com`)** and **Claude Web (`claude.ai`)** Custom Connectors.
   - **Local `stdio` MCP transport** (`python -m app.mcp.stdio`) for **Claude Desktop** (`claude_desktop_config.json`).
   - Supports voice/text **Add**, **Edit**, **Remove**, and multi-turn conversational **Conflict Resolution** using user-scoped Bearer tokens.

---

## Repository Structure

```text
sre-local-service/
├── .agents/skills/shared-calendar-scheduler/SKILL.md  # AI workflow instructions (Gemini & Claude)
├── mcp-configs/
│   ├── claude_desktop_config.example.json             # Claude Desktop stdio MCP config
│   └── gemini_mcp_config.example.json                 # Gemini / claude.ai Streamable HTTP MCP config
├── backend/
│   ├── api/index.py                                   # Vercel Python Serverless entrypoint
│   ├── app/
│   │   ├── main.py                                    # FastAPI app (/auth, /events, /mcp, /health)
│   │   ├── config.py                                  # Environment configuration
│   │   ├── models.py                                  # Pydantic schemas
│   │   ├── auth_utils.py                              # Session JWT & user-scoped MCP Bearer auth
│   │   ├── routers/auth.py                            # Google OAuth 2.0 + /auth/me + /auth/mcp-token
│   │   ├── routers/events.py                          # CRUD + /events/check + /events/conflicts
│   │   ├── services/conflict_engine.py                # Timezone-aware overlap & >=2 slot engine
│   │   ├── services/calendar_coordinator.py           # Sync + conflict check + DB orchestration
│   │   ├── services/db.py                             # MongoDB Atlas + InMemoryDatabaseStore
│   │   ├── services/google_calendar.py                # Google Calendar API + token refresh + mock
│   │   └── mcp/
│   │       ├── tools.py                               # Shared MCP tools (list/check/add/edit/remove)
│   │       ├── http_router.py                         # Streamable HTTP /mcp router
│   │       └── stdio.py                               # Local FastMCP stdio transport for Claude Desktop
│   ├── requirements.txt
│   └── tests/                                         # Pytest unit & integration test suite
├── frontend/
│   └── src/
│       ├── app/page.tsx                               # Shared calendar page + 4s live polling
│       ├── components/CalendarGrid.tsx                # Day/Week interactive visual grid
│       ├── components/EventModal.tsx                  # Manual CRUD + 409 conflict & slot buttons
│       └── components/McpSetupModal.tsx               # Copyable MCP endpoint & Bearer token modal
├── docker-compose.yml                                 # Single-command startup (frontend first, then backend)
├── docs/AI_EVALUATION_REPORT.md                       # AI coding report & test evidence
└── .env.example                                       # Environment variable template
```

---

## 1. GCP & Shared Google Calendar Setup (Free Tier — No Billing Card Required)

1. Open [Google Cloud Console](https://console.cloud.google.com/) and create a new GCP Project (no billing account needed).
2. Navigate to **APIs & Services → Library**, search for **Google Calendar API**, and click **Enable**.
3. Configure **OAuth Consent Screen**:
   - Choose **External** (Testing mode).
   - Add scopes:
     - `https://www.googleapis.com/auth/calendar.events`
     - `https://www.googleapis.com/auth/calendar.readonly`
     - `https://www.googleapis.com/auth/userinfo.email`
     - `https://www.googleapis.com/auth/userinfo.profile`
   - Under **Test users**, add both Google accounts (**User A** and **User B**).
4. Go to **Credentials → Create Credentials → OAuth Client ID (Web application)**:
   - Authorized redirect URIs:
     - Local: `http://localhost:4000/auth/google/callback`
     - Production: `https://<your-backend-domain>/auth/google/callback`
   - Copy `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
5. **Provision the Shared Google Calendar**:
   - Sign into `calendar.google.com` as **User A**.
   - Create a new calendar (e.g., `Shared Team Calendar`), open its **Settings and sharing**:
     - Under **Share with specific people or groups**, add **User B** with **Make changes to events** permission.
     - Copy the **Calendar ID** (e.g. `xxxxx@group.calendar.google.com`) into `SHARED_CALENDAR_ID`.
   - As **User B**, accept the calendar invitation in Gmail / Google Calendar so it appears in User B's account.

---

## 2. Cloud Database Setup (MongoDB Atlas Free M0)

1. Create a free M0 cluster on [MongoDB Atlas](https://www.mongodb.com/atlas).
2. Create a database user and allow network access (`0.0.0.0/0` for serverless/cloud hosting).
3. Copy the connection string into `MONGODB_URI`.

---

## 3. Running Locally

### Option A: Live Google Calendar + MongoDB Atlas
1. Copy `.env.example` to `backend/.env` and fill in `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `SHARED_CALENDAR_ID`, `MONGODB_URI`, and `JWT_SECRET`.
2. Create `frontend/.env.local`:
   ```env
   NEXT_PUBLIC_API_URL=http://localhost:4000
   ```
3. Install dependencies and start both services:
   ```bash
   # Backend (Python 3.12+ FastAPI)
   cd backend
   python -m venv .venv
   pip install -r requirements.txt
   uvicorn app.main:app --reload --port 4000

   # Frontend (in another terminal)
   npm --workspace=frontend install
   npm run dev:frontend
   ```

### Option B: Instant Offline Local Preview (`DEMO_MOCK_MODE=true`)
To test the UI, multi-user conflict detection, and MCP endpoints locally without GCP/Mongo credentials:
```env
# backend/.env
DEMO_MOCK_MODE=true
ALLOW_PUBLIC_PREVIEW=true
JWT_SECRET=local-dev-secret-change-me
```
Start backend (`http://localhost:4000`) and frontend (`http://localhost:3000`). The header displays **Demo User A** and **Demo User B** switchers for immediate local testing.

### Option C: Single-Command Docker Compose (Frontend First, Then Backend)
Run both containers with one command (starts `frontend` on `3000`, waits until healthy, then starts `backend` on `4000`):
```bash
docker compose up --build
```

---

## 4. Connecting MCP Server & `SKILL.md`

1. Sign into the web app as **User A** (and separately as **User B** in another browser/profile).
2. Click **MCP Setup** in the top header to copy your **user-scoped Bearer token** and `/mcp` URL.
3. **Google Gemini (`gemini.google.com`) / `claude.ai` Custom Connector**:
   - Endpoint: `https://<your-backend-domain>/mcp`
   - Auth Header: `Authorization: Bearer <YOUR_USER_SCOPED_MCP_TOKEN>`
   - Pair with `.agents/skills/shared-calendar-scheduler/SKILL.md` (see `mcp-configs/gemini_mcp_config.example.json`).
4. **Claude Desktop (`stdio`)**:
   - Install backend requirements (`pip install -r backend/requirements.txt`).
   - Add `mcp-configs/claude_desktop_config.example.json` into your `claude_desktop_config.json` with your deployed `BACKEND_API_URL` and `MCP_BEARER_TOKEN`.

---

## 5. Cloud Deployment (Zero Cold-Start Recommended)

### Backend (Railway / Google Cloud Run / Vercel Serverless)
- **Railway / Cloud Run (Recommended always-warm)**:
  - Root directory: `backend`
  - Build command: `pip install -r requirements.txt`
  - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - Set all env vars from `.env.example` (`BACKEND_PUBLIC_URL`, `FRONTEND_URL`, `GOOGLE_REDIRECT_URI`, etc.).
- **Vercel Serverless (Alternative)**:
  - `backend/vercel.json` routes all requests to `backend/api/index.py`.

### Frontend (Vercel)
- Root directory: `frontend`
- Framework preset: **Next.js**
- Environment variable: `NEXT_PUBLIC_API_URL=https://<your-deployed-backend-domain>`

---

## 6. Reviewer Demo Access (No Passwords Required)

- **Read-Only Preview**: When `ALLOW_PUBLIC_PREVIEW=true`, reviewers opening the live Vercel URL can immediately inspect the synchronized shared calendar without credentials.
- **Interactive Test-User Sign-In**: Reviewers can also share a test Gmail address to be added under **GCP OAuth Consent Screen → Test users** to sign in directly via Google OAuth.

---

## 7. Split-Screen Video Demo Guide (3–5 Minutes)

Arrange your screen as:
- **Left Half**: `gemini.google.com` or Claude Desktop / `claude.ai` chat window
- **Top-Right**: `calendar.google.com` showing the Shared Calendar
- **Bottom-Right**: Your Vercel frontend (`SharedSync Calendar`)

Demo flow:
1. **User A (Voice)**: *"Schedule a 1-hour Architecture Review tomorrow at 2:30 PM IST."* → Appears in `calendar.google.com` and Vercel UI within ~4s.
2. **User B (Voice — Conflict)**: *"Schedule a 1-hour Design Sync tomorrow at 2:00 PM IST."* → AI alerts User B that it overlaps with User A (`2:30–3:30 PM IST`) and offers >= 2 free slots. User B chooses one by voice → books cleanly.
3. **User B (Voice — Edit & Remove)**: *"Move my Design Sync to 5:00 PM tomorrow."* → *"Cancel the Design Sync tomorrow."* → Watch both `calendar.google.com` and Vercel UI update live.
4. **Manual UI Conflict**: In the Vercel frontend, manually attempt to book over User A's slot → verify the conflict alert banner and click one of the suggested alternative slot buttons to book in one click.
