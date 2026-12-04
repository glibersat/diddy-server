---
title: "Heart rate readings are kept on the phone until the server acks them, because background samples arrive while the phone sleeps"
author: Guillaume
date: 2026-11-17
branch: main
id: l-47c2f854
scope: repo
status: active
src: agent
touches:
  - README.md
  - app/notify/heart_rate.py
  - app/routers/ws.py
  - app/schemas.py
  - tests/test_heart_rate.py
  - tests/test_ws.py
---

## Decided
- Each heart rate reading stays in a queue on the phone, saved to disk, until the server replies `heart_rate_ack`. The phone resends the whole queue on every new connection. If no ack comes within 15 s it assumes the socket is dead and reconnects.
- The server dedupes on (user, timestamp, bpm) in code, not with a DB unique constraint. A resend is exactly the same pair, and a migration with a constraint could fail on existing duplicate rows.
- bpm 0 is dropped on both the phone and the server: InfiniTime notifies 0 whenever it has no reading.
- When a working BLE link drops, the phone reconnects with `autoConnect=true`, right away and without the backoff timer.

## Tried and ruled out
- Sending each reading once, with no retry: background samples (every 30 min) are taken while the phone is in deep sleep. By then the WebSocket is often half-dead and the Handler-based reconnect timers have stood still (they run on uptime), so almost every reading was lost.

## Watch out
- The firmware only notifies when the value changes, so two identical readings in a row never reach the phone. Only a firmware change can fix that.
- The firmware keeps no history: a sample taken while the BLE link is down is lost for good.

In the code: server app/routers/ws.py `_on_heart_rate` returns the ack; app/notify/heart_rate.py dedupes. Android BackendClient.kt `pendingHeartRates`, pref `pending_heart_rates`, `HEART_RATE_ACK_TIMEOUT_MS`; BridgeService.kt `watchWasReady` / `attemptConnect(autoConnect)`.
