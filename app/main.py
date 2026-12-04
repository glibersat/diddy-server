import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routers import alerts, notifications, phone, users, ws
from app.db import SessionLocal
from app.notify.dispatcher import run_dispatch_loop
from app.scheduler.jobs import build_scheduler

logging.basicConfig(level=logging.INFO)
# At INFO httpx logs every URL it posts to; keep the log to what matters.
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema is owned by Alembic now, not created here - run `alembic upgrade head` before
    # starting the app (see README.md's "Database migrations" section).
    dispatch_loop = asyncio.create_task(run_dispatch_loop(SessionLocal))
    scheduler = build_scheduler()
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown()
        dispatch_loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await dispatch_loop


app = FastAPI(title="Diddy: the phone and watch link", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users.router)
app.include_router(notifications.router)
app.include_router(phone.router)
app.include_router(alerts.router)
app.include_router(ws.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
