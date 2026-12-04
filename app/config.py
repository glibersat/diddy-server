from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # A setting that no longer exists (the old ICS, to-do and digest ones) is ignored, so a
    # server's .env written for an older Diddy doesn't stop it from starting.
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DIDDY_", extra="ignore")

    database_url: str = "sqlite:///./diddy.db"
    default_timezone: str = "UTC"

    dispatch_tick_seconds: int = 15

    # A `trigger` over the companion WebSocket is fire-and-forget: no delivery guarantee, and no
    # ack unless the wearer explicitly snoozes/dismisses. Resend un-acked notifications so a
    # missed one doesn't just silently vanish.
    ack_timeout_seconds: int = 300
    max_send_attempts: int = 5

    # Separate, much shorter timeout for the `delivered` confirmation (BLE write to the watch
    # actually completed) - a phone that's connected to the backend but not to the watch drops
    # the trigger with no signal at all, so we can't afford to wait as long as ack_timeout_seconds
    # before assuming that happened and resending. The companion app's `watch_ready` message
    # (app/notify/dispatcher.py::resend_now) handles the common case - reconnecting to the watch -
    # near-instantly; this timeout is just the fallback for when that message itself is lost, so
    # it can stay short.
    delivery_timeout_seconds: int = 20

    # Default wall-clock lifetime of a Notification (`Notification.expires_at`) for producers
    # that don't set a tighter one - past it, the dispatcher stops sending/nagging and a
    # `watch_ready` reconnect won't revive it, so a long absence doesn't replay stale reminders.
    notification_ttl_hours: int = 24

    # How long one WebSocket send may take before that socket is treated as dead and dropped -
    # without it, a single stalled client (full TCP buffer) holds up dispatch for every user.
    ws_send_timeout_seconds: float = 5

    # Hibou's /api/diddy/events: each user's phone and watch events are passed on there, signed
    # with that user's API key (app/notify/hibou.py). Empty: nothing is passed on.
    hibou_events_url: str = ""
    hibou_timeout_seconds: float = 5


settings = Settings()
