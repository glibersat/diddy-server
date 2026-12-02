from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DIDDY_")

    database_url: str = "sqlite:///./diddy.db"
    default_timezone: str = "UTC"

    daily_tick_seconds: int = 60
    # How often to check ICS sources for due reminders - NOT how often their feeds get
    # re-fetched (that's each source's own `refresh_minutes`, throttled separately - see
    # app/scheduler/ics.py::run_ics_source_tick). This interval is the ceiling on how late a
    # reminder can arrive relative to its offset, so it's worth keeping short: the due-check
    # itself is cheap, it only hits the network for sources whose fetch cache is stale.
    ics_refresh_seconds: int = 60
    todo_refresh_seconds: int = 300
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

    # ICS feeds and CalDAV lists are fetched server-side from user-supplied URLs, so by default
    # anything resolving to a loopback/private/link-local address (including via a redirect) is
    # refused - otherwise any user could make the server probe its own internal network. Set
    # true for a trusted-LAN deployment whose calendars live on the LAN (Nextcloud, Radicale...).
    allow_private_feed_urls: bool = False

    # Hibou's /api/diddy/events: each user's phone and watch events are passed on there, signed
    # with that user's API key (app/notify/hibou.py). Empty: nothing is passed on.
    hibou_events_url: str = ""
    hibou_timeout_seconds: float = 5


settings = Settings()
