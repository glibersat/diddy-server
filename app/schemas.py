from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models import AckAction, NotificationChannel, NotificationStatus, ReminderKind, RuleType


REMINDER_TEXT_BYTES = 60  # see companion-android/docs/backend-protocol.md


def _validate_timezone(value: str) -> str:
    """Reject anything ZoneInfo can't load."""
    try:
        ZoneInfo(value)
    except ZoneInfoNotFoundError as e:
        raise ValueError(f"Unknown timezone: {value!r}") from e
    return value


class UserCreate(BaseModel):
    email: str
    timezone: str = "Europe/Paris"

    _validate_timezone = field_validator("timezone")(_validate_timezone)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    api_key: str
    timezone: str
    phone_seen_at: datetime | None = None
    watch_seen_at: datetime | None = None
    phone_connected: bool = False  # filled in from ConnectionManager, not stored


class UserUpdate(BaseModel):
    timezone: str | None = None

    _validate_timezone = field_validator("timezone")(
        lambda v: v if v is None else _validate_timezone(v)
    )


class AckMessage(BaseModel):
    """Inbound WS message from the companion app, mirroring the BLE Ack characteristic."""

    type: str
    action: str
    snoozedMinutes: int = 0


class DeliveredMessage(BaseModel):
    """Inbound WS message confirming a `trigger`'s BLE write to the watch actually completed -
    distinct from `AckMessage`, which means the wearer acted on it."""

    type: str


class WatchReadyMessage(BaseModel):
    """Inbound WS message: the phone's BLE connection to the watch just became ready (including
    a reconnect after being out of range/off). Prompts an immediate retry of anything `sent` but
    never `delivered`, instead of waiting for `requeue_undelivered`'s timeout."""

    type: str


class HeartRateMessage(BaseModel):
    """Inbound WS message, one per reading the watch produces - see
    companion-android/docs/backend-protocol.md. `timestamp` is milliseconds since epoch, stamped
    by the phone on receipt.

    `bpm` must be positive: InfiniTime notifies 0 while it has no reading yet (sensor warming up,
    ambient light, gave up), and that is not a measurement."""

    type: str
    bpm: int = Field(gt=0, lt=256)
    timestamp: int


class LocationMessage(BaseModel):
    """Inbound WS message, one per periodic position sample the companion app reports - see
    companion-android/docs/backend-protocol.md. `timestamp` is milliseconds since epoch, stamped
    by the phone on receipt, same convention as `HeartRateMessage`."""

    type: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: float | None = None
    timestamp: int


class RingPhoneOut(BaseModel):
    delivered: bool


class AlertCreate(BaseModel):
    """A light, fire-and-forget notification sent over the BLE-standard Alert Notification
    Service, not the custom Reminder/Trigger pipeline - no dismiss/snooze options, no ack, no
    persistence or retry."""

    message: str = Field(max_length=100)


class AlertOut(BaseModel):
    delivered: bool


LABEL_BYTES = 16  # ReminderController::labelSize on the watch


class ReminderLabels(BaseModel):
    """Button labels for the watch. `done` replaces DONE, `later` the first snooze button's
    "N min", and a `decline` adds a "not today" button, acked as `declined`. ASCII only: the
    watch's button font has no accented letters."""

    done: str = ""
    later: str = ""
    decline: str = ""

    @field_validator("done", "later", "decline")
    @classmethod
    def fits_a_button(cls, label: str) -> str:
        if not label.isascii():
            raise ValueError("labels must be ASCII: the watch can't draw accents")
        if len(label) > LABEL_BYTES:
            raise ValueError(f"labels are at most {LABEL_BYTES} characters")
        return label


class NotificationCreate(BaseModel):
    """Queued and retried like the scheduler's notifications. `dedupe_key` is chosen by the caller,
    so a retry after a lost response can't buzz twice.

    Medication is refused: those reminders must come from a schedule the wearer set up, and they
    take priority over everything else on the watch."""

    dedupe_key: str = Field(min_length=1, max_length=128)
    title: str = "Reminder"
    body: str = Field(min_length=1)
    channel: NotificationChannel = NotificationChannel.reminder
    kind: ReminderKind = ReminderKind.generic
    scheduled_for: AwareDatetime | None = None
    dismissible: bool = True
    snooze_minutes: list[int] = Field(default_factory=lambda: [5, 15])
    labels: ReminderLabels | None = None

    @field_validator("kind")
    @classmethod
    def refuse_medication(cls, kind: ReminderKind) -> ReminderKind:
        if kind == ReminderKind.medication:
            raise ValueError("medication reminders can't be queued over the API")
        return kind

    @field_validator("snooze_minutes")
    @classmethod
    def snooze_is_positive(cls, minutes: list[int]) -> list[int]:
        if any(minute <= 0 for minute in minutes):
            raise ValueError("snooze_minutes must be positive")
        return minutes

    @model_validator(mode="after")
    def fits_the_watch(self) -> "NotificationCreate":
        """Alert text is limited to 100 bytes, and a reminder's title and body to 60 bytes each.
        The watch would silently cut anything longer."""
        limit = 100 if self.channel == NotificationChannel.alert else REMINDER_TEXT_BYTES
        if len(self.body.encode()) > limit:
            raise ValueError(f"body is longer than {limit} bytes")
        if len(self.title.encode()) > REMINDER_TEXT_BYTES:
            raise ValueError(f"title is longer than {REMINDER_TEXT_BYTES} bytes")
        if not self.dismissible and not self.snooze_minutes:
            raise ValueError("dismissible=False requires at least one snooze_minutes entry")
        if self.labels is not None and self.channel == NotificationChannel.alert:
            raise ValueError("labels only apply to reminders")
        return self


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    rule_type: RuleType
    rule_id: str
    scheduled_for: datetime
    title: str
    body: str
    channel: NotificationChannel
    kind: ReminderKind
    dismissible: bool
    snooze_minutes: list[int]
    labels: dict[str, str] | None = None
    status: NotificationStatus
    sent_at: datetime | None
    delivered_at: datetime | None
    send_attempts: int
    error: str | None
    ack_action: AckAction | None
    ack_snoozed_minutes: int | None
    acked_at: datetime | None
    snooze_count: int
