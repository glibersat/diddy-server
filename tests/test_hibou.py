"""What Diddy passes on to Hibou, signed with the user's own key."""

import asyncio
import hashlib
import hmac
import json
import time

import httpx
import pytest

from app.config import settings
from app.notify import hibou
from app.routers import ws
from app.schemas import AckMessage, DeliveredMessage, HeartRateMessage, LocationMessage, WatchReadyMessage

# The fixtures of the WebSocket tests: a file database and a client on the /ws router.
from tests.test_ws import client, session_factory, ws_user  # noqa: F401


def test_each_message_becomes_the_event_hibou_reads():
    ack = hibou.message_event("ack", AckMessage(type="ack", action="snoozed", snoozedMinutes=5))
    assert ack["type"] == "ack" and ack["action"] == "snoozed" and ack["at"]
    beat = hibou.message_event("heart_rate", HeartRateMessage(type="heart_rate", bpm=64, timestamp=1735689600000))
    assert beat == {"type": "heart_rate", "bpm": 64, "at": "2025-01-01T00:00:00+00:00"}
    place = hibou.message_event(
        "location",
        LocationMessage(type="location", latitude=48.1, longitude=-1.6, accuracy=12, timestamp=1735689600000),
    )
    assert place == {
        "type": "location",
        "latitude": 48.1,
        "longitude": -1.6,
        "accuracy_m": 12,
        "at": "2025-01-01T00:00:00+00:00",
    }
    for kind, message in (("delivered", DeliveredMessage(type="delivered")), ("watch_ready", WatchReadyMessage(type="watch_ready"))):
        assert hibou.message_event(kind, message)["type"] == "watch"


def test_the_body_is_signed_with_the_users_key():
    body, headers = hibou.signed("ada-key", {"type": "watch", "at": "2025-01-01T00:00:00+00:00"})
    expected = hmac.new(b"ada-key", body, hashlib.sha256).hexdigest()
    assert headers["x-diddy-signature"] == f"sha256={expected}"
    assert json.loads(body) == {"type": "watch", "at": "2025-01-01T00:00:00+00:00"}


def test_nothing_is_sent_when_hibou_is_not_set_up(monkeypatch):
    monkeypatch.setattr(settings, "hibou_events_url", "")
    sent = []
    monkeypatch.setattr(hibou, "_send", lambda *args: sent.append(args))
    hibou.tell("ada-key", {"type": "watch", "at": "x"})  # no running loop needed: nothing to do
    assert sent == []


def test_an_event_reaches_hibou_and_a_refusal_or_an_outage_is_only_logged(monkeypatch):
    monkeypatch.setattr(settings, "hibou_events_url", "https://hibou.example/api/diddy/events")
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(204 if len(seen) == 1 else 503)

    real = httpx.AsyncClient
    monkeypatch.setattr(hibou.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(answer), **kw))

    async def run():
        hibou.tell("ada-key", {"type": "watch", "at": "x"})
        hibou.tell("ada-key", {"type": "watch", "at": "y"})
        await asyncio.gather(*hibou._pending)

    asyncio.run(run())
    assert [r.url.path for r in seen] == ["/api/diddy/events"] * 2
    body, headers = hibou.signed("ada-key", {"type": "watch", "at": "x"})
    assert seen[0].content == body and seen[0].headers["x-diddy-signature"] == headers["x-diddy-signature"]

    def down(request):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(hibou.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(down), **kw))
    asyncio.run(hibou._send("ada-key", {"type": "watch", "at": "z"}))  # does not raise


def test_the_socket_passes_on_the_phone_coming_and_going_and_what_it_sends(client, ws_user, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(ws, "tell", lambda key, event: event and told.append((key, event)))
    with client.websocket_connect("/ws", headers={"X-API-Key": ws_user.api_key}) as conn:
        conn.send_json({"type": "heart_rate", "bpm": 72, "timestamp": 1735689600000})
        conn.receive_json()
        conn.send_json({"type": "not-a-thing"})
    deadline = time.monotonic() + 2
    while len(told) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert {key for key, _ in told} == {ws_user.api_key}
    kinds = [(e["type"], e.get("connected")) for _, e in told]
    assert kinds == [("phone", True), ("heart_rate", None), ("phone", False)]


@pytest.fixture(autouse=True)
def _no_hibou_by_default(monkeypatch):
    monkeypatch.setattr(settings, "hibou_events_url", "")
