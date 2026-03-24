"""
DocMind-X FastAPI Application Entry Point.
"""
from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import auth, documents, qa, anomalies, reports, evaluation, analytics
from app.core.config import get_settings

settings = get_settings()
log = structlog.get_logger()


def create_app() -> FastAPI:
    app = FastAPI(
        title="DocMind-X API",
        description=(
            "Advanced Multimodal Document Intelligence Platform. "
            "Layout-aware extraction, table reasoning, cross-document analysis, "
            "evidence-grounded QA, anomaly detection, and active learning."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # ── Middleware ───────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    # ── Global error handler ─────────────────────────────────────────────────
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        log.error("unhandled_exception", path=request.url.path, error=str(exc))
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "type": type(exc).__name__},
        )

    # ── Routes ───────────────────────────────────────────────────────────────
    prefix = "/api/v1"
    app.include_router(auth.router, prefix=prefix)
    app.include_router(documents.router, prefix=prefix)
    app.include_router(qa.router, prefix=prefix)
    app.include_router(anomalies.router, prefix=prefix)
    app.include_router(reports.router, prefix=prefix)
    app.include_router(evaluation.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)

    @app.get("/health")
    async def health():
        return {"status": "ok", "version": "1.0.0", "env": settings.APP_ENV}

    @app.on_event("startup")
    async def startup():
        log.info("docmindx_starting", env=settings.APP_ENV)

    return app


app = create_app()
