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
import os
import secrets
import shutil
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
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

            roster = cfg.get("roster", {})
            cal = lt.load_roster(roster.get("url"), roster.get("file"))
            duties, unmatched = lt.extract_duties(
                cal, lt.load_profiles(cfg), tz, now,
                now + timedelta(days=g.get("lookahead_days", 14)),
                g.get("time_source", "auto"), lt.compile_ignore(cfg))
            provider = lt.make_provider(cfg.get("routing", {}))
            home = cfg["home"]["address"]
        except Exception as e:                       # roster/config problem: keep old data
            state.error = f"Could not read roster: {e}"
            print(state.error, flush=True)
            return

        plans, new_cache, problems = [], {}, []
        for d in duties:
            key = (d.profile.name, d.profile.destination, home, d.report.isoformat())
            hit = state.cache.get(key)
            if hit and now - hit[0] < recompute_after(d.report, now):
                computed_at, plan = hit
            else:
                try:
                    plan, computed_at = lt.plan_duty(d, home, provider), now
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
                   "drive_min": p.drive_min} for p in state.plans],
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
"""


def esc(x) -> str:
    return html.escape(str(x))


def fmt_in(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    if mins < 60:
        return f"{mins} min"
    if mins < 48 * 60:
        return f"{mins // 60} h {mins % 60:02d} min"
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
        notes += f'<p class="note">{esc(st.error)}</p>'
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
&middot; {nxt.drive_min} min drive</p></section>"""
        rows = ""
        for p in upcoming[1:]:
            dd = p.duty
            label = f"Flight {esc(dd.ref)}" if dd.profile.name == "flight" else esc(dd.title)
            rows += (f'<li><div><div class="t">{p.leave:%H:%M}</div><div class="d">{p.leave:%a %d %b}</div></div>'
                     f'<div>{label}<div class="m">Report {dd.report:%H:%M} &middot; {p.drive_min} min drive</div></div></li>')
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
<form method="post" action="/{esc(TOKEN)}/refresh"><button class="quiet">Refresh now</button></form></footer>
</main></body></html>"""
