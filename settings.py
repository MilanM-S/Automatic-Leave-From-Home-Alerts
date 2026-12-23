"""Settings form: turning config into form values, validating submissions, saving."""
from __future__ import annotations

import json
import os
import re
from zoneinfo import ZoneInfo

from zoneinfo import available_timezones

import leavetime as lt

_REGIONS = {"Africa", "America", "Antarctica", "Arctic", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific"}
_tz_cache: list | None = None


def timezone_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """[(region, [(value, label), ...]), ...] for a grouped dropdown, e.g. Europe: Europe/Amsterdam -> Amsterdam."""
    global _tz_cache
    if _tz_cache is None:
        groups: dict[str, list] = {}
        for name in sorted(available_timezones()):
            region, _, rest = name.partition("/")
            if region in _REGIONS and rest:
                groups.setdefault(region, []).append((name, rest.replace("_", " ")))
        _tz_cache = [("UTC", [("UTC", "UTC")])] + sorted(groups.items())
    return _tz_cache

ROUND_OPTIONS = [(1, "Don't round (exact minute)"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes")]
PROVIDERS = [("mock", "Test mode (simulated traffic)"), ("google", "Google Maps (real traffic)")]
TIME_SOURCES = [("auto", "Calendar start time, otherwise the event text"),
                ("dtstart", "Calendar start time only"),
                ("description", "Event text only (Date: and Time: lines)")]
MODES = [("contains", "Contains any of the keywords"),
         ("starts", "Starts with one of the keywords"),
         ("starts_label", "Starts with a keyword, and the next word is the label")]


def parse_keywords(text: str) -> list[str]:
    """'LOE, LPC\nOPC' -> ['LOE', 'LPC', 'OPC'] (order kept, duplicates dropped)."""
    seen, out = set(), []
    for k in re.split(r"[,\n]", text):
        k = k.strip()
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


def legacy_to_keywords(match: str):
    """Turn the two regex shapes earlier versions generated into keywords, so the UI stays friendly."""
    m = re.fullmatch(r"(?:\(\?i\))?\\b\(([^()\\]+)\)\\b", match)
    if m:
        return [k.strip() for k in m[1].split("|") if k.strip()], "contains"
    m = re.fullmatch(r"(?:\(\?i\))?\^([^\\()|]+?)\\s\+\(\?P<ref>\\S\+\)", match)
    if m:
        return [m[1].strip()], "starts_label"
    return None


def settings_from_cfg(cfg: dict) -> dict:
    g, d = cfg.get("general", {}), cfg.get("defaults", {})
    w = {**lt.WAKE_DEFAULTS, **cfg.get("wake", {})}
    profiles = []
    for name, p in cfg.get("profiles", {}).items():
        kws, match, choice = list(p.get("keywords") or []), p.get("match", ""), "contains"
        if kws:
            choice = "contains" if p.get("mode", "contains") != "starts" else \
                ("starts_label" if p.get("label_after") else "starts")
            match = ""
        elif match:
            conv = legacy_to_keywords(match)
            if conv:
                kws, choice = conv
                match = ""
        profiles.append({"name": name, "keywords": kws, "mode_choice": choice, "match": match,
                         "destination": p.get("destination", ""), "origin": p.get("origin") or "",
                         "buffer_min": p.get("buffer_min", ""), "safety_min": p.get("safety_min", "")})
    return {
        "general": {"timezone": g.get("timezone", "Europe/Amsterdam"),
                    "lookahead_days": g.get("lookahead_days", 14),
                    "refresh_minutes": g.get("refresh_minutes", 15),
                    "alarm_lead_min": g.get("alarm_lead_min", 0),
                    "round_minutes": g.get("round_minutes", 5),
                    "feed_get_ready": g.get("feed_get_ready", True),
                    "time_source": g.get("time_source", "auto"),
                    "ignore": list(g.get("ignore", []))},
        "home": {"address": cfg.get("home", {}).get("address", "")},
        "routing": {"provider": cfg.get("routing", {}).get("provider", "mock")},
        "defaults": {"buffer_min": d.get("buffer_min", 30), "safety_min": d.get("safety_min", 10)},
        "wake": {"time": w["time"], "wake_min": w["wake_min"], "ready_min": w["ready_min"]},
        "notify": {**lt.NOTIFY_DEFAULTS, **cfg.get("notify", {})},
        "profiles": profiles,
    }


def parse_form(f: dict, keep_url: str | None):
    """Turn submitted form fields into a settings dict. Returns (settings, errors)."""
    errors: list[str] = []

    def one(key: str) -> str:
        return (f.get(key) or [""])[0].strip()

    def num(label: str, raw: str, lo: int, hi: int, optional: bool = False):
        if raw == "" and optional:
            return ""
        try:
            v = int(raw)
        except ValueError:
            errors.append(f"{label} must be a whole number.")
            return raw
        if not lo <= v <= hi:
            errors.append(f"{label} must be between {lo} and {hi}.")
        return v

    tzname = one("timezone")
    try:
        ZoneInfo(tzname)
    except Exception:
        errors.append(f"Timezone “{tzname}” is not valid. Use a name like Europe/Amsterdam.")
    time_source = one("time_source")
    if time_source not in dict(TIME_SOURCES):
        errors.append("Choose where the report time comes from.")
    provider = one("provider")
    if provider not in dict(PROVIDERS):
        errors.append("Choose a traffic source.")
    rnd = one("round_minutes")
    if rnd in {str(k) for k, _ in ROUND_OPTIONS}:
        rnd = int(rnd)
    else:
        errors.append("Choose how to round the leave time.")
    home = one("home")
    if not home:
        errors.append("Home address is required.")

    wake_time = one("wake_time")
    if wake_time:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", wake_time)
        if not (m and int(m[1]) < 24 and int(m[2]) < 60):
            errors.append("Usual wake-up time must look like 08:30.")

    nt = one("n_heads_up_time")
    if nt:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", nt)
        if not (m and int(m[1]) < 24 and int(m[2]) < 60):
            errors.append("Evening reminder time must look like 20:00.")
    elif "n_heads_up" in f:
        errors.append("Choose a time for the evening reminder.")

    ignore = [ln.strip() for ln in (f.get("ignore") or [""])[0].splitlines() if ln.strip()]
    for rx in ignore:
        try:
            re.compile(rx)
        except re.error as e:
            errors.append(f"Ignore pattern “{rx}” is not valid ({e}).")

    url = one("roster_url")
    if url and not url.lower().startswith(("http://", "https://", "webcal://")):
        errors.append("Roster link must start with https:// or webcal://.")

    profiles, seen = [], set()
    for i in range(len(f.get("p_name", []))):
        def get(k: str) -> str:
            vals = f.get(k, [])
            return vals[i].strip() if i < len(vals) else ""
        name, dest, match = get("p_name"), get("p_dest"), get("p_match")
        kws = parse_keywords((f.get("p_keywords") or [])[i] if i < len(f.get("p_keywords", [])) else "")
        if get("p_action") == "delete" or not (name or kws or dest or match):
            continue
        label = name or f"Profile {i + 1}"
        choice = get("p_mode") if get("p_mode") in dict(MODES) else "contains"
        if not name:
            errors.append(f"{label}: give it a name.")
        elif name in seen:
            errors.append(f"Two duty types are called “{name}”. Names must be different.")
        seen.add(name)
        if not kws and not match:
            errors.append(f"{label}: add at least one keyword.")
        elif not kws:
            try:
                re.compile(match)
            except re.error as e:
                errors.append(f"{label}: the custom pattern is not valid ({e}).")
        if not dest:
            errors.append(f"{label}: add a destination address.")
        profiles.append({"name": name, "keywords": kws, "mode_choice": choice, "match": match,
                         "destination": dest, "origin": get("p_origin"),
                         "buffer_min": num(f"{label}: buffer", get("p_buffer"), 0, 600, True),
                         "safety_min": num(f"{label}: safety margin", get("p_safety"), 0, 600, True)})
    if not profiles:
        errors.append("Keep at least one duty type.")

    settings = {
        "general": {"timezone": tzname,
                    "lookahead_days": num("Days to look ahead", one("lookahead_days"), 1, 90),
                    "refresh_minutes": num("Roster check interval", one("refresh_minutes"), 1, 1440),
                    "alarm_lead_min": num("Alert lead time", one("alarm_lead_min"), 0, 600),
                    "round_minutes": rnd, "feed_get_ready": "feed_get_ready" in f,
                    "time_source": time_source, "ignore": ignore},
        "home": {"address": home},
        "routing": {"provider": provider},
        "defaults": {"buffer_min": num("Default buffer", one("buffer_min"), 0, 600),
                     "safety_min": num("Default safety margin", one("safety_min"), 0, 600)},
        "wake": {"time": wake_time,
                 "wake_min": num("Time to wake up", one("wake_min"), 0, 600),
                 "ready_min": num("Time to get ready", one("ready_min"), 0, 600)},
        "notify": {"enabled": "n_enabled" in f, "heads_up": "n_heads_up" in f,
                   "heads_up_time": nt or lt.NOTIFY_DEFAULTS["heads_up_time"],
                   "ready": "n_ready" in f, "leave": "n_leave" in f,
                   "leave_lead_min": num("Minutes before leaving", one("n_leave_lead"), 0, 120),
                   "changes": "n_changes" in f,
                   "change_min": num("Change that triggers a message", one("n_change_min"), 1, 240)},
        "profiles": profiles,
    }
    if url or keep_url:
        settings["roster"] = {"url": url or keep_url}
    return settings, errors


def to_stored(settings: dict) -> dict:
    out = {k: v for k, v in settings.items() if k != "profiles"}
    profs = []
    for p in settings["profiles"]:
        d = {"name": p["name"], "destination": p["destination"]}
        if p["origin"]:
            d["origin"] = p["origin"]
        if p["keywords"]:
            d["keywords"] = p["keywords"]
            d["mode"] = "contains" if p["mode_choice"] == "contains" else "starts"
            if p["mode_choice"] == "starts_label":
                d["label_after"] = True
        else:
            d["match"] = p["match"]
        for k in ("buffer_min", "safety_min"):
            if p[k] not in ("", None):
                d[k] = p[k]
        profs.append(d)
    out["profiles"] = profs
    return out


def write_settings(config_path: str, settings: dict) -> None:
    path = lt.settings_path(config_path)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(to_stored(settings), fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)