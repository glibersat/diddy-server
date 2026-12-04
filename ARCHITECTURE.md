# Architecture

Status as of 2026-12-04. Written so a fresh session (or a cleared context) can pick up the
project without re-deriving any of this.

## What this is

The link between Hibou and the wearer's watch, through a companion phone app. Hibou decides what
to remind and when, and queues each reminder with `POST /notifications`; Diddy delivers it, resends
it until the watch confirms it, and passes the watch's and phone's events back to Hibou. Diddy
decides nothing on its own: its daily schedules, ICS sources, CalDAV lists, places and digest moved
to Hibou on 2026-12-04 (migration `e5b2d7a9c3f1` drops their tables).

Sibling repos in `/home/glibersat/Sources/diddy/`:
- `InfiniSim/InfiniTime/` — the watch firmware (InfiniTime fork) and simulator. Its
  `doc/ReminderService.md` defines the BLE contract this server's delivery protocol mirrors.
- `companion-android/` — the old phone app (Hibou's `the_owl/android` replaces it at the switch-over) that relays between this server and the watch over BLE.
  Its `docs/backend-protocol.md` is the authoritative spec for the WebSocket protocol described
  below; this server is the "backend" side of that doc.

**When touching delivery/protocol code, read those two docs first** — this file summarizes them
but they're the source of truth, and the companion app / firmware are developed independently.

## Delivery protocol (the load-bearing decision)

Originally built against generic FCM/APNs push, then rebuilt once the companion app's actual
protocol was found. Delivery is **not** push notifications — it's a persistent WebSocket:

- Companion app connects to `ws://<host>/ws` with its API key in an `X-API-Key` header (the
  older `?api_key=<key>` query param still works) and stays connected (auto-reconnect with
  backoff is the phone's job, not this server's).
- Backend → phone: `{"type": "trigger", "kind": ..., "dismissible": ..., "snoozeMinutes": [...],
  "title": ..., "body": ...}`, plus `"labels": {"done", "later", "decline"}` when the
  notification has its own button labels (a `decline` adds a "not today" button, acked as
  `declined`). Fire-and-forget — sending it doesn't mean the watch showed it, and
  if the phone isn't BLE-connected to the watch the trigger is silently dropped with no error
  back to us.
- Phone → backend: `{"type": "ack", "action": "snoozed"|"dismissed"|"declined", "snoozedMinutes": int}`,
  sent only when the wearer explicitly snoozes or dismisses on-watch. No notification ID is
  included — the protocol assumes (like the watch firmware) that only one reminder is active at
  a time, so we match an incoming ack to **the most recently `sent` notification for that
  user** (`app/notify/ack.py::record_ack`). Each ack, delivery and `watch_ready` is passed on to
  Hibou (`app/notify/hibou.py`), which decides what happens next.
- There is no ack for "reminder timed out," "was replaced by a newer trigger," or "re-fired after
  a snooze expires" — snooze re-arming happens entirely on-watch, invisible to the backend.
- Invariant carried over from the firmware (`ReminderController::Options`): if `dismissible` is
  `false`, `snooze_minutes` must be non-empty, or the wearer could never clear it. Enforced in
  `app/schemas.py::NotificationCreate`.

Because delivery has no guarantee and acks are the only proof of confirmation, unacknowledged
notifications are periodically **resent**: `app/notify/dispatcher.py::requeue_unacked` flips a
`sent` notification back to `pending` once `DIDDY_ACK_TIMEOUT_SECONDS` has passed with no ack,
up to `DIDDY_MAX_SEND_ATTEMPTS` before giving up (`status = failed`). This is the "make sure the
reminder was actually done" mechanism.

Undelivered notifications (phone connected to the backend, but not to the watch over BLE - see
above) don't have to wait out `requeue_undelivered`'s `DIDDY_DELIVERY_TIMEOUT_SECONDS` timeout in
the common case: the companion app sends a `watch_ready` message as soon as its BLE connection to
the watch comes up (including reconnects), and `app/notify/dispatcher.py::resend_now` (wired in
`app/routers/ws.py`) immediately retries anything `sent`-but-not-`delivered` for that user. The
timeout-based `requeue_undelivered` job is still the fallback for when `watch_ready` itself
doesn't arrive.

## Data model (`app/models.py`)

- `User(id, email, api_key, timezone, phone_seen_at, watch_seen_at)` — one API key per user, sent
  as `X-API-Key` on HTTP requests and on the WebSocket. Hibou holds each person's key. No
  device table — a device is just "currently has a WebSocket open," tracked in memory.
- `Notification` — the outbox/audit log. `dedupe_key` is chosen by the caller (Hibou) and unique,
  so a retried `POST` can't buzz twice. `status` is `pending → sent → acked`, or `failed` if
  delivery/ack never happens within the retry budget or `expires_at` passes. `rule_type` is
  `manual` for everything Hibou queues; older rows keep Diddy's former rule types.
- No heart rate or position history: those only go on to Hibou, which keeps its own copy.

## Delivery jobs (`app/scheduler/jobs.py`, `app/notify/dispatcher.py`)

APScheduler jobs (`AsyncIOScheduler`, started/stopped in `app/main.py`'s lifespan) plus one
dispatch loop task. Sync jobs run on a thread pool, concurrently with the event loop, which is
why every `Notification` state change is a conditional UPDATE rather than load-modify-commit:

| Job | Interval (default) | Does |
|---|---|---|
| dispatch loop (not an APScheduler job) | on wake, else every 15s (`DIDDY_DISPATCH_TICK_SECONDS`) | `run_dispatch_loop` → `dispatch_pending` — sends every `pending` `Notification` oldest first over the recipient's WebSocket(s), claiming each row as `sent` before the send awaits, under a per-user lock. Woken as soon as `enqueue_notification` inserts a row or a requeue job flips one back. Anything past `expires_at` is marked `failed`/"Expired". |
| `requeue_tick` | 15s | `requeue_unacked` — resend-until-acked, described above. |
| `requeue_undelivered_tick` | 15s | `requeue_undelivered` — resend what the phone took but the watch never confirmed. |

Known sharp edge already hit once and fixed: SQLite round-trips lose Python `datetime` tzinfo and
plain-`String` enum columns lose their Python enum wrapper on any re-query/refresh. Don't do
naive `datetime` arithmetic or call `.value` on a column typed `Mapped[SomeStrEnum] =
mapped_column(String, ...)` — treat the attribute as "might be a bare `str` at any time" (our
enums subclass `str` specifically so this degrades safely).

## API surface

- `POST /users`, `GET/PATCH /users/me`
- `POST/GET /notifications`, `DELETE /notifications/{id}` (`app/routers/notifications.py`)
- `POST /alerts`, `POST /phone/ring`
- `WS /ws` (`app/routers/ws.py`) — companion app connection

Auth is the `X-API-Key` header (`app/auth.py::get_current_user`) for HTTP and the WebSocket alike;
the WebSocket also still accepts an `api_key` query param for older clients. Deliberately minimal per an earlier decision — no signup/session flow.

## Stack & layout

FastAPI + SQLAlchemy 2.0 + SQLite + APScheduler + httpx (to Hibou), Python ≥3.11, dependencies in `pyproject.toml`
managed with `uv` (`uv sync --extra dev`, venv at `.venv/`). Full layout and how to run/test:
see `README.md`.

## What's not built yet

- No auth beyond a bare API key, and `POST /users` is open (rate-limited in nginx).
