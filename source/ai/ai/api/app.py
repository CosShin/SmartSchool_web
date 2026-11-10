import asyncio
import logging
import sqlite3
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from ai.api import (
    routes_ai,
    routes_dashboard,
    routes_faces,
    routes_persons,
    routes_safety,
    websocket,
)
from ai.config import Settings
from ai.core.service import ServiceRuntime
from ai.recognition.face_registration import RegistrationError
from ai.utils.logger import configure_logging

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, service: ServiceRuntime | None = None) -> FastAPI:
    cfg = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(cfg.log_level)
        app.state.runtime = service or ServiceRuntime(cfg)
        try:
            await asyncio.to_thread(app.state.runtime.start)
            yield
        finally:
            await asyncio.to_thread(app.state.runtime.stop)

    app = FastAPI(title="Smart Classroom AI Service", version="1.0.0", lifespan=lifespan)
    if cfg.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(cfg.cors_origins),
                           allow_methods=["GET", "POST", "PUT", "DELETE"],
                           allow_headers=["Content-Type"])
    app.include_router(routes_ai.router)
    app.include_router(routes_safety.router)
    app.include_router(routes_persons.router)
    app.include_router(routes_faces.router)
    app.include_router(websocket.router)
    app.include_router(routes_dashboard.router)
    app.mount("/dashboard/assets", StaticFiles(directory=routes_dashboard.WEB_ROOT / "assets"),
              name="dashboard-assets")

    @app.middleware("http")
    async def limit_upload(request: Request, call_next):
        length = request.headers.get("content-length")
        if length and (not length.isdecimal() or int(length) > cfg.max_photo_bytes * 10 + 65536):
            return JSONResponse({"detail": "Request body too large or invalid length"}, 413)
        return await call_next(request)

    @app.exception_handler(RegistrationError)
    async def registration_error(request, exc):
        return JSONResponse({"success": False, "detail": str(exc), "rejected": exc.rejected}, 422)

    @app.exception_handler(ValidationError)
    async def validation_error(request, exc):
        return JSONResponse({"detail": exc.errors(include_context=False)}, 422)

    @app.exception_handler(sqlite3.IntegrityError)
    async def conflict(request, exc):
        return JSONResponse({"detail": "Student code already exists or reference is invalid"}, 409)

    @app.exception_handler(sqlite3.DatabaseError)
    async def database_error(request, exc):
        log.error("Database request failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "Database unavailable; AI inference continues"}, 503)

    @app.exception_handler(RuntimeError)
    async def unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, 503)

    @app.exception_handler(OSError)
    async def storage_error(request, exc):
        log.error("Storage request failed: %s", type(exc).__name__)
        return JSONResponse({"detail": "Storage unavailable; inspect the service log"}, 503)

    return app
