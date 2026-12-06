"""Response headers for every /api/v2 route (and the demo's /api/v1 headers).

No CSRF token since ADR 0001: /api/v2 authenticates with `Authorization: Bearer <Clerk session
token>` only, never with a cookie, so a cross-site request carries no credential. The
`Host`/`Origin` boundary (`app.api.local_boundary`) still applies before any route.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

PREFIX = "/api/v2/"
DEMO_PREFIX = "/api/v1/"
# Phase 11: an API response is data, never a document: nothing in it may load or run.
API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": API_CSP,
}
DEMO_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": API_CSP}


def with_headers(send: Send, extra: dict[str, str]) -> Send:
    async def sending(message: Message) -> None:
        if message["type"] == "http.response.start":
            headers = MutableHeaders(scope=message)
            for name, value in extra.items():
                headers[name] = value
        await send(message)

    return sending


class AccountBoundaryMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith(PREFIX):
            if scope["type"] == "http" and scope.get("path", "").startswith(DEMO_PREFIX):
                await self.app(scope, receive, with_headers(send, DEMO_HEADERS))
                return
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)
