"""HTTP-level hardening middleware.

These middleware run for every FastAPI response, including errors and CORS
preflight responses. The Vite frontend receives equivalent static headers from
``vercel.json``; this module protects the API surface (including the serverless
deployment behind Vercel).
"""

import re
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")

BASE_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    # API responses never need to load resources or be framed.
    "Content-Security-Policy": (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'"
    ),
}

HSTS_HEADER = "max-age=31536000; includeSubDomains"


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Attach a validated or generated request id to every response."""

    async def dispatch(self, request, call_next):
        candidate = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = (
            candidate if _REQUEST_ID_PATTERN.match(candidate) else uuid.uuid4().hex
        )
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply conservative browser security headers to API responses."""

    def __init__(self, app, *, enable_hsts: bool = False):
        super().__init__(app)
        self.enable_hsts = enable_hsts

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        # Swagger/ReDoc need their own CDN assets and inline bootstrap scripts;
        # the restrictive API CSP would break local documentation pages.
        documentation_path = request.url.path.startswith(("/docs", "/redoc"))
        for header, value in BASE_SECURITY_HEADERS.items():
            if documentation_path and header == "Content-Security-Policy":
                continue
            if header not in response.headers:
                response.headers[header] = value
        if self.enable_hsts and "Strict-Transport-Security" not in response.headers:
            response.headers["Strict-Transport-Security"] = HSTS_HEADER
        return response
