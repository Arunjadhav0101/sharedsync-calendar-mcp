from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from app.auth_utils import (
    get_current_user_required,
    get_db,
    sign_mcp_token,
    sign_session_token,
)
from app.config import pick_color_for_email, settings
from app.models import AuthUserContext, DemoLoginInput, UserRecord
from app.services.db import DatabaseStore
from app.services.google_calendar import build_google_auth_url, create_oauth_flow

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/config")
def get_auth_config():
    return {
        "googleOAuthConfigured": bool(
            settings.google_client_id and settings.google_client_secret
        ),
        "demoMockMode": settings.demo_mock_mode,
        "allowPublicPreview": settings.allow_public_preview,
        "sharedCalendarId": settings.shared_calendar_id,
        "defaultTimeZone": settings.default_timezone,
    }


def _resolve_callback_uri(request: Request) -> str:
    if settings.google_redirect_uri:
        return settings.google_redirect_uri
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}/auth/google/callback"


@router.get("/google/login")
def google_login(request: Request, redirect: str = Query(default="")):
    if not settings.google_client_id or not settings.google_client_secret:
        return JSONResponse(
            status_code=500,
            content={
                "error": "oauth_not_configured",
                "message": "GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are not configured on the backend.",
            },
        )

    redirect_after = redirect or settings.frontend_url
    callback_uri = _resolve_callback_uri(request)
    now = datetime.now(timezone.utc)
    code_verifier = secrets.token_urlsafe(64)
    state = jwt.encode(
        {
            "redirectAfter": redirect_after,
            "cv": code_verifier,
            "cb": callback_uri,
            "nonce": secrets.token_hex(8),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    return RedirectResponse(
        url=build_google_auth_url(
            state, code_verifier=code_verifier, redirect_uri=callback_uri
        )
    )


@router.get("/google/callback")
def google_callback(
    request: Request,
    code: str = Query(default=""),
    state: str = Query(default=""),
    db: DatabaseStore = Depends(get_db),
):
    redirect_after = settings.frontend_url
    code_verifier = None
    callback_uri = _resolve_callback_uri(request)
    if state:
        try:
            decoded = jwt.decode(state, settings.jwt_secret, algorithms=["HS256"])
            if decoded.get("redirectAfter"):
                redirect_after = decoded["redirectAfter"]
            code_verifier = decoded.get("cv")
            if decoded.get("cb"):
                callback_uri = decoded["cb"]
        except jwt.PyJWTError:
            return Response(
                content="Invalid or expired OAuth state parameter.",
                status_code=400,
            )

    if not code:
        sep = "&" if "?" in redirect_after else "?"
        return RedirectResponse(url=f"{redirect_after}{sep}auth_error=missing_code")

    try:
        flow = create_oauth_flow(
            state=state or None,
            code_verifier=code_verifier,
            redirect_uri=callback_uri,
        )
        flow.fetch_token(code=code)
        creds = flow.credentials

        userinfo_resp = httpx.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=10.0,
        )
        userinfo_resp.raise_for_status()
        userinfo = userinfo_resp.json()

        email = str(userinfo.get("email") or "").lower()
        if not email:
            sep = "&" if "?" in redirect_after else "?"
            return RedirectResponse(url=f"{redirect_after}{sep}auth_error=missing_email")

        existing = db.get_user(email)
        name = userinfo.get("name") or (existing.name if existing else email.split("@")[0])
        picture = userinfo.get("picture") or (existing.picture if existing else None)
        color = existing.color if existing else pick_color_for_email(email)
        expiry_ms = (
            int(creds.expiry.replace(tzinfo=timezone.utc).timestamp() * 1000)
            if creds.expiry
            else (existing.tokenExpiryDate if existing else None)
        )

        db.upsert_user(
            UserRecord(
                email=email,
                name=name,
                picture=picture,
                color=color,
                accessToken=creds.token or (existing.accessToken if existing else None),
                refreshToken=creds.refresh_token or (existing.refreshToken if existing else None),
                tokenExpiryDate=expiry_ms,
                updatedAt=datetime.now(timezone.utc).isoformat(),
            )
        )

        session_jwt = sign_session_token(
            email=email,
            name=name,
            picture=picture,
            color=color,
        )

        sep = "&" if "?" in redirect_after else "?"
        response = RedirectResponse(
            url=f"{redirect_after}{sep}token={quote(session_jwt)}"
        )
        is_prod = settings.node_env == "production"
        response.set_cookie(
            key="cal_session",
            value=session_jwt,
            httponly=True,
            samesite="none" if is_prod else "lax",
            secure=is_prod,
            max_age=7 * 24 * 60 * 60,
        )
        return response
    except Exception as exc:
        print(f"[google_callback] OAuth error: {exc!r}", flush=True)
        sep = "&" if "?" in redirect_after else "?"
        return RedirectResponse(
            url=f"{redirect_after}{sep}auth_error={quote(str(exc) or 'oauth_callback_failed')}"
        )


@router.get("/me")
def get_me(user: AuthUserContext = Depends(get_current_user_required)):
    mcp_token = sign_mcp_token(
        email=user.email,
        name=user.name,
        color=user.color,
        picture=user.picture,
    )
    return {
        "user": user.model_dump(),
        "mcpToken": mcp_token,
        "mcpEndpoint": f"{settings.backend_public_url}/mcp",
    }


@router.post("/mcp-token")
def rotate_mcp_token(user: AuthUserContext = Depends(get_current_user_required)):
    mcp_token = sign_mcp_token(
        email=user.email,
        name=user.name,
        color=user.color,
        picture=user.picture,
    )
    return {
        "mcpToken": mcp_token,
        "email": user.email,
        "mcpEndpoint": f"{settings.backend_public_url}/mcp",
    }


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("cal_session")
    return {"ok": True}


@router.post("/demo-login")
def demo_login(
    body: DemoLoginInput,
    db: DatabaseStore = Depends(get_db),
):
    if not settings.demo_mock_mode:
        raise HTTPException(
            status_code=403,
            detail={
                "error": "demo_disabled",
                "message": "Demo login is disabled. Use Google Sign-In.",
            },
        )

    email = body.email.strip().lower()
    if not email:
        raise HTTPException(
            status_code=400,
            detail={"error": "email_required", "message": "Email is required."},
        )

    existing = db.get_user(email)
    resolved_name = (body.name or "").strip() or (
        existing.name if existing else email.split("@")[0]
    )
    color = existing.color if existing else pick_color_for_email(email)

    db.upsert_user(
        UserRecord(
            email=email,
            name=resolved_name,
            color=color,
            updatedAt=datetime.now(timezone.utc).isoformat(),
        )
    )

    token = sign_session_token(
        email=email,
        name=resolved_name,
        color=color,
        auth_type="demo",
    )
    mcp_token = sign_mcp_token(email=email, name=resolved_name, color=color)

    return {
        "token": token,
        "user": {
            "email": email,
            "name": resolved_name,
            "color": color,
            "authType": "demo",
        },
        "mcpToken": mcp_token,
    }
