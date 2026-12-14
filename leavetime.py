#!/usr/bin/env python3
"""
leavetime - work out when to leave home for each duty in a roster calendar.

Flow:  roster ICS -> classify events (flight / simulator / ...) -> target arrival
       -> traffic-aware drive time -> "leave home" time (+ optional ICS feed)

Usage:
    python leavetime.py --config config.toml                 # fetch roster from URL in config
    python leavetime.py --config config.toml --file roster.ics
    python leavetime.py --config config.toml --ics out.ics   # also write a "leave home" feed
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tomllib
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from icalendar import Alarm, Calendar, Event


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #
@dataclass
class Profile:
    """How to recognise a type of duty and how to get there."""
    name: str                 # "flight", "sim", ...
    match: re.Pattern         # regex applied to the event title (SUMMARY)
    destination: str          # address
    origin: str | None        # overrides home address if set
    buffer_min: int           # time needed AFTER driving (parking, bus, walking)
    safety_min: int           # extra margin for traffic surprises


@dataclass
class Duty:
    profile: Profile
    title: str
    ref: str                  # flight number etc. (regex group "ref" if present)
    report: datetime          # when you must be reported/present (local tz)


@dataclass
class Plan:
    duty: Duty
    leave: datetime
    drive_min: int


@dataclass
class Unmatched:
    """A timed roster event that matched no profile (so you can spot new session types)."""
    title: str
    start: datetime


# --------------------------------------------------------------------------- #
# Roster parsing
# --------------------------------------------------------------------------- #
def load_roster(url: str | None, path: str | None) -> Calendar:
    if path:
        with open(path, "rb") as f:
            return Calendar.from_ical(f.read())
    if not url:
        raise SystemExit("No roster source: set [roster].url in config or use --file")
    req = urllib.request.Request(url.replace("webcal://", "https://"),
                                 headers={"User-Agent": "leavetime/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return Calendar.from_ical(r.read())


def to_local(dt, tz: ZoneInfo) -> datetime | None:
    """Normalise ICS DTSTART (datetime, or all-day date) to an aware local datetime."""
    if isinstance(dt, datetime):
        return dt.astimezone(tz) if dt.tzinfo else dt.replace(tzinfo=tz)
    return None  # all-day events have no clock time in DTSTART itself


DATE_RE = re.compile(r"Date:\s*(\d{1,2})/(\d{1,2})/(\d{2,4})")
TIME_RE = re.compile(r"Time:\s*(\d{1,2}):(\d{2})")


def parse_description(text: str, tz: ZoneInfo) -> datetime | None:
    """
    Fallback for rosters that only carry the times as text, e.g.
        Date: 01/12/26 - 02/12/26      (DD/MM/YY, possibly a range -> first date = start)
        Time: 18:15 - 00:15            (first time = start)
    """
    d, t = DATE_RE.search(text), TIME_RE.search(text)
    if not (d and t):
        return None
    day, month, year = int(d[1]), int(d[2]), int(d[3])
    if year < 100:
        year += 2000
    return datetime(year, month, day, int(t[1]), int(t[2]), tzinfo=tz)


def event_start(comp, tz: ZoneInfo, source: str) -> datetime | None:
    """source: 'auto' (DTSTART if it has a time, else description), 'dtstart' or 'description'."""
    from_ics = to_local(comp.decoded("DTSTART"), tz)
    from_desc = parse_description(str(comp.get("DESCRIPTION", "")), tz)
    if source == "dtstart":
        return from_ics
    if source == "description":
        return from_desc
    return from_ics or from_desc


def extract_duties(cal: Calendar, profiles: list[Profile], tz: ZoneInfo,
                   start: datetime, end: datetime, source: str = "auto",
                   ignore: list[re.Pattern] | None = None):
    """Returns (duties, unmatched), both sorted by time."""
    duties, unmatched = [], []
    for comp in cal.walk("VEVENT"):
        title = str(comp.get("SUMMARY", "")).strip()
        report = event_start(comp, tz, source)
        if report is None or not (start <= report <= end):
            continue
        for prof in profiles:                 # first matching profile wins
            m = prof.match.search(title)
            if m:
                ref = m.groupdict().get("ref") or title
                duties.append(Duty(prof, title, ref, report))
                break
        else:
            if not any(rx.search(title) for rx in (ignore or [])):
                unmatched.append(Unmatched(title, report))
    return (sorted(duties, key=lambda d: d.report),
            sorted(unmatched, key=lambda u: u.start))


# --------------------------------------------------------------------------- #
# Traffic providers: duration(origin, destination, depart_at) -> timedelta
# --------------------------------------------------------------------------- #
class MockProvider:
    """Offline fake: 85 min base, +25 in weekday rush hours. For testing only."""
    def duration(self, origin: str, dest: str, depart: datetime) -> timedelta:
        base = 85
        if depart.weekday() < 5 and (6 <= depart.hour < 9 or 16 <= depart.hour < 19):
            base += 25
        return timedelta(minutes=base)


class GoogleRoutesProvider:
    """Google Routes API (computeRoutes) with live/predicted traffic."""
    URL = "https://routes.googleapis.com/directions/v2:computeRoutes"

    def __init__(self, api_key: str):
        self.key = api_key

    def duration(self, origin: str, dest: str, depart: datetime) -> timedelta:
        now = datetime.now(timezone.utc)
        depart_utc = max(depart.astimezone(timezone.utc), now + timedelta(seconds=30))
        body = {
            "origin": {"address": origin},
            "destination": {"address": dest},
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_AWARE_OPTIMAL",
            "departureTime": depart_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        req = urllib.request.Request(
            self.URL, data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json",
                     "X-Goog-Api-Key": self.key,
                     "X-Goog-FieldMask": "routes.duration"})
        with urllib.request.urlopen(req, timeout=30) as r:
            secs = int(json.load(r)["routes"][0]["duration"].rstrip("s"))
        return timedelta(seconds=secs)


def make_provider(cfg: dict):
    kind = cfg.get("provider", "mock")
    if kind == "mock":
        return MockProvider()
    if kind == "google":
        key = os.environ.get(cfg.get("api_key_env", "GOOGLE_MAPS_API_KEY"))
        if not key:
            raise SystemExit("Set the Google API key in the env var named in [routing].api_key_env")
        return GoogleRoutesProvider(key)
    raise SystemExit(f"Unknown routing provider: {kind}")


# --------------------------------------------------------------------------- #
# Core calculation
# --------------------------------------------------------------------------- #
def solve_departure(provider, origin: str, dest: str, arrive_by: datetime):
    """
    Most traffic APIs predict from a DEPARTURE time, not an arrival time.
    So iterate: guess a duration, depart at (arrive_by - duration), ask what the
    drive would really take at that moment, repeat until it settles (usually 2-3 calls).
    """
    dur = provider.duration(origin, dest, arrive_by - timedelta(minutes=90))
    for _ in range(5):
        new = provider.duration(origin, dest, arrive_by - dur)
        converged = abs(new - dur) <= timedelta(minutes=1)
        dur = new
        if converged:
            break
    return arrive_by - dur, dur


def fmt_duration(minutes: int) -> str:
    """85 -> '1 h 25 min', 120 -> '2 h', 45 -> '45 min'."""
    h, m = divmod(int(minutes), 60)
    if h == 0:
        return f"{m} min"
    return f"{h} h" if m == 0 else f"{h} h {m} min"


def plan_duty(duty: Duty, home: str, provider, round_min: int = 1) -> Plan:
    """round_min: round the leave time DOWN to this many minutes (1 = exact minute)."""
    p = duty.profile
    arrive_by = duty.report - timedelta(minutes=p.buffer_min + p.safety_min)
    leave, dur = solve_departure(provider, p.origin or home, p.destination, arrive_by)
    leave = leave.replace(second=0, microsecond=0)
    if round_min > 1:
        leave -= timedelta(minutes=(leave.hour * 60 + leave.minute) % round_min)
    return Plan(duty, leave, round(dur.total_seconds() / 60))


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def print_plans(plans: list[Plan]):
    print(f"{'Leave home':<17} {'Report':<7} {'Drive':<10} {'Type':<7} Duty")
    print("-" * 72)
    for pl in plans:
        d = pl.duty
        print(f"{pl.leave:%a %d %b %H:%M}   {d.report:%H:%M}   {fmt_duration(pl.drive_min):<10} "
              f"{d.profile.name:<7} {d.title}")


def build_ics(plans: list[Plan], alarm_lead_min: int = 0, refresh_min: int = 30) -> bytes:
    cal = Calendar()
    cal.add("PRODID", "-//leavetime//EN")
    cal.add("VERSION", "2.0")
    cal.add("X-WR-CALNAME", "Leave home")
    # Hints for calendar apps on how often to re-fetch (iOS may still decide for itself)
    cal.add("REFRESH-INTERVAL", timedelta(minutes=refresh_min), parameters={"VALUE": "DURATION"})
    cal.add("X-PUBLISHED-TTL", f"PT{refresh_min}M")
    for pl in plans:
        d = pl.duty
        ev = Event()
        # Stable UID so calendar apps update the event instead of duplicating it
        ev.add("UID", hashlib.sha1(f"{d.profile.name}{d.report.isoformat()}".encode()).hexdigest() + "@leavetime")
        ev.add("SUMMARY", f"Leave home ({d.profile.name}: {d.ref})")
        ev.add("DTSTART", pl.leave)
        ev.add("DTEND", pl.leave + timedelta(minutes=15))
        ev.add("DTSTAMP", datetime.now(timezone.utc))
        ev.add("DESCRIPTION",
               f"Report {d.report:%H:%M} - {d.title}\nDrive estimate: {fmt_duration(pl.drive_min)}")
        alarm = Alarm()
        alarm.add("ACTION", "DISPLAY")
        alarm.add("DESCRIPTION", "Leave home")
        alarm.add("TRIGGER", timedelta(minutes=-alarm_lead_min))
        ev.add_component(alarm)
        cal.add_component(ev)
    return cal.to_ical()


def write_ics(plans: list[Plan], path: str, alarm_lead_min: int):
    with open(path, "wb") as f:
        f.write(build_ics(plans, alarm_lead_min))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def load_profiles(cfg: dict) -> list[Profile]:
    g = cfg.get("defaults", {})

    def num(p: dict, key: str, default: int) -> int:
        v = p.get(key)
        return default if v in (None, "") else int(v)

    out = []
    for name, p in cfg["profiles"].items():          # dicts keep insertion order
        out.append(Profile(
            name=name,
            match=re.compile(p["match"]),
            destination=p["destination"],
            origin=p.get("origin") or None,
            buffer_min=num(p, "buffer_min", g.get("buffer_min", 30)),
            safety_min=num(p, "safety_min", g.get("safety_min", 10)),
        ))
    return out


SETTINGS_FILE = "settings.json"


def settings_path(config_path: str) -> str:
    """Settings saved from the web UI live next to config.toml and override it."""
    return os.path.join(os.path.dirname(os.path.abspath(config_path)), SETTINGS_FILE)


def load_config(path: str, apply_env: bool = True) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    sp = settings_path(path)
    if os.path.exists(sp):
        with open(sp, encoding="utf-8") as f:
            over = json.load(f)
        for section in ("general", "home", "routing", "roster", "defaults"):
            if section in over:
                cfg.setdefault(section, {}).update(over[section])
        if "profiles" in over:          # ordered list from the UI replaces the whole table
            cfg["profiles"] = {p["name"]: {k: v for k, v in p.items() if k != "name"}
                               for p in over["profiles"]}
    for section in ("general", "home", "roster", "defaults"):
        cfg.setdefault(section, {})
    if apply_env:                       # secrets / deployment settings from the environment win
        if os.environ.get("ROSTER_URL"):
            cfg["roster"]["url"] = os.environ["ROSTER_URL"]
        if os.environ.get("ROSTER_FILE"):
            cfg["roster"]["file"] = os.environ["ROSTER_FILE"]
    return cfg


def compile_ignore(cfg: dict) -> list[re.Pattern]:
    return [re.compile(p) for p in cfg["general"].get("ignore", [])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--file", help="local .ics file instead of the URL in the config")
    ap.add_argument("--ics", help="write a 'leave home' ICS feed to this path")
    ap.add_argument("--now", help="override 'now' (ISO), handy for testing")
    args = ap.parse_args()

    cfg = load_config(args.config)
    g = cfg["general"]
    tz = ZoneInfo(g.get("timezone", "Europe/Amsterdam"))
    now = datetime.fromisoformat(args.now).replace(tzinfo=tz) if args.now else datetime.now(tz)
    end = now + timedelta(days=g.get("lookahead_days", 14))

    cal = load_roster(cfg["roster"].get("url"), args.file or cfg["roster"].get("file"))
    duties, unmatched = extract_duties(cal, load_profiles(cfg), tz, now, end,
                                       g.get("time_source", "auto"), compile_ignore(cfg))
    provider = make_provider(cfg.get("routing", {}))

    plans = [plan_duty(d, cfg["home"]["address"], provider, int(g.get("round_minutes", 5)))
             for d in duties]
    if plans:
        print_plans(plans)
    else:
        print(f"No matching duties found in the next {g.get('lookahead_days', 14)} days.")
    if unmatched:
        print("\nTimed events that matched no profile (add a keyword if one is a duty):")
        for u in unmatched:
            print(f"  {u.start:%a %d %b %H:%M}  {u.title}")
    if args.ics:
        write_ics(plans, args.ics, g.get("alarm_lead_min", 0))
        print(f"\nWrote {args.ics}")


if __name__ == "__main__":
    main()