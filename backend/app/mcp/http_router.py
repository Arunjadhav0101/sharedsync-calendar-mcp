from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.auth_utils import get_current_user_required
from app.mcp.tools import MCP_TOOLS_SPEC, dispatch_mcp_tool
from app.models import AuthUserContext
from app.services.calendar_coordinator import CalendarCoordinator

router = APIRouter(prefix="/mcp", tags=["mcp"])

PROTOCOL_VERSION = "2025-03-26"


def get_coordinator(request: Request) -> CalendarCoordinator:
    return request.app.state.coordinator


def _jsonrpc_error(req_id: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}},
    )


@router.post("")
@router.post("/")
async def handle_mcp_post(
    request: Request,
    user: AuthUserContext = Depends(get_current_user_required),
    coordinator: CalendarCoordinator = Depends(get_coordinator),
):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse(
            status_code=400,
            content={"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}},
        )

    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}

    if method == "initialize":
        result = {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "shared-calendar-mcp", "version": "1.0.0"},
        }
        return JSONResponse(content={"jsonrpc": "2.0", "id": req_id, "result": result})

    if method == "notifications/initialized":
        return Response(status_code=202)

    if method == "ping":
        return JSONResponse(content={"jsonrpc": "2.0", "id": req_id, "result": {}})

    if method == "tools/list":
        return JSONResponse(
            content={"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS_SPEC}}
        )

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if not tool_name:
            return _jsonrpc_error(req_id, -32602, "Missing tool name")
        try:
            result = dispatch_mcp_tool(
                coordinator=coordinator,
                actor=user,
                name=tool_name,
                arguments=arguments,
            )
            return JSONResponse(content={"jsonrpc": "2.0", "id": req_id, "result": result})
        except KeyError as exc:
            return _jsonrpc_error(req_id, -32601, str(exc))
        except Exception as exc:
            return _jsonrpc_error(req_id, -32603, str(exc) or "Internal tool error")

    return _jsonrpc_error(req_id, -32601, f"Method not found: {method}")


@router.get("")
@router.get("/")
def handle_mcp_get(
    _user: AuthUserContext = Depends(get_current_user_required),
):
    # Stateless Streamable HTTP endpoint info for health/capability checks
    return JSONResponse(
        content={
            "name": "shared-calendar-mcp",
            "transport": "streamable-http",
            "protocolVersion": PROTOCOL_VERSION,
            "tools": [t["name"] for t in MCP_TOOLS_SPEC],
        }
    )


@router.delete("")
@router.delete("/")
def handle_mcp_delete(_user: AuthUserContext = Depends(get_current_user_required)):
    return Response(status_code=204)
