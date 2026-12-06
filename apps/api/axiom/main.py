"""FastAPI application factory with CORS restriction, rate limiting, size caps, and security headers."""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from axiom.api.router import api_router
from axiom.api.schemas import ErrorResponse
from axiom.core.config import Settings, get_settings
from axiom.core.errors import AxiomError, PayloadTooLargeError, RateLimitError
from axiom.core.lifecycle import build_lifespan
from axiom.core.logging import configure_logging, request_id_ctx
from axiom.security.rate_limit import SlidingWindowRateLimiter

logger = logging.getLogger("axiom.main")


def _error_json(error: AxiomError) -> JSONResponse:
    payload = ErrorResponse(
        error_code=error.error_code,
        message=error.message,
        request_id=request_id_ctx.get(),
        details=error.details,
    )
    return JSONResponse(status_code=error.status_code, content=payload.model_dump(mode="json"))


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Construct and configure the AXIOM FastAPI modular monolith."""
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=f"{settings.app_name} API",
        description=settings.app_subtitle,
        version=settings.api_version,
        lifespan=build_lifespan(settings),
    )
    # Initialize default limiters eagerly so direct ASGI calls also remain bounded
    app.state.settings = settings
    app.state.rate_limiter = SlidingWindowRateLimiter()
    app.state.auth_rate_limiter = SlidingWindowRateLimiter()

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next):
        incoming_id = request.headers.get("X-Request-ID", "").strip()
        req_id = incoming_id[:64] if incoming_id else str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        try:
            active_settings: Settings = getattr(request.app.state, "settings", settings)
            # 1. Request body byte-size ceiling via Content-Length inspection
            content_len = request.headers.get("Content-Length")
            max_body_bytes = active_settings.max_request_body_mb * 1024 * 1024
            if content_len:
                try:
                    if int(content_len) > max_body_bytes:
                        resp = _error_json(
                            PayloadTooLargeError(
                                f"Request body exceeds maximum allowed size ({active_settings.max_request_body_mb} MB).",
                                details={"max_request_body_mb": active_settings.max_request_body_mb},
                            )
                        )
                        resp.headers["X-Request-ID"] = req_id
                        return resp
                except ValueError:
                    pass

            # 2. Sliding-window rate limit for /api/* routes (never block /health or /ready probes)
            path = request.url.path
            rate_headers: dict[str, str] = {}
            if path.startswith("/api/") and request.method.upper() != "OPTIONS":
                limiter = getattr(request.app.state, "rate_limiter", None)
                if limiter is not None:
                    ip = request.client.host if (request.client and request.client.host) else "unknown"
                    allowed, remaining, retry_after = limiter.check(
                        f"api:{ip}",
                        limit=active_settings.rate_limit_requests_per_minute,
                        window_seconds=60,
                    )
                    if not allowed:
                        resp = _error_json(
                            RateLimitError(
                                "API rate limit exceeded. Retry after cooldown window.",
                                details={"retry_after_seconds": retry_after},
                            )
                        )
                        resp.headers["X-Request-ID"] = req_id
                        resp.headers["Retry-After"] = str(retry_after)
                        resp.headers["X-RateLimit-Remaining"] = "0"
                        return resp
                    rate_headers["X-RateLimit-Remaining"] = str(remaining)

            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        for rk, rv in rate_headers.items():
            response.headers[rk] = rv

        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            if not request.url.path.endswith("/content"):
                response.headers.setdefault("Cache-Control", "no-store")

        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
            or settings.session_cookie_secure
        )
        if is_https:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(AxiomError)
    async def handle_axiom_error(_request: Request, exc: AxiomError) -> JSONResponse:
        return _error_json(exc)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled internal error: %s", type(exc).__name__)
        payload = ErrorResponse(
            error_code="internal_server_error",
            message="An unexpected internal error occurred.",
            request_id=request_id_ctx.get(),
            details={},
        )
        return JSONResponse(status_code=500, content=payload.model_dump(mode="json"))

    # Register CORSMiddleware outermost so error/rate-limit early returns also include CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Content-Disposition", "Retry-After"],
    )

    app.include_router(api_router)
    return app


app = create_app()
