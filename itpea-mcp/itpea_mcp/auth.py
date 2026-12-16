"""Access control of itpea-mcp (/mcp)."""

import logging
import os
from typing import Any, Optional

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

log = logging.getLogger("itpea_mcp.access")


class Auth:
    def __init__(self, env: Optional[dict] = None) -> None:
        env = os.environ if env is None else env
        self.mode = env.get("ITPEA_MCP_AUTH", "login")
        if self.mode not in ("login", "none"):
            raise ValueError("ITPEA_MCP_AUTH must be 'login' or 'none'")
        self.user_header = env.get("ITPEA_MCP_USER_HEADER", "Remote-User-Test").lower()

    def check(self, request: Request) -> Optional[Response]:
        """None if the request may go to the MCP server, else the refusal to send."""
        if self.mode == "none":
            return None
        user = request.headers.get(self.user_header, "").strip()
        if not user:
            return JSONResponse(
                {
                    "error": "unauthorized",
                    "error_description": "connect through https://itpea-db.iter.org/mcp with your ITER login",
                },
                status_code=401,
            )
        log.info("mcp user=%s", user)
        return None


class AuthApp:
    """ASGI wrapper: access check on /mcp, everything else passed to the MCP app."""

    def __init__(self, inner: Any, auth: Auth) -> None:
        self.inner = inner
        self.auth = auth

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("path", "").startswith("/mcp"):
            refusal = self.auth.check(Request(scope, receive))
            if refusal is not None:
                return await refusal(scope, receive, send)
        await self.inner(scope, receive, send)
