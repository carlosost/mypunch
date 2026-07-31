"""FastAPI application factory.

=== FastAPI in one paragraph (for newcomers) ===
FastAPI is a Python web framework. You create ONE `FastAPI()` object (the "app"),
attach URL handlers to it (called "routes" or "endpoints"), and a server program
called uvicorn runs it and listens on a port. When an HTTP request arrives,
FastAPI finds the matching route function, calls it, and converts its return
value to a JSON response automatically.

This file wires together the three cross-cutting concerns that apply to EVERY
request, so individual routes never have to think about them:
- check_env() before accepting traffic (AP-05)
- trace-id middleware on every request (§4.1)
- typed error envelope handlers (ADR-007)
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .api.errors import ApiError
from .api.routes import health, videos
from .config import check_env, get_settings
from .observability import configure_logging, get_trace_id, log, new_trace_id, set_trace_id

logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    # These three lines run ONCE, when the server process starts —
    # not on every request.
    settings = get_settings()
    configure_logging(settings.log_level)
    check_env()  # crash immediately if required env vars are missing (AP-05)

    # `title` and `version` show up in the auto-generated docs at /docs —
    # FastAPI builds an interactive API explorer for free.
    app = FastAPI(title="mypunch API", version="0.1.0")

    # --- MIDDLEWARE ---------------------------------------------------------
    # Middleware is a function that wraps EVERY request, like layers of an
    # onion: code before `call_next` runs on the way IN, code after it runs on
    # the way OUT. Here we give each request a unique "trace id" so every log
    # line produced while handling it can be correlated later (§4.1).
    @app.middleware("http")
    async def trace_middleware(request: Request, call_next):
        # Reuse the caller's trace id if they sent one, else generate a fresh one.
        set_trace_id(request.headers.get("X-Trace-Id") or new_trace_id())
        response = await call_next(request)  # ← the actual route runs here
        response.headers["X-Trace-Id"] = get_trace_id()  # echo it back
        return response

    # --- EXCEPTION HANDLERS -------------------------------------------------
    # When a route raises one of these exceptions, FastAPI calls the matching
    # handler instead of crashing. This is how every error becomes the same
    # JSON shape {"code": ..., "message": ..., "field": ...} (ADR-007), so the
    # mobile app can always parse errors the same way.

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        # Our own typed errors (NotFoundError → 404, NotReadyError → 409, ...).
        log(logger, logging.WARNING, "api_error",
            code=exc.code, path=str(request.url.path), detail=exc.message)
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message, "field": exc.field},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        # Raised automatically by FastAPI when the request body/params don't
        # match the declared Pydantic schema (e.g. position_seconds = -1).
        # We reshape FastAPI's verbose default into our compact envelope.
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:]) or None
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_ERROR",
                "message": first.get("msg", "invalid request"),
                "field": field,
            },
        )

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception):
        # Catch-all for bugs. Note we log the details but return a GENERIC
        # message — never leak stack traces to clients (security basics).
        log(logger, logging.ERROR, "unhandled_error", path=str(request.url.path))
        return JSONResponse(
            status_code=500,
            content={"code": "INTERNAL_ERROR", "message": "internal server error", "field": None},
        )

    # --- ROUTERS ------------------------------------------------------------
    # Routes live in separate files as "routers" (mini-apps); including them
    # here mounts their URLs onto the main app. This keeps main.py small.
    app.include_router(health.router)
    app.include_router(videos.router)
    return app


# uvicorn is pointed at "src.main:app", so this module-level variable is the
# actual thing being served. (See docker-compose.yml `command:`.)
app = create_app()
