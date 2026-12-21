"""Krikbuzz Live API entry point."""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, InterfaceError

from app.config import get_settings
from app.cricket.simulator import Simulator
from app.db import make_engine, make_sessionmaker
from app.realtime.bus import LocalBus, RedisBus
from app.realtime.hub import Hub, dumps
from app.routes import auth, chat, matches, predictions, ws
from app.seed import ensure_admin
from app.services.predictions import leaderboard
from app.services.ratelimit import RateLimiter

log = logging.getLogger("krikbuzz")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.sessionmaker = None
    app.state.simulators = {}
    app.state.hub = None
    app.state.limiter = RateLimiter()
    engine = None
    bus = bus_task = None
    if settings.database_url:
        engine = make_engine(settings)
        app.state.sessionmaker = make_sessionmaker(engine)
        await ensure_admin(app.state.sessionmaker, settings)

        # Realtime: Redis Pub/Sub across instances, or in-process for a single instance.
        hub = Hub(
            app.state.sessionmaker,
            queue_max=settings.ws_queue_max,
            stall_after=settings.ball_interval_seconds + 0.75,
        )
        bus = (
            RedisBus(
                settings.redis_url,
                settings.jwt_secret,
                channel=f"krikbuzz:{settings.database_schema}:events",  # isolates test runs
            )
            if settings.redis_url
            else LocalBus()
        )
        app.state.hub, app.state.bus = hub, bus
        app.state.limiter = RateLimiter(
            getattr(bus, "redis", None), prefix=f"krikbuzz:{settings.database_schema}:rl"
        )
        bus_task = asyncio.create_task(bus.run(hub.handle, hub.catch_up_all), name="bus")
        hub.start()

        sim = Simulator(
            app.state.sessionmaker,
            "demo",
            interval=settings.ball_interval_seconds,
            instance_id=settings.instance_id,
        )
        await sim.ensure_match()

        async def publish(msg: dict) -> None:
            await bus.publish(dumps(msg))
            if "overSummary" in msg:  # an over was settled: push the fresh leaderboard
                async with app.state.sessionmaker() as db:
                    board = await leaderboard(db, msg["matchId"], limit=10)
                await bus.publish(
                    dumps(
                        {
                            "type": "leaderboard",
                            "matchId": msg["matchId"],
                            "over": msg["overSummary"],
                            **board,
                        }
                    )
                )

        sim.listeners.append(publish)
        if settings.simulator_idle_pause_seconds > 0:
            limit = settings.simulator_idle_pause_seconds
            sim.should_pause = lambda: hub.idle_for() > limit
        app.state.simulators["demo"] = sim
        if settings.simulator_enabled:
            sim.start()
    else:
        # Health stays up so the deployment is observable; DB routes answer 503.
        log.warning("DATABASE_URL not set: database-backed routes will return 503")
    yield
    for sim in app.state.simulators.values():
        await sim.stop()
    if app.state.hub is not None:
        await app.state.hub.stop()
    if bus_task is not None:
        bus_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await bus_task
    if bus is not None:
        await bus.close()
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
    app.include_router(predictions.router)
    app.include_router(chat.router)
    app.include_router(ws.router)
    return app


app = create_app()
