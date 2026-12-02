"""Tells Hibou what a user's phone and watch just did, as it happens: the phone connecting or
leaving, the watch answering or pressed, a position, a heart rate. Hibou owns everything built on
these (reminders' follow-up, places, the watch's state on its pages); Diddy only passes them on.

Each event's body is signed with the user's own API key (HMAC-SHA256, `X-Diddy-Signature:
sha256=<hex>`): the key says whose memory it lands in on Hibou's side, with no user id in the
request and no other shared secret. Telling is best effort and never holds up the socket: Hibou
still reads the outbox for the presses themselves, so a lost event only delays what it shows."""

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel

from app.config import settings
from app.schemas import AckMessage, HeartRateMessage, LocationMessage

logger = logging.getLogger("diddy.notify.hibou")

_pending: set[asyncio.Task] = set()  # keeps each send alive until it ends


def _at(timestamp_millis: int | None = None) -> str:
    moment = datetime.fromtimestamp(timestamp_millis / 1000, tz=UTC) if timestamp_millis else datetime.now(UTC)
    return moment.isoformat()


def phone_event(connected: bool) -> dict[str, Any]:
    return {"type": "phone", "connected": connected, "at": _at()}


def message_event(msg_type: str, message: BaseModel) -> dict[str, Any] | None:
    """What Hibou is told of a message from the phone, or None for nothing."""
    match message:
        case AckMessage():
            return {"type": "ack", "action": message.action, "at": _at()}
        case HeartRateMessage():
            return {"type": "heart_rate", "bpm": message.bpm, "at": _at(message.timestamp)}
        case LocationMessage():
            return {
                "type": "location",
                "latitude": message.latitude,
                "longitude": message.longitude,
                "accuracy_m": message.accuracy,
                "at": _at(message.timestamp),
            }
    if msg_type in ("delivered", "watch_ready"):
        return {"type": "watch", "at": _at()}
    return None


def signed(api_key: str, event: dict[str, Any]) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(event, separators=(",", ":")).encode()
    signature = hmac.new(api_key.encode(), body, hashlib.sha256).hexdigest()
    return body, {"content-type": "application/json", "x-diddy-signature": f"sha256={signature}"}


async def _send(api_key: str, event: dict[str, Any]) -> None:
    body, headers = signed(api_key, event)
    try:
        async with httpx.AsyncClient(timeout=settings.hibou_timeout_seconds) as client:
            response = await client.post(settings.hibou_events_url, content=body, headers=headers)
        if response.status_code >= 400:
            logger.info("Hibou refused a %s event: %s", event["type"], response.status_code)
    except httpx.HTTPError as error:
        logger.info("Could not tell Hibou of a %s event: %s", event["type"], type(error).__name__)


def tell(api_key: str, event: dict[str, Any] | None) -> None:
    """Send `event` to Hibou in the background, if Hibou is set up and there is one."""
    if event is None or not settings.hibou_events_url:
        return
    task = asyncio.get_running_loop().create_task(_send(api_key, event))
    _pending.add(task)
    task.add_done_callback(_pending.discard)
