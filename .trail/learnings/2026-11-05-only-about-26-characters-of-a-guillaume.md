---
title: "Only about 26 characters of a reminder's text fit on the watch, far less than the 60 bytes it accepts"
author: Guillaume
date: 2026-11-05
branch: main
id: l-2464c5d9
scope: repo
status: active
src: agent
touches:
  - frontend/src/kinds.ts
---

## Decided
Display code may change how a reminder looks on the web, but what goes to the watch stays as it is: a short generic title line plus the text. "Hibou" joins "Reminder" as a title the web UI hides, because it only says where a reminder came from.

## Watch out
The 60-byte limit is a storage limit, not what can be read. Worked out from the firmware source, not confirmed on a real watch: at 28px each line holds about 13 characters, and a dismissible reminder with snooze options shows only 2 lines of body before the Done button covers the rest. Anything longer is cut off with no warning. French accents take 2 bytes each, so they also use up the 60 bytes faster.
The title sits above the body at a fixed height, so a title that wraps runs into the body, and an empty title frees no space. Getting more room takes a firmware layout change.

In the code: the screen layout is in InfiniTime's src/displayapp/screens/Reminder.cpp (title y=24, body y=56, Done button from y=130, snooze row from y=180), textSize in ReminderController.h, and headline() in frontend/src/kinds.ts. Callers should keep text near 26 characters.
