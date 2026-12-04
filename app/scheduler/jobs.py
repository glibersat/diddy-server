import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.db import SessionLocal
from app.notify.dispatcher import requeue_unacked, requeue_undelivered

logger = logging.getLogger("diddy.scheduler")


def _requeue_tick() -> None:
    with SessionLocal() as db:
        requeue_unacked(db)


def _requeue_undelivered_tick() -> None:
    with SessionLocal() as db:
        requeue_undelivered(db)


def build_scheduler() -> AsyncIOScheduler:
    # Diddy decides nothing on its own: what to remind, and when, comes from Hibou through
    # /notifications. Only resending what the watch hasn't confirmed is left here.
    scheduler = AsyncIOScheduler()
    # Dispatch itself isn't a job here: it's app/notify/dispatcher.py::run_dispatch_loop, woken
    # as soon as anything is enqueued (started in app/main.py's lifespan).
    scheduler.add_job(
        _requeue_tick, "interval", seconds=settings.dispatch_tick_seconds, id="requeue_tick"
    )
    scheduler.add_job(
        _requeue_undelivered_tick,
        "interval",
        seconds=settings.dispatch_tick_seconds,
        id="requeue_undelivered_tick",
    )
    return scheduler
