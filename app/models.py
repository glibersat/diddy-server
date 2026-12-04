import secrets
import uuid
from datetime import datetime, timedelta, UTC
from enum import Enum

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.db import Base, UTCDateTime


def _uuid() -> str:
    return uuid.uuid4().hex


def _api_key() -> str:
    return secrets.token_urlsafe(32)


def _now() -> datetime:
    return datetime.now(UTC)


def _default_expiry() -> datetime:
    return datetime.now(UTC) + timedelta(hours=settings.notification_ttl_hours)


class ReminderKind(str, Enum):
    """Matches InfiniTime's ReminderService `kind` byte (icon/accent only)."""

    generic = "generic"
    medication = "medication"
    appointment = "appointment"


class NotificationChannel(str, Enum):
    """Which BLE service on the watch a Notification is delivered through - see
    app/notify/dispatcher.py's payload builder. `reminder` uses the custom Reminder/Trigger
    characteristic (dismissible/snoozable, expects an on-watch ack). `alert` uses the
    BLE-standard Alert Notification Service instead: a one-shot message with no dismiss/snooze
    options and no ack step - see app/notify/ack.py::record_delivered, which closes an alert's
    lifecycle out on delivery confirmation alone."""

    reminder = "reminder"
    alert = "alert"


class NotificationStatus(str, Enum):
    pending = "pending"  # queued, not yet sent over the companion WebSocket
    sent = "sent"  # delivered to the phone, awaiting an ack (or resend after timeout)
    acked = "acked"  # wearer snoozed or dismissed it on-watch
    failed = "failed"  # no connected device, or gave up after max_send_attempts


class RuleType(str, Enum):
    """Where a notification came from. Hibou sends `manual` ones only; the others are Diddy's
    own reminders from before Hibou took them over, kept so old rows still read."""

    daily_schedule = "daily_schedule"
    ics_reminder = "ics_reminder"
    manual = "manual"
    daily_digest = "daily_digest"
    place_arrival = "place_arrival"


class AckAction(str, Enum):
    snoozed = "snoozed"
    dismissed = "dismissed"
    # "Not today": only possible on a reminder sent with a decline label.
    declined = "declined"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    api_key: Mapped[str] = mapped_column(String, unique=True, index=True, default=_api_key)
    timezone: Mapped[str] = mapped_column(String, default="UTC")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)

    # When the companion app was last heard from: its WebSocket opening, any message on it, or it
    # closing. Whether it is connected right now lives only in memory (ConnectionManager), so this
    # is what tells a client like Hibou how long the phone - and so every reminder - has been away.
    phone_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # When the watch itself last answered through the phone: a delivery confirmation, a press, its
    # Bluetooth link coming back, or a heart rate. Anything sent after this and never confirmed
    # means the phone is up but can't reach the watch.
    watch_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

class Notification(Base):
    """Outbox/audit log. `rule_type` + `dedupe_key` is the seam future rule types plug into.

    `status == sent` only means the phone's WebSocket accepted the bytes - the companion app
    drops the message silently if it isn't currently connected to the watch over BLE. `delivered_at`
    is the stronger signal: the phone's BLE write actually completed, reported back as a `delivered`
    message. For `channel == reminder`, `status` still tracks the wearer's snooze/dismiss `ack` on
    top of that, since delivery to the watch and the wearer acting on it are different things; for
    `channel == alert` there is no ack step, so `record_delivered` (app/notify/ack.py) closes the
    lifecycle out itself as soon as `delivered_at` is set.
    """

    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("dedupe_key", name="uq_notification_dedupe_key"),)

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    rule_type: Mapped[RuleType] = mapped_column(String)
    rule_id: Mapped[str] = mapped_column(String)
    dedupe_key: Mapped[str] = mapped_column(String, unique=True, index=True)
    scheduled_for: Mapped[datetime] = mapped_column(UTCDateTime)
    title: Mapped[str] = mapped_column(String)
    body: Mapped[str] = mapped_column(String)

    channel: Mapped[NotificationChannel] = mapped_column(String, default=NotificationChannel.reminder)
    kind: Mapped[ReminderKind] = mapped_column(String, default=ReminderKind.generic)
    dismissible: Mapped[bool] = mapped_column(default=True)
    snooze_minutes: Mapped[list[int]] = mapped_column(JSON, default=list)
    # Button labels for the watch, {"done", "later", "decline"}, each optional - see
    # InfiniTime/doc/ReminderService.md. NULL keeps the watch's own DONE and "N min".
    labels: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)

    status: Mapped[NotificationStatus] = mapped_column(String, default=NotificationStatus.pending)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Past this, the dispatcher gives up (`failed`, error "Expired") instead of sending or
    # nagging again - e.g. an ICS reminder is pointless once its event has started. NULL (rows
    # from before this column existed) means no expiry.
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True, default=_default_expiry)
    send_attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(String, nullable=True)

    ack_action: Mapped[AckAction | None] = mapped_column(String, nullable=True)
    ack_snoozed_minutes: Mapped[int | None] = mapped_column(nullable=True)
    acked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Every Snooze press on this reminder; `ack_action` only says what the last press was.
    snooze_count: Mapped[int] = mapped_column(default=0, server_default="0")

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
