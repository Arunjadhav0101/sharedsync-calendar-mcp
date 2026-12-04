import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

_BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND_DIR / ".env")
load_dotenv()

USER_COLORS = [
    "#2563EB",  # Blue
    "#059669",  # Emerald
    "#D97706",  # Amber
    "#7C3AED",  # Violet
    "#DB2777",  # Pink
    "#0891B2",  # Cyan
]

GOOGLE_CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


def pick_color_for_email(email: str) -> str:
    """Deterministically picks a badge color for a user email (matches JS hash)."""
    h = 0
    for ch in email.lower():
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
        if h >= 0x80000000:
            h -= 0x100000000
    return USER_COLORS[abs(h) % len(USER_COLORS)]


@dataclass(frozen=True)
class Settings:
    port: int
    node_env: str
    frontend_url: str
    backend_public_url: str
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str
    shared_calendar_id: str
    default_timezone: str
    mongodb_uri: str
    jwt_secret: str
    mcp_static_bearer_token: str
    mcp_static_user_email: str
    allow_public_preview: bool
    demo_mock_mode: bool
    working_hours_start_hour: int
    working_hours_end_hour: int


def load_settings() -> Settings:
    backend_public_url = (
        os.getenv("BACKEND_PUBLIC_URL", "").strip() or "http://localhost:4000"
    ).rstrip("/")
    google_redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
    if not google_redirect_uri and os.getenv("BACKEND_PUBLIC_URL", "").strip():
        google_redirect_uri = f"{backend_public_url}/auth/google/callback"

    return Settings(
        port=int(os.getenv("PORT", "4000")),
        node_env=os.getenv("NODE_ENV", "development"),
        frontend_url=(os.getenv("FRONTEND_URL", "").strip() or "http://localhost:3000").rstrip("/"),
        backend_public_url=backend_public_url,
        google_client_id=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        google_redirect_uri=google_redirect_uri,
        shared_calendar_id=os.getenv("SHARED_CALENDAR_ID", "primary"),
        default_timezone=os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata"),
        mongodb_uri=os.getenv("MONGODB_URI", ""),
        jwt_secret=os.getenv(
            "JWT_SECRET", "dev-only-insecure-secret-change-in-production"
        ),
        mcp_static_bearer_token=os.getenv("MCP_STATIC_BEARER_TOKEN", ""),
        mcp_static_user_email=os.getenv("MCP_STATIC_USER_EMAIL", ""),
        allow_public_preview=os.getenv("ALLOW_PUBLIC_PREVIEW", "true").lower() != "false",
        demo_mock_mode=os.getenv("DEMO_MOCK_MODE", "false").lower() == "true",
        working_hours_start_hour=int(os.getenv("WORKING_HOURS_START", "9")),
        working_hours_end_hour=int(os.getenv("WORKING_HOURS_END", "18")),
    )


settings = load_settings()
