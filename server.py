"""
leavetime web service.

  /<token>/            status page (phone friendly)
  /<token>/leave.ics   calendar feed to subscribe to on your iPhone
  /<token>/plans.json  same data as JSON
  /healthz             liveness check

The token is a secret in the URL: anyone with the link can see your roster times.
It comes from the LEAVETIME_TOKEN env var, or is generated once and stored in /data/token.
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import re
import secrets
import shutil
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

import leavetime as lt

CONFIG_PATH = os.environ.get("LEAVETIME_CONFIG", "/config/config.toml")
DATA_DIR = os.environ.get("LEAVETIME_DATA", "/data")


# --------------------------------------------------------------------------- #
# State + refresh logic
# --------------------------------------------------------------------------- #
class State:
    def __init__(self):
        self.plans: list[lt.Plan] = []
        self.unmatched: list[lt.Unmatched] = []
        self.updated: datetime | None = None
        self.error: str | None = None
        self.tz = ZoneInfo("Europe/Amsterdam")
        self.alarm_lead = 0
        self.refresh_min = 15
        self.mock = False
        self.cache: dict = {}          # key -> (computed_at, Plan)
        self.lock = threading.Lock()


state = State()
TOKEN = ""


def recompute_after(report: datetime, now: datetime) -> timedelta:
    """Traffic forecasts get better closer to the time, so re-ask more often then."""
    until = report - now
    if until > timedelta(hours=48):
        return timedelta(hours=6)
    if until > timedelta(hours=6):
        return timedelta(minutes=60)
    return timedelta(minutes=15)


def refresh() -> None:
    """Fetch roster, recompute plans (re-using fresh-enough cached ones). Never raises."""
    with state.lock:
        try:
            cfg = lt.load_config(CONFIG_PATH)
            g = cfg["general"]
            tz = ZoneInfo(g.get("timezone", "Europe/Amsterdam"))
            now = datetime.now(tz)
            state.tz = tz
            state.alarm_lead = g.get("alarm_lead_min", 0)
            state.refresh_min = g.get("refresh_minutes", 15)
            round_min = int(g.get("round_minutes", 5))

            roster = cfg.get("roster", {})
            cal = lt.load_roster(roster.get("url"), roster.get("file"))
            duties, unmatched = lt.extract_duties(
                cal, lt.load_profiles(cfg), tz, now,
                now + timedelta(days=g.get("lookahead_days", 14)),
                g.get("time_source", "auto"), lt.compile_ignore(cfg))
            provider = lt.make_provider(cfg.get("routing", {}))
            state.mock = cfg.get("routing", {}).get("provider", "mock") == "mock"
            home = cfg["home"]["address"]
        except Exception as e:                       # roster/config problem: keep old data
            state.error = f"Could not read roster: {e}"
            print(state.error, flush=True)
            return

        plans, new_cache, problems = [], {}, []
        for d in duties:
            key = (d.profile.name, d.profile.destination, home, round_min, d.report.isoformat())
            hit = state.cache.get(key)
            if hit and now - hit[0] < recompute_after(d.report, now):
                computed_at, plan = hit
            else:
                try:
                    plan, computed_at = lt.plan_duty(d, home, provider, round_min), now
                except Exception as e:               # routing problem: fall back to last result
                    problems.append(f"{d.title}: {e}")
                    if not hit:
                        continue
                    computed_at, plan = hit
            new_cache[key] = (computed_at, plan)
            plans.append(plan)

        state.cache = new_cache
        state.plans, state.unmatched = plans, unmatched
        state.updated = now
        state.error = ("Traffic lookup failed, showing older estimates. " + problems[0]) if problems else None
        if state.error:
            print(state.error, flush=True)


async def refresh_loop():
    while True:
        await asyncio.to_thread(refresh)
        await asyncio.sleep(max(1, state.refresh_min) * 60)


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
def load_token() -> str:
    if os.environ.get("LEAVETIME_TOKEN"):
        return os.environ["LEAVETIME_TOKEN"]
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, "token")
    if os.path.exists(path):
        return open(path).read().strip()
    token = secrets.token_urlsafe(24)
    with open(path, "w") as f:
        f.write(token)
    return token


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global TOKEN
    if not os.path.exists(CONFIG_PATH):
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        shutil.copy(os.path.join(os.path.dirname(__file__), "config.example.toml"), CONFIG_PATH)
        print(f"Created {CONFIG_PATH} from the example. Edit it, then restart.", flush=True)
    TOKEN = load_token()
    print(f"leavetime is running. Your private page: /{TOKEN}/", flush=True)
    task = asyncio.create_task(refresh_loop())
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def check(token: str):
    if not TOKEN or not secrets.compare_digest(token, TOKEN):
        raise HTTPException(404)


def base_url(request: Request) -> str:
    return os.environ.get("PUBLIC_URL", "").rstrip("/") or f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}"


@app.get("/healthz")
def healthz():
    return {"ok": True, "last_update": state.updated.isoformat() if state.updated else None}


@app.get("/{token}/leave.ics")
def feed(token: str):
    check(token)
    ics = lt.build_ics(state.plans, state.alarm_lead, state.refresh_min)
    return Response(ics, media_type="text/calendar; charset=utf-8",
                    headers={"Cache-Control": "no-cache"})


@app.get("/{token}/plans.json")
def plans_json(token: str):
    check(token)
    return JSONResponse({
        "updated": state.updated.isoformat() if state.updated else None,
        "error": state.error,
        "plans": [{"type": p.duty.profile.name, "title": p.duty.title, "ref": p.duty.ref,
                   "report": p.duty.report.isoformat(), "leave": p.leave.isoformat(),
                   "drive_min": p.drive_min, "drive": lt.fmt_duration(p.drive_min)}
                  for p in state.plans],
        "unmatched": [{"title": u.title, "start": u.start.isoformat()} for u in state.unmatched],
    })


@app.post("/{token}/refresh")
async def refresh_now(token: str):
    check(token)
    await asyncio.to_thread(refresh)
    return RedirectResponse(f"/{token}/", status_code=303)


@app.get("/{token}", response_class=HTMLResponse)
@app.get("/{token}/", response_class=HTMLResponse)
def page(token: str, request: Request):
    check(token)
    return HTMLResponse(render_page(request), headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
CSS = """
:root{--bg:#eef3f7;--ink:#16222e;--mute:#5d6e7e;--line:#d3dde6;--card:#fff;--accent:#0079b8;--warn:#a4570a;--warnbg:#fff1dc}
@media (prefers-color-scheme:dark){:root{--bg:#0d1824;--ink:#e6eef5;--mute:#8da0b2;--line:#233446;--card:#13222f;--accent:#62c3f0;--warn:#f3c47b;--warnbg:#3a2a12}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Avenir Next","Segoe UI",system-ui,sans-serif;
 padding:max(20px,env(safe-area-inset-top)) 20px max(32px,env(safe-area-inset-bottom))}
main{max-width:560px;margin:0 auto}
h1{font-size:1rem;font-weight:600;color:var(--mute);margin:0 0 20px}
h2{font-size:1.05rem;margin:36px 0 8px}
.hero{padding:8px 0 28px;border-bottom:1px solid var(--line)}
.hero .when{color:var(--mute);margin:0}
.hero .time{font-size:clamp(4.5rem,26vw,7.5rem);font-weight:700;letter-spacing:-.03em;line-height:1;color:var(--accent);
 font-variant-numeric:tabular-nums;margin:4px 0 10px}
.hero .what{margin:0;font-size:1.1rem}
.hero .sub{margin:2px 0 0;color:var(--mute)}
ul.list{list-style:none;margin:0;padding:0}
ul.list li{display:grid;grid-template-columns:5.2rem 1fr;gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}
.list .t{font-weight:700;font-size:1.25rem;font-variant-numeric:tabular-nums}
.list .d{color:var(--mute);font-size:.85rem}
.list .m{color:var(--mute);font-size:.9rem}
.note{background:var(--warnbg);color:var(--warn);padding:10px 14px;border-radius:8px;margin:0 0 20px}
.box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.box p{margin:0 0 10px}
input.url{width:100%;font:inherit;font-size:.85rem;padding:9px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
a.btn,button{display:inline-block;font:inherit;font-weight:600;color:#fff;background:var(--accent);border:0;border-radius:6px;padding:9px 14px;text-decoration:none;cursor:pointer}
@media (prefers-color-scheme:dark){a.btn,button{color:#06131d}}
button.quiet{background:none;color:var(--accent);padding:6px 0}
a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
details{margin-top:28px;color:var(--mute)}
details li{margin:4px 0}
footer{margin-top:36px;color:var(--mute);font-size:.85rem}
footer a{color:var(--accent)}
.note a{color:inherit;font-weight:600}
.f{display:block;margin:0 0 14px}
.f>span{display:block;font-weight:600;margin-bottom:4px}
.f input,.f select,.f textarea{width:100%;font:inherit;font-size:1rem;padding:10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink)}
.f small{display:block;color:var(--mute);font-size:.85rem;margin-top:4px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
fieldset.pcard{border:1px solid var(--line);border-radius:8px;padding:14px 16px 4px;margin:0 0 16px;background:var(--card)}
.pcard legend{font-weight:700;padding:0 6px}
button.mini{background:none;color:var(--accent);border:1px solid var(--line);padding:5px 10px;font-weight:500;font-size:.85rem;margin:0 8px 14px 0}
.top{display:flex;justify-content:space-between;align-items:baseline}
.top a{color:var(--accent)}
.savebar{margin-top:28px;display:flex;gap:16px;align-items:center}
.errs{margin:6px 0 0;padding-left:20px}
"""


def esc(x) -> str:
    return html.escape(str(x))


def fmt_in(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    if mins < 48 * 60:
        return lt.fmt_duration(mins)
    return f"{mins // 1440} days"


def render_page(request: Request) -> str:
    st = state
    now = datetime.now(st.tz)
    base = base_url(request)
    feed_url = f"{base}/{TOKEN}/leave.ics"
    webcal = "webcal://" + feed_url.split("://", 1)[1]

    upcoming = [p for p in st.plans if p.duty.report > now]
    notes = ""
    if st.error:
        notes += f'<p class="note">{esc(st.error)} <a href="/{esc(TOKEN)}/settings">Open settings</a></p>'
    if st.mock:
        notes += (f'<p class="note">Traffic is simulated (test mode). '
                  f'<a href="/{esc(TOKEN)}/settings">Choose Google in settings</a> for real traffic.</p>')
    if st.updated is None and not st.error:
        notes += '<p class="note">Loading your roster. Reload in a moment.</p>'

    if upcoming:
        nxt = upcoming[0]
        d = nxt.duty
        if nxt.leave > now:
            sub = f"in {fmt_in(nxt.leave - now)}"
        else:
            sub = "Leave time has passed"
        hero = f"""<section class="hero">
<p class="when">{nxt.leave:%A %d %B}</p>
<p class="time">{nxt.leave:%H:%M}</p>
<p class="what">Leave home &middot; {sub}</p>
<p class="sub">Report {d.report:%H:%M} &middot; {esc(d.ref if d.profile.name == 'flight' else d.title)}
&middot; {lt.fmt_duration(nxt.drive_min)} drive</p></section>"""
        rows = ""
        for p in upcoming[1:]:
            dd = p.duty
            label = f"Flight {esc(dd.ref)}" if dd.profile.name == "flight" else esc(dd.title)
            rows += (f'<li><div><div class="t">{p.leave:%H:%M}</div><div class="d">{p.leave:%a %d %b}</div></div>'
                     f'<div>{label}<div class="m">Report {dd.report:%H:%M} &middot; {lt.fmt_duration(p.drive_min)} drive</div></div></li>')
        later = f'<h2>Later</h2><ul class="list">{rows}</ul>' if rows else ""
    else:
        hero = '<section class="hero"><p class="what">No duties found in the coming days.</p></section>'
        later = ""

    unmatched = ""
    if st.unmatched:
        items = "".join(f"<li>{u.start:%a %d %b %H:%M} &middot; {esc(u.title)}</li>" for u in st.unmatched)
        unmatched = (f"<details><summary>{len(st.unmatched)} calendar event(s) not recognised as duties</summary>"
                     f"<ul>{items}</ul><p>If one needs a leave time, add a keyword for it in config.toml.</p></details>")

    updated = f"Updated {st.updated:%a %d %b %H:%M}" if st.updated else "Not updated yet"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta http-equiv="refresh" content="300">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Leave">
<meta name="theme-color" content="#0d1824">
<title>Leave home</title><style>{CSS}</style></head><body><main>
<h1>Leave for work</h1>{notes}{hero}{later}
<h2>Add to your iPhone calendar</h2>
<div class="box"><p>Subscribe once and your leave times stay up to date, each with an alert.</p>
<p><a class="btn" href="{esc(webcal)}">Subscribe in Calendar</a></p>
<p style="margin:0 0 6px;color:var(--mute);font-size:.85rem">Or copy the link into Settings, Calendar, Accounts, Add Account, Other, Add Subscribed Calendar:</p>
<input class="url" readonly value="{esc(feed_url)}" onclick="this.select()"></div>
{unmatched}
<footer>{updated}. Traffic estimates are rechecked more often as the day gets closer.
<form method="post" action="/{esc(TOKEN)}/refresh"><button class="quiet">Refresh now</button></form>
<a href="/{esc(TOKEN)}/settings">Settings</a></footer>
</main></body></html>"""


# --------------------------------------------------------------------------- #
# Settings page
# --------------------------------------------------------------------------- #
TIME_SOURCES = [("auto", "Calendar start time, otherwise the event text"),
                ("dtstart", "Calendar start time only"),
                ("description", "Event text only (Date: and Time: lines)")]
ROUND_OPTIONS = [(1, "Don't round (exact minute)"), (5, "5 minutes"), (10, "10 minutes"), (15, "15 minutes")]
PROVIDERS = [("mock", "Test mode (simulated traffic)"), ("google", "Google Maps (real traffic)")]


def settings_from_cfg(cfg: dict) -> dict:
    g, d = cfg.get("general", {}), cfg.get("defaults", {})
    return {
        "general": {"timezone": g.get("timezone", "Europe/Amsterdam"),
                    "lookahead_days": g.get("lookahead_days", 14),
                    "refresh_minutes": g.get("refresh_minutes", 15),
                    "alarm_lead_min": g.get("alarm_lead_min", 0),
                    "round_minutes": g.get("round_minutes", 5),
                    "time_source": g.get("time_source", "auto"),
                    "ignore": list(g.get("ignore", []))},
        "home": {"address": cfg.get("home", {}).get("address", "")},
        "routing": {"provider": cfg.get("routing", {}).get("provider", "mock")},
        "defaults": {"buffer_min": d.get("buffer_min", 30), "safety_min": d.get("safety_min", 10)},
        "profiles": [{"name": n, "match": p.get("match", ""), "destination": p.get("destination", ""),
                      "origin": p.get("origin") or "", "buffer_min": p.get("buffer_min", ""),
                      "safety_min": p.get("safety_min", "")} for n, p in cfg.get("profiles", {}).items()],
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

    ignore = [ln.strip() for ln in (f.get("ignore") or [""])[0].splitlines() if ln.strip()]
    for rx in ignore:
        try:
            re.compile(rx)
        except re.error as e:
            errors.append(f"Ignore pattern “{rx}” is not a valid regular expression ({e}).")

    url = one("roster_url")
    if url and not url.lower().startswith(("http://", "https://", "webcal://")):
        errors.append("Roster link must start with https:// or webcal://.")

    profiles, seen = [], set()
    for i in range(len(f.get("p_name", []))):
        def get(k: str) -> str:
            vals = f.get(k, [])
            return vals[i].strip() if i < len(vals) else ""
        name, match, dest = get("p_name"), get("p_match"), get("p_dest")
        if get("p_action") == "delete" or not (name or match or dest):
            continue
        label = name or f"Profile {i + 1}"
        if not name:
            errors.append(f"{label}: give it a name.")
        elif name in seen:
            errors.append(f"Two profiles are called “{name}”. Names must be different.")
        seen.add(name)
        if not match:
            errors.append(f"{label}: add the text to recognise.")
        else:
            try:
                re.compile(match)
            except re.error as e:
                errors.append(f"{label}: the recognise pattern is not valid ({e}).")
        if not dest:
            errors.append(f"{label}: add a destination address.")
        profiles.append({"name": name, "match": match, "destination": dest, "origin": get("p_origin"),
                         "buffer_min": num(f"{label}: buffer", get("p_buffer"), 0, 600, True),
                         "safety_min": num(f"{label}: safety margin", get("p_safety"), 0, 600, True)})
    if not profiles:
        errors.append("Keep at least one profile.")

    settings = {
        "general": {"timezone": tzname,
                    "lookahead_days": num("Days to look ahead", one("lookahead_days"), 1, 90),
                    "refresh_minutes": num("Roster check interval", one("refresh_minutes"), 1, 1440),
                    "alarm_lead_min": num("Alert lead time", one("alarm_lead_min"), 0, 600),
                    "round_minutes": rnd,
                    "time_source": time_source, "ignore": ignore},
        "home": {"address": home},
        "routing": {"provider": provider},
        "defaults": {"buffer_min": num("Default buffer", one("buffer_min"), 0, 600),
                     "safety_min": num("Default safety margin", one("safety_min"), 0, 600)},
        "profiles": profiles,
    }
    if url or keep_url:
        settings["roster"] = {"url": url or keep_url}
    return settings, errors


def write_settings(settings: dict) -> None:
    clean = dict(settings)
    clean["profiles"] = [{k: v for k, v in p.items() if v not in ("", None)} for p in settings["profiles"]]
    path = lt.settings_path(CONFIG_PATH)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(clean, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def render_settings(s: dict, errors: list[str] | None = None) -> str:
    g, d = s["general"], s["defaults"]

    def field(label, name, value, help="", extra=""):
        h = f"<small>{help}</small>" if help else ""
        return f'<label class="f"><span>{label}</span><input name="{name}" value="{esc(value)}" {extra}>{h}</label>'

    def select(label, name, options, current, help=""):
        opts = "".join(f'<option value="{k}"{" selected" if str(k) == str(current) else ""}>{esc(v)}</option>' for k, v in options)
        h = f"<small>{help}</small>" if help else ""
        return f'<label class="f"><span>{label}</span><select name="{name}">{opts}</select>{h}</label>'

    num = 'inputmode="numeric" pattern="[0-9]*"'

    def card(p):
        title = esc(p["name"]) if p["name"] else "New profile"
        return f"""<fieldset class="pcard"><legend>{title}</legend>
<button type="button" class="mini" data-move="up">Move up</button><button type="button" class="mini" data-move="down">Move down</button>
{field("Name", "p_name", p["name"], "Shown in the calendar event, for example flight or sim", 'autocapitalize="none"')}
{field("Destination address", "p_dest", p["destination"])}
{field("Starting address", "p_origin", p["origin"], "Leave empty to start from home")}
{field("Recognise events whose title matches", "p_match", p["match"],
       "A regular expression. Separate words with |, for example LOE|LPC|OPC. Add (?P&lt;ref&gt;...) to show a part of the title as the label.",
       'autocapitalize="none" autocorrect="off" spellcheck="false"')}
<div class="pair">{field("Buffer after driving (min)", "p_buffer", p["buffer_min"], "Parking, bus, walking", num + f' placeholder="{esc(d["buffer_min"])}"')}
{field("Safety margin (min)", "p_safety", p["safety_min"], "For traffic surprises", num + f' placeholder="{esc(d["safety_min"])}"')}</div>
<label class="f"><span>If you want to remove this profile</span><select name="p_action"><option value="keep">Keep it</option><option value="delete">Delete it</option></select></label>
</fieldset>"""

    blank = {"name": "", "match": "", "destination": "", "origin": "", "buffer_min": "", "safety_min": ""}
    cards = "".join(card(p) for p in s["profiles"]) + card(blank)

    cfg_now = lt.load_config(CONFIG_PATH)
    env_url = bool(os.environ.get("ROSTER_URL"))
    has_url = bool(cfg_now.get("roster", {}).get("url"))
    if env_url:
        url_field = '<p class="f"><span>Roster link</span><small>Set through the ROSTER_URL variable on the container. Change it there.</small></p>'
    else:
        ph = "A link is saved. Leave empty to keep it." if has_url else "https://… or webcal://…"
        url_field = field("Roster link", "roster_url", "", "Your roster calendar link. It stays on this server.",
                          f'type="password" placeholder="{ph}" autocomplete="off"')

    key_env = cfg_now.get("routing", {}).get("api_key_env", "GOOGLE_MAPS_API_KEY")
    key_note = ("A Google Maps key is set on the container." if os.environ.get(key_env)
                else f"No Google Maps key found. Add it as the {esc(key_env)} variable on the container.")

    err = ""
    if errors:
        err = '<div class="note"><b>Not saved.</b><ul class="errs">' + "".join(f"<li>{esc(e)}</li>" for e in errors) + "</ul></div>"

    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0d1824"><title>Settings</title><style>{CSS}</style></head><body><main>
<div class="top"><h1>Settings</h1><a href="/{esc(TOKEN)}/">Back to leave times</a></div>{err}
<form method="post" action="/{esc(TOKEN)}/settings">
<h2>You</h2>
{field("Home address", "home", s["home"]["address"], "Where you start driving from", 'autocomplete="off"')}
{url_field}
<h2>Traffic</h2>
{select("Traffic source", "provider", PROVIDERS, s["routing"]["provider"], key_note)}
<h2>Timing</h2>
<div class="pair">{field("Default buffer after driving (min)", "buffer_min", d["buffer_min"], "Parking, bus, walking to the report desk", num)}
{field("Default safety margin (min)", "safety_min", d["safety_min"], "Extra time for traffic surprises", num)}</div>
{field("Alert lead time (min)", "alarm_lead_min", g["alarm_lead_min"], "Minutes before the leave time that the calendar alert goes off. 0 alerts at the leave time.", num)}
{select("Round the leave time down to", "round_minutes", ROUND_OPTIONS, g["round_minutes"],
        "Rounds down, so you never leave later than calculated. Drive times stay exact.")}
<h2>Duty types</h2>
<p style="color:var(--mute);margin:0 0 14px">Events are checked from top to bottom and the first match wins, so keep specific types such as the simulator above general ones. Empty buffer fields use the defaults above.</p>
{cards}
<h2>Advanced</h2>
{field("Timezone", "timezone", g["timezone"], "", 'autocapitalize="none"')}
<div class="pair">{field("Days to look ahead", "lookahead_days", g["lookahead_days"], "", num)}
{field("Roster check interval (min)", "refresh_minutes", g["refresh_minutes"], "", num)}</div>
{select("Where the report time comes from", "time_source", TIME_SOURCES, g["time_source"])}
<label class="f"><span>Events to leave out of the “not recognised” list</span><textarea name="ignore" rows="3" autocapitalize="none" spellcheck="false">{esc(chr(10).join(g["ignore"]))}</textarea><small>One regular expression per line.</small></label>
<div class="savebar"><button type="submit">Save settings</button><a href="/{esc(TOKEN)}/" style="color:var(--accent)">Cancel</a></div>
</form>
<script>
document.addEventListener('click',function(e){{var b=e.target.closest('[data-move]');if(!b)return;
var c=b.closest('.pcard'),p=c.previousElementSibling,n=c.nextElementSibling;
if(b.dataset.move==='up'&&p&&p.classList.contains('pcard'))c.parentNode.insertBefore(c,p);
if(b.dataset.move==='down'&&n&&n.classList.contains('pcard'))c.parentNode.insertBefore(n,c);}});
</script>
</main></body></html>"""


@app.get("/{token}/settings", response_class=HTMLResponse)
def settings_page(token: str):
    check(token)
    try:
        s = settings_from_cfg(lt.load_config(CONFIG_PATH))
    except Exception as e:
        return HTMLResponse(f"<p>Could not read the config file: {esc(e)}</p>", status_code=500)
    return HTMLResponse(render_settings(s), headers={"Cache-Control": "no-cache"})


@app.post("/{token}/settings")
async def settings_save(token: str, request: Request):
    check(token)
    fields = parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)
    stored = lt.load_config(CONFIG_PATH, apply_env=False).get("roster", {}).get("url")
    settings, errors = parse_form(fields, stored)
    if errors:
        return HTMLResponse(render_settings(settings, errors), status_code=400)
    write_settings(settings)
    with state.lock:
        state.cache = {}                 # settings changed, so recompute every estimate
    await asyncio.to_thread(refresh)
    return RedirectResponse(f"/{token}/", status_code=303)