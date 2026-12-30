"""FastAPI application factory (FR-004, FR-007, NFR-005, NFR-011)."""

from __future__ import annotations

import logging
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .. import __version__
from ..config import Settings, get_settings
from ..context import MedCodeContext
from ..errors import MedCodeError, NotFound

log = logging.getLogger("medcode.api")
MAX_BODY_BYTES = 2 * 1024 * 1024  # applies to every request; task validation documents are small text


def problem(exc: MedCodeError, request: Request | None = None) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"https://github.com/imiwakjumbo/medcode-assurance-lab/blob/main/docs/api.md#{exc.reason_code.lower()}",
        "title": exc.reason_code,
        "status": exc.http_status,
        "detail": exc.message,
        "data": exc.detail,
    }
    if request is not None and getattr(request.state, "request_id", None):
        body["request_id"] = request.state.request_id
    return JSONResponse(status_code=exc.http_status, content=body, headers={"Cache-Control": "no-store"})


def create_app(settings: Settings | None = None, *, ctx: MedCodeContext | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        context: MedCodeContext = app.state.ctx
        try:
            context.db.migrate()
            synced = context.sync_registry()
            recovered = context.recover_interrupted()
            log.info("registry synced %s; recovered %d interrupted runs", synced, len(recovered))
            if not settings.api_keys:
                log.error("MEDCODE_API_KEYS is empty: every protected route will fail closed (503 AUTH_NOT_CONFIGURED)")
        except Exception as exc:  # noqa: BLE001
            log.error("startup failed: %s", exc)
            app.state.startup_error = str(exc)
        yield
        context.close()

    app = FastAPI(title="MedCode Assurance Lab API", version=__version__,
                  description="Self-hosted healthcare AI coding evaluation and assurance platform. Release A executes only "
                              "project-supplied, hash-verified trusted samples; general patch execution is disabled.",
                  lifespan=lifespan, docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
    app.state.ctx = ctx or MedCodeContext(settings)
    app.state.startup_error = None

    @app.middleware("http")
    async def _middleware(request: Request, call_next):  # noqa: ANN202
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
            return JSONResponse(status_code=413, content={"title": "PAYLOAD_TOO_LARGE", "status": 413,
                                                         "detail": f"request body exceeds {MAX_BODY_BYTES} bytes",
                                                         "data": {"reason_code": "PAYLOAD_TOO_LARGE"}})
        response = await call_next(request)
        response.headers["X-Request-Id"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
        return response

    @app.exception_handler(MedCodeError)
    async def _medcode_error(request: Request, exc: MedCodeError) -> JSONResponse:
        return problem(exc, request)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"type": "about:blank", "title": "INVALID_REQUEST", "status": 422,
                                                      "detail": "request body failed schema validation", "data": {"errors": exc.errors()[:20]},
                                                      "request_id": getattr(request.state, "request_id", None)})

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else ("METHOD_NOT_ALLOWED" if exc.status_code == 405 else "HTTP_ERROR")
        return JSONResponse(status_code=exc.status_code, content={"type": "about:blank", "title": code, "status": exc.status_code,
                                                                  "detail": str(exc.detail), "data": {}})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:  # noqa: ANN001
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        # Never leak internals; the request id correlates with the sanitised server log.
        return JSONResponse(status_code=500, content={"type": "about:blank", "title": "INTERNAL_ERROR", "status": 500,
                                                      "detail": "internal error", "data": {"request_id": getattr(request.state, "request_id", None)}})

    from .routes import router as v1

    app.include_router(v1)

    @app.get("/", include_in_schema=False)
    def _root() -> dict[str, Any]:
        return {"service": "medcode-assurance-lab", "version": __version__, "api": "/api/v1", "docs": "/api/docs",
                "general_patch_execution": False}

    return app


__all__ = ["create_app", "problem"]
