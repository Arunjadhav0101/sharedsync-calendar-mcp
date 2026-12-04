from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request

from app.config import pick_color_for_email, settings
from app.models import AuthUserContext
from app.services.db import DatabaseStore


def sign_session_token(
    email: str,
    name: str,
    color: str,
    picture: Optional[str] = None,
    auth_type: str = "session",
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "email": email.lower(),
        "name": name,
        "picture": picture,
        "color": color,
        "authType": auth_type,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=7)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def sign_mcp_token(
    email: str,
    name: str,
    color: str,
    picture: Optional[str] = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "email": email.lower(),
        "name": name,
        "picture": picture,
        "color": color,
        "authType": "mcp",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=30)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def resolve_bearer_token(token: str, db: DatabaseStore) -> Optional[AuthUserContext]:
    if not token:
        return None

    if (
        settings.mcp_static_bearer_token
        and token == settings.mcp_static_bearer_token
        and settings.mcp_static_user_email
    ):
        email = settings.mcp_static_user_email.lower()
        db_user = db.get_user(email)
        return AuthUserContext(
            email=email,
            name=db_user.name if db_user else email.split("@")[0],
            picture=db_user.picture if db_user else None,
            color=db_user.color if db_user else pick_color_for_email(email),
            authType="mcp",
        )

    try:
        decoded = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        email = str(decoded.get("email", "")).lower()
        if not email:
            return None
        db_user = db.get_user(email)
        return AuthUserContext(
            email=email,
            name=db_user.name if db_user else (decoded.get("name") or email.split("@")[0]),
            picture=db_user.picture if db_user else decoded.get("picture"),
            color=db_user.color
            if db_user
            else (decoded.get("color") or pick_color_for_email(email)),
            authType=decoded.get("authType") or "session",
        )
    except jwt.PyJWTError:
        return None


def extract_token_from_request(request: Request) -> Optional[str]:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    cookie_token = request.cookies.get("cal_session")
    if cookie_token and cookie_token.strip():
        return cookie_token.strip()
    return None


def get_db(request: Request) -> DatabaseStore:
    return request.app.state.db


def get_current_user_required(
    request: Request, db: DatabaseStore = Depends(get_db)
) -> AuthUserContext:
    token = extract_token_from_request(request)
    if token:
        user = resolve_bearer_token(token, db)
        if user:
            return user
    raise HTTPException(
        status_code=401,
        detail={
            "error": "unauthorized",
            "message": "Authentication required. Sign in with Google or provide a valid Bearer token.",
        },
    )


def get_current_user_optional_preview(
    request: Request, db: DatabaseStore = Depends(get_db)
) -> AuthUserContext:
    token = extract_token_from_request(request)
    if token:
        user = resolve_bearer_token(token, db)
        if user:
            return user

    if settings.allow_public_preview:
        return AuthUserContext(
            email="reviewer@preview.local",
            name="Reviewer Preview",
            color="#64748B",
            authType="preview",
        )

    raise HTTPException(
        status_code=401,
        detail={
            "error": "unauthorized",
            "message": "Authentication required. Sign in with Google or provide a valid Bearer token.",
        },
    )
