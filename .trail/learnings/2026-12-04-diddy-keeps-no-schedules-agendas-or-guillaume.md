---
title: "Diddy keeps no schedules, agendas or lists now that Hibou owns them, and the table drop runs only after a backup and Hibou's import"
author: Guillaume
date: 2026-12-04
branch: cleanup/hibou-owns-features
id: l-776aef7c
scope: repo
status: active
src: agent
touches:
  - ".env.example"
  - ARCHITECTURE.md
  - README.md
  - app/config.py
  - app/main.py
  - app/models.py
---

## Decided
- On 2026-12-04 Diddy became only the phone and watch link: Hibou queues every reminder with POST /notifications, and Diddy delivers it, resends it and passes events back. Its schedules, ICS sources, CalDAV lists, places, digest and frontend were removed on a branch that lands at the switch-over, not before.
- The migration that drops those tables has no way back but the diddy.db backup. Order at the switch-over: back up diddy.db, run Hibou's `owl import-diddy --apply` on that copy, then `alembic upgrade head`.
- The old RuleType values (daily_schedule, ics_reminder, daily_digest, place_arrival) stay: old notification rows carry them, and GET /notifications, which Hibou reads for the watch history, validates them.

## Watch out
- pydantic-settings defaults to extra="forbid" for keys read from .env: a server .env written from the old .env.example (DIDDY_ICS_REFRESH_SECONDS, DIDDY_ALLOW_PRIVATE_FEED_URLS) would have stopped the trimmed Diddy from starting. Settings now use extra="ignore", and a test pins it.
- The live nginx file on the host still lists /schedules, /ics-sources and /todo-lists and serves frontend/dist: clean it up at the switch-over.
- Heart rate and location history is still stored, but nothing reads it from Diddy (Hibou keeps its own copy from the webhook). Dropping it is the user's call.

In the code: branch cleanup/hibou-owns-features; alembic/versions/e5b2d7a9c3f1_drop_what_hibou_owns.py; app/config.py model_config extra="ignore"; tests/test_config.py; deploy/nginx.conf.example.
