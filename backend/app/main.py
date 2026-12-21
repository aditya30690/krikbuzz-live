"""Krikbuzz Live API entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, InterfaceError

from app.config import get_settings
from app.cricket.simulator import Simulator
from app.db import make_engine, make_sessionmaker
from app.routes import auth, matches
from app.seed import ensure_admin

log = logging.getLogger("krikbuzz")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.sessionmaker = None
    app.state.simulators = {}
    engine = None
    if settings.database_url:
        engine = make_engine(settings)
        app.state.sessionmaker = make_sessionmaker(engine)
        await ensure_admin(app.state.sessionmaker, settings)
        sim = Simulator(
            app.state.sessionmaker,
            "demo",
            interval=settings.ball_interval_seconds,
            instance_id=settings.instance_id,
        )
        await sim.ensure_match()
        app.state.simulators["demo"] = sim
        if settings.simulator_enabled:
            sim.start()
    else:
        # Health stays up so the deployment is observable; DB routes answer 503.
        log.warning("DATABASE_URL not set: database-backed routes will return 503")
    yield
    for sim in app.state.simulators.values():
        await sim.stop()
    if engine is not None:
        await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    prod = settings.app_env == "production"
    app = FastAPI(
        title="Krikbuzz Live API",
        version="0.2.0",
        lifespan=lifespan,
        docs_url=None if prod else "/api/docs",
        redoc_url=None,
        openapi_url=None if prod else "/api/openapi.json",
    )

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.exception_handler(DBAPIError)
    @app.exception_handler(InterfaceError)
    @app.exception_handler(OSError)
    async def _db_unavailable(_req: Request, exc: Exception) -> JSONResponse:
        log.error("database error: %s", type(exc).__name__)
        return JSONResponse({"detail": "Database unavailable"}, status_code=503)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        # Contract: exactly {"status":"ok"}
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(matches.router)
    return app


app = create_app()
