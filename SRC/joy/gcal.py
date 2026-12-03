#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
The calendars Beto and Ana share with Joy. Reading uses the read-only
token (google_api.py); titles and places come from whoever made the event,
so they are shown as data, cleaned (untrusted.py). Adding an event uses the
assistant token, only on a calendar where she is a writer or owner, and
marks it as hers (addedBy = joy). She may remove only an event she added.

    python3 SRC/joy/gcal.py calendars                    # name, her access role, id
    python3 SRC/joy/gcal.py events [--days 7]
    python3 SRC/joy/gcal.py add --calendar <id> --title "Dentist"
        --start 2026-11-20T10:00 --end 2026-11-20T11:00 [--location "..."] [--description "..."]
    python3 SRC/joy/gcal.py add --calendar <id> --title "Birthday" --date 2026-11-20
    python3 SRC/joy/gcal.py remove --calendar <id> --event <eventId>

Times are local Dominican time (America/Santo_Domingo).
"""

import argparse
import datetime as dt
import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import google_api as g  # noqa: E402
from untrusted import clean  # noqa: E402

AST = dt.timezone(dt.timedelta(hours=-4), "AST")
TIMEZONE = "America/Santo_Domingo"
WRITER_ROLES = ("writer", "owner")
ADDED_BY = "joy"


def _moment(value):
    # Python before 3.11 does not read a trailing "Z".
    return dt.datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)


def calendars(name=g.READER):
    return [c for c in g.call(f"{g.CALENDAR}/users/me/calendarList", name=name).get("items", [])
            if not c.get("hidden")]


def _event_url(calendar_id, event_id=None):
    url = f"{g.CALENDAR}/calendars/{urllib.parse.quote(calendar_id, safe='')}/events"
    return url + (f"/{urllib.parse.quote(event_id, safe='')}" if event_id else "")


def _local(value, label):
    try:
        out = dt.datetime.fromisoformat(value)
    except ValueError:
        raise g.GoogleError(f"{label} must look like 2026-11-20T10:00, not {value!r}")
    if out.tzinfo is not None:
        raise g.GoogleError(f"{label} is local Dominican time; leave the time zone out ({value!r})")
    return out


def _day(value):
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise g.GoogleError(f"--date must look like 2026-11-20, not {value!r}")


def add_event(calendar_id, title, start=None, end=None, date=None, location=None, description=None):
    """Add an event as Joy and return what Google made. Times are local
    Dominican time; `date` alone makes an all-day event."""
    if not title or not title.strip():
        raise g.GoogleError("an event needs a title")
    if date:
        if start or end:
            raise g.GoogleError("use --date for an all-day event, or --start and --end, not both")
        day = _day(date)
        when = {"start": {"date": day.isoformat()}, "end": {"date": (day + dt.timedelta(days=1)).isoformat()}}
    else:
        if not (start and end):
            raise g.GoogleError("give --start and --end (2026-11-20T10:00), or --date for an all-day event")
        first, last = _local(start, "--start"), _local(end, "--end")
        if last <= first:
            raise g.GoogleError("the event ends before it starts (--end must be after --start)")
        when = {"start": {"dateTime": first.isoformat(timespec="seconds"), "timeZone": TIMEZONE},
                "end": {"dateTime": last.isoformat(timespec="seconds"), "timeZone": TIMEZONE}}
    role = access_role(calendar_id)
    if role not in WRITER_ROLES:
        raise g.GoogleError(f"she may not add events to {calendar_id}: her access there is {role!r}, "
                            "and it needs to be writer or owner. Ask whoever owns it to change the sharing.")
    body = {"summary": title.strip(), **when, "extendedProperties": {"private": {"addedBy": ADDED_BY}}}
    if location:
        body["location"] = location
    if description:
        body["description"] = description
    return g.call(_event_url(calendar_id), name=g.ASSISTANT, method="POST", body=body)


def access_role(calendar_id):
    """Her role on a calendar. A calendar shared with her shows in her list
    only once the invitation email is accepted, but the sharing works from
    the start, and the events list says the role either way."""
    for c in calendars(g.ASSISTANT):
        if c["id"] == calendar_id:
            return c.get("accessRole")
    try:
        return g.call(_event_url(calendar_id), {"maxResults": 1}, name=g.ASSISTANT).get("accessRole")
    except g.GoogleError as e:
        raise g.GoogleError(f"{calendar_id} is not shared with her ({e})") from None


def remove_event(calendar_id, event_id):
    """Remove an event, but only one Joy added herself."""
    url = _event_url(calendar_id, event_id)
    event = g.call(url, name=g.ASSISTANT)
    if ((event.get("extendedProperties") or {}).get("private") or {}).get("addedBy") != ADDED_BY:
        raise g.GoogleError("she did not add that event, so she will not remove it; ask Beto or Ana")
    g.call(url, name=g.ASSISTANT, method="DELETE")
    return event


def events(days=7, now=None):
    """Every event of the next `days` days, across the calendars shared with
    her, in order."""
    now = now or dt.datetime.now(AST)
    out = []
    for cal in calendars():
        page = g.call(f"{g.CALENDAR}/calendars/{urllib.parse.quote(cal['id'], safe='')}/events", {
            "timeMin": now.isoformat(), "timeMax": (now + dt.timedelta(days=days)).isoformat(),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": 100})
        for e in page.get("items", []):
            start = e.get("start", {})
            all_day = "dateTime" not in start
            when = (dt.datetime.fromisoformat(start["date"]).replace(tzinfo=AST) if all_day
                    else _moment(start["dateTime"]).astimezone(AST))
            out.append({"when": when, "all_day": all_day, "title": clean(e.get("summary", ""), 120)[0],
                        "where": clean(e.get("location", ""), 80)[0],
                        "calendar": cal.get("summaryOverride") or cal.get("summary", "")})
    return sorted(out, key=lambda e: e["when"])


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description="Joy's shared calendars: read, add her own events, remove them again.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("calendars", help="the calendars shared with her")
    sub.add_parser("events", help="what is coming").add_argument("--days", type=int, default=7)
    p = sub.add_parser("add", help="add an event (writer or owner calendars only)")
    p.add_argument("--calendar", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--start", help="local time, 2026-11-20T10:00")
    p.add_argument("--end", help="local time, 2026-11-20T11:00")
    p.add_argument("--date", help="all-day event, 2026-11-20")
    p.add_argument("--location")
    p.add_argument("--description")
    p = sub.add_parser("remove", help="remove an event she added herself")
    p.add_argument("--calendar", required=True)
    p.add_argument("--event", required=True)
    a = ap.parse_args()
    try:
        if a.cmd == "calendars":
            found = calendars()
            for c in found:
                print(f"{c.get('summaryOverride') or c.get('summary', '')}  ({c.get('accessRole')})  {c['id']}")
            if not found:
                print("no calendars shared with her yet")
        elif a.cmd == "add":
            made = add_event(a.calendar, a.title, a.start, a.end, a.date, a.location, a.description)
            start = made.get("start", {})
            print(f"added {made.get('id')}  {start.get('dateTime') or start.get('date')}  {made.get('htmlLink', '')}")
        elif a.cmd == "remove":
            gone = remove_event(a.calendar, a.event)
            print(f"removed {a.event}  {clean(gone.get('summary', ''), 80)[0]}")
        else:
            for e in events(a.days):
                when = f"{e['when']:%a %Y-%m-%d}" + (" all day" if e["all_day"] else f" {e['when']:%H:%M}")
                where = f"  @ {e['where']}" if e["where"] else ""
                print(f"{when}  {e['title']}{where}  ({e['calendar']})")
    except g.GoogleError as e:
        print(f"STOP -- {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
