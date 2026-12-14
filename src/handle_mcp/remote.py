"""`handle-mcp serve`: the same tools over Streamable HTTP, for clients that cannot start a
local process: the Claude mobile apps and claude.ai, through a custom connector.

The server runs where the logins are (a home server, a container with a volume) and is reached
over HTTPS through a tunnel or a reverse proxy. Every request must carry
`Authorization: Bearer <HANDLE_HTTP_TOKEN>`: without it the cart and the order history would be
open to anyone who finds the URL (docs/adr/0022-a-remote-server-needs-a-token.md).

Stateless and JSON: no session lives in the server, so a restart or a second replica breaks
nothing, and proxies that buffer server-sent events do not matter. No tool streams.
"""

from __future__ import annotations

import hmac
import logging
import os
import sys
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

from handle_mcp import telemetry

log = logging.getLogger("handle_mcp")

MIN_TOKEN = 32  # characters: `openssl rand -hex 32` gives 64
OPEN_PATHS = ("/healthz",)  # for the container's health check; says nothing but "ok"


def token_from_env() -> str:
    """HANDLE_HTTP_TOKEN, or exit: a server with no token or a short one never starts."""
    token = os.environ.get("HANDLE_HTTP_TOKEN", "").strip()
    if len(token) < MIN_TOKEN:
        sys.stderr.write(
            f"HANDLE_HTTP_TOKEN mangler eller er under {MIN_TOKEN} tegn. "
            "Lav et med: openssl rand -hex 32\n"
        )
        sys.exit(2)
    return token


class BearerGate:
    """ASGI: lets a request through only with the right bearer token. Compared in constant
    time. The token is never logged; a refusal logs only the path."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self._expected = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # lifespan: starts the MCP session manager
            await self.app(scope, receive, send)
            return
        if scope["path"] in OPEN_PATHS:
            await _plain(send, 200, b"ok")
            return
        if not hmac.compare_digest(_bearer(scope), self._expected):
            log.warning("refused %s: no valid token", scope["path"])
            await _plain(send, 401, b"unauthorized", [(b"www-authenticate", b"Bearer")])
            return
        await self.app(scope, receive, send)


def _bearer(scope: Scope) -> bytes:
    """The token after "Bearer " (any case), or b"" when there is none."""
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, rest = value.partition(b" ")
            return rest.strip() if scheme.lower() == b"bearer" else b""
    return b""


async def _plain(send: Send, status: int, body: bytes, extra: list | None = None) -> None:
    headers = [(b"content-type", b"text/plain"), (b"content-length", str(len(body)).encode())]
    await send(
        {"type": "http.response.start", "status": status, "headers": headers + (extra or [])}
    )
    await send({"type": "http.response.body", "body": body})


def build_app(mcp: Any, token: str) -> ASGIApp:
    """The MCP endpoint at /mcp behind the token gate."""
    from mcp.server.transport_security import TransportSecuritySettings

    app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        # The Host header is the public name the tunnel or proxy forwards. The token is the
        # gate: a DNS-rebinding page in a browser cannot send it.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return BearerGate(app, token)


def _option(args: list[str], name: str, default: str) -> str:
    if name in args and args.index(name) + 1 < len(args):
        return args[args.index(name) + 1]
    return default


def serve(mcp: Any, args: list[str]) -> None:
    """`handle-mcp serve [--host H] [--port P]`. Defaults: HANDLE_HTTP_HOST or 127.0.0.1,
    HANDLE_HTTP_PORT or 8000. A container sets HANDLE_HTTP_HOST=0.0.0.0."""
    import uvicorn

    token = token_from_env()
    host = _option(args, "--host", os.environ.get("HANDLE_HTTP_HOST", "127.0.0.1"))
    port = int(_option(args, "--port", os.environ.get("HANDLE_HTTP_PORT", "8000")))
    telemetry.start()
    # Stateless mode ends a "session" after every request; that line is noise.
    logging.getLogger("mcp.server.streamable_http").setLevel(logging.WARNING)
    log.info("handle-mcp serving MCP on http://%s:%d/mcp", host, port)
    # No access log: request lines are noise here, and nothing in them is needed.
    uvicorn.run(build_app(mcp, token), host=host, port=port, access_log=False, log_level="info")
