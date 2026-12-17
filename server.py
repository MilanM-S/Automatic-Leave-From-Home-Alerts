"""
leavetime web service.

  /                   dashboard (sign in with your password)
  /settings           all settings
  /login, /logout     password login (signed cookie)
  /api/plans.json     data as JSON            (signed in)
  /api/route.json     route + traffic for the map (signed in)
  /api/push/*         device subscriptions and test notification (signed in)
  /<token>/leave.ics  calendar feed for your iPhone (secret link, no login needed)
  /manifest.webmanifest, /sw.js, /static/*   the installable app and its notification handler
  /healthz            liveness check
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

import leavetime as lt
import notify
import pages
import settings as sf
from auth import SESSION_DAYS, Auth
from push import Push, valid_subscription

CONFIG_PATH = os.environ.get("LEAVETIME_CONFIG", "/config/config.toml")
DATA_DIR = os.environ.get("LEAVETIME_DATA", "/data")
COOKIE = "lt_session"

auth: Auth | None = None
push: Push | None = None
FEED_TOKEN = ""
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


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
        self.round_min = 5
        self.feed_get_ready = True
        self.mock = False
        self.wake = dict(lt.WAKE_DEFAULTS)
        self.notify = dict(lt.NOTIFY_DEFAULTS)
        self.sent: dict = {}
        self.provider = None
        self.home = ""
        self.cache: dict = {}          # key -> (computed_at, Plan)
        self.route_cache: dict = {}    # key -> (fetched_at, json)
        self.lock = threading.Lock()


state = State()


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
            state.round_min = round_min
            state.feed_get_ready = bool(g.get("feed_get_ready", True))
            w = {**lt.WAKE_DEFAULTS, **cfg.get("wake", {})}
            state.wake = {"time": w["time"] or "", "wake_min": int(w["wake_min"]), "ready_min": int(w["ready_min"])}

            state.notify = {**lt.NOTIFY_DEFAULTS, **cfg.get("notify", {})}

            roster = cfg.get("roster", {})
            cal = lt.load_roster(roster.get("url"), roster.get("file"))
            duties, unmatched = lt.extract_duties(
                cal, lt.load_profiles(cfg), tz, now,
                now + timedelta(days=g.get("lookahead_days", 14)),
                g.get("time_source", "auto"), lt.compile_ignore(cfg))
            provider = lt.make_provider(cfg.get("routing", {}))
            state.provider = provider
            state.mock = cfg.get("routing", {}).get("provider", "mock") == "mock"
            home = cfg["home"]["address"]
            state.home = home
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


def notify_tick() -> None:
    """Send any notifications that have become due. Runs every 30 seconds."""
    n = state.notify
    if not n.get("enabled") or push is None or not push.subs or not state.plans:
        return
    now = datetime.now(state.tz)
    before = json.dumps(state.sent, sort_keys=True)
    msgs = notify.evaluate(upcoming_items(now), now, n, state.sent)
    if json.dumps(state.sent, sort_keys=True) != before:
        notify.save_state(os.path.join(DATA_DIR, "notify_state.json"), state.sent)
    for m in msgs:
        result = push.send_all({"title": m.title, "body": m.body, "tag": m.tag, "url": m.url}, ttl=m.ttl)
        print(f"Notification “{m.title}”: {result}", flush=True)


async def notify_loop():
    while True:
        await asyncio.sleep(30)
        try:
            await asyncio.to_thread(notify_tick)
        except Exception as e:
            print(f"Notification check failed: {e}", flush=True)


def upcoming_items(now: datetime) -> list[dict]:
    w = state.wake
    return [{"plan": p, "adv": lt.wake_advice(p.leave, w["time"], w["wake_min"], w["ready_min"], state.round_min)}
            for p in state.plans if p.duty.report > now]


def route_for(plan: lt.Plan, mode: str) -> dict:
    """Route + expected traffic for the next duty. Cached, because each call costs a little."""
    now = datetime.now(state.tz)
    at_leave = mode == "leave" and plan.leave > now
    depart = plan.leave if at_leave else now
    p = plan.duty.profile
    origin, dest = p.origin or state.home, p.destination
    key = (mode, origin, dest, depart.strftime("%Y%m%d%H%M") if at_leave else "now")
    ttl = timedelta(minutes=20 if at_leave else 5)
    hit = state.route_cache.get(key)
    if hit and now - hit[0] < ttl:
        return hit[1]
    info = state.provider.route(origin, dest, depart)
    mins = round(info.duration.total_seconds() / 60)
    when = f"Expected at {depart:%H:%M}" if at_leave else "Right now"
    km = f", {round(info.distance_m / 1000)} km" if info.distance_m else ""
    demo = bool(getattr(state.provider, "demo", False))
    data = {"mode": mode, "demo": demo, "duration": lt.fmt_duration(mins),
            "summary": f"{when}: {lt.fmt_duration(mins)}{km}" + (" (demo route in test mode)" if demo else ""),
            "segments": [{"speed": sp, "points": [[round(a, 5), round(b, 5)] for a, b in pts]}
                         for sp, pts in info.segments]}
    state.route_cache = {k: v for k, v in state.route_cache.items() if now - v[0] < timedelta(hours=1)}
    state.route_cache[key] = (now, data)
    return data


# --------------------------------------------------------------------------- #
# App + helpers
# --------------------------------------------------------------------------- #
def load_feed_token() -> str:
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
    global auth, push, FEED_TOKEN
    if not os.path.exists(CONFIG_PATH):
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        shutil.copy(os.path.join(os.path.dirname(__file__), "config.example.toml"), CONFIG_PATH)
        print(f"Created {CONFIG_PATH} from the example.", flush=True)
    auth = Auth(DATA_DIR)
    FEED_TOKEN = load_feed_token()
    print("leavetime is running. Open the address of this container and sign in.", flush=True)
    if auth.generated:
        print("=" * 60, flush=True)
        print(f"  Your password is: {auth.generated}", flush=True)
        print("  (shown once. Change it in Settings after signing in.)", flush=True)
        print("=" * 60, flush=True)
    public = os.environ.get("PUBLIC_URL", "")
    subject = os.environ.get("VAPID_SUBJECT") or (public if public.startswith("https://") else "mailto:admin@example.com")
    push = Push(DATA_DIR, subject)
    state.sent = notify.load_state(os.path.join(DATA_DIR, "notify_state.json"))
    tasks = [asyncio.create_task(refresh_loop()), asyncio.create_task(notify_loop())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def logged_in(request: Request) -> bool:
    return auth is not None and auth.valid_session(request.cookies.get(COOKIE))


def start_session(resp, request: Request):
    resp.set_cookie(COOKIE, auth.make_session(), max_age=SESSION_DAYS * 86400, httponly=True,
                    samesite="lax", secure=request.url.scheme == "https", path="/")


def base_url(request: Request) -> str:
    return os.environ.get("PUBLIC_URL", "").rstrip("/") or \
        f"{request.url.scheme}://{request.headers.get('host', request.url.netloc)}"


async def form(request: Request) -> dict:
    return parse_qs((await request.body()).decode("utf-8"), keep_blank_values=True)


def safe_next(f: dict) -> str:
    n = (f.get("next") or ["/"])[0]
    return n if n.startswith("/") and not n.startswith("//") and not n.startswith("/login") else "/"


# --------------------------------------------------------------------------- #
# Routes: public
# --------------------------------------------------------------------------- #
@app.get("/healthz")
def healthz():
    return {"ok": True, "last_update": state.updated.isoformat() if state.updated else None}


@app.get("/login", response_class=HTMLResponse)
def login_get(request: Request, next: str = "/"):
    if logged_in(request):
        return RedirectResponse("/", 303)
    return HTMLResponse(pages.login_page(nxt=next))


@app.post("/login")
async def login_post(request: Request):
    ip = request.client.host if request.client else "?"
    f = await form(request)
    if auth.limiter.blocked(ip):
        return HTMLResponse(pages.login_page("Too many attempts. Try again in a few minutes."), 429)
    if auth.verify((f.get("password") or [""])[0]):
        auth.limiter.reset(ip)
        resp = RedirectResponse(safe_next(f), 303)
        start_session(resp, request)
        return resp
    auth.limiter.fail(ip)
    return HTMLResponse(pages.login_page("That password is not right.", safe_next(f)), 401)


@app.post("/logout")
def logout():
    resp = RedirectResponse("/login", 303)
    resp.delete_cookie(COOKIE, path="/")
    return resp


@app.get("/{token}/leave.ics")
def feed(token: str):
    if not FEED_TOKEN or not secrets.compare_digest(token, FEED_TOKEN):
        raise HTTPException(404)
    ics = lt.build_ics(state.plans, state.alarm_lead, state.refresh_min,
                       state.wake if state.feed_get_ready else None, state.round_min)
    return Response(ics, media_type="text/calendar; charset=utf-8", headers={"Cache-Control": "no-cache"})


# --------------------------------------------------------------------------- #
# Routes: signed in
# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    if not logged_in(request):
        return RedirectResponse("/login", 303)
    now = datetime.now(state.tz)
    page = pages.dashboard(now=now, items=upcoming_items(now), unmatched=state.unmatched,
                           updated=state.updated, error=state.error, mock=state.mock,
                           feed_url=f"{base_url(request)}/{FEED_TOKEN}/leave.ics")
    return HTMLResponse(page, headers={"Cache-Control": "no-cache"})


@app.post("/refresh")
async def refresh_now(request: Request):
    if not logged_in(request):
        return RedirectResponse("/login", 303)
    await asyncio.to_thread(refresh)
    return RedirectResponse("/", 303)


@app.get("/api/plans.json")
def plans_json(request: Request):
    if not logged_in(request):
        return JSONResponse({"error": "Not signed in"}, 401)
    now = datetime.now(state.tz)
    out = []
    for it in upcoming_items(now):
        p, a = it["plan"], it["adv"]
        out.append({"type": p.duty.profile.name, "title": p.duty.title, "ref": p.duty.ref,
                    "report": p.duty.report.isoformat(), "leave": p.leave.isoformat(),
                    "drive_min": p.drive_min, "drive": lt.fmt_duration(p.drive_min),
                    "start_getting_ready": a["start"].isoformat(),
                    "set_alarm": a["alarm"].isoformat() if a["alarm"] else None})
    return JSONResponse({"updated": state.updated.isoformat() if state.updated else None, "error": state.error,
                         "plans": out,
                         "unmatched": [{"title": u.title, "start": u.start.isoformat()} for u in state.unmatched]})


@app.get("/api/route.json")
async def route_json(request: Request, mode: str = "leave"):
    if not logged_in(request):
        return JSONResponse({"error": "Not signed in"}, 401)
    items = upcoming_items(datetime.now(state.tz))
    if not items:
        return JSONResponse({"error": "No upcoming duty."})
    if state.provider is None:
        return JSONResponse({"error": "Traffic source is not ready yet."})
    try:
        data = await asyncio.to_thread(route_for, items[0]["plan"], "now" if mode == "now" else "leave")
    except Exception as e:
        return JSONResponse({"error": f"Route lookup failed: {e}"})
    return JSONResponse(data)


def settings_context(request: Request, s: dict, errors: list[str] | None) -> str:
    cfg = lt.load_config(CONFIG_PATH)
    key_env = cfg.get("routing", {}).get("api_key_env", "GOOGLE_MAPS_API_KEY")
    key_note = ("A Google Maps key is set on the container." if os.environ.get(key_env)
                else f"No Google Maps key found. Add it as the {key_env} variable on the container.")
    return pages.settings_page(s, errors, env_url=bool(os.environ.get("ROSTER_URL")),
                               has_url=bool(cfg.get("roster", {}).get("url")),
                               key_note=pages.esc(key_note), can_change_pw=auth.can_change,
                               push_key=push.public_key, devices=len(push.subs),
                               feed_url=f"{base_url(request)}/{FEED_TOKEN}/leave.ics")


@app.get("/settings", response_class=HTMLResponse)
def settings_get(request: Request):
    if not logged_in(request):
        return RedirectResponse("/login?next=/settings", 303)
    try:
        s = sf.settings_from_cfg(lt.load_config(CONFIG_PATH))
    except Exception as e:
        return HTMLResponse(f"<p>Could not read the config file: {pages.esc(e)}</p>", status_code=500)
    return HTMLResponse(settings_context(request, s, None), headers={"Cache-Control": "no-cache"})


@app.post("/settings")
async def settings_save(request: Request):
    if not logged_in(request):
        return RedirectResponse("/login?next=/settings", 303)
    f = await form(request)
    stored = lt.load_config(CONFIG_PATH, apply_env=False).get("roster", {}).get("url")
    s, errors = sf.parse_form(f, stored)

    def one(k: str) -> str:
        return (f.get(k) or [""])[0]

    new_pw = one("new_password")
    if new_pw:
        if not auth.can_change:
            errors.append("The password is set through the LEAVETIME_PASSWORD variable. Change it there.")
        elif not auth.verify(one("current_password")):
            errors.append("The current password is not right.")
        elif len(new_pw) < 8:
            errors.append("The new password needs at least 8 characters.")
        elif new_pw != one("new_password2"):
            errors.append("The two new passwords are not the same.")
    if errors:
        return HTMLResponse(settings_context(request, s, errors), status_code=400)

    sf.write_settings(CONFIG_PATH, s)
    if new_pw:
        auth.set_password(new_pw)
    with state.lock:
        state.cache, state.route_cache = {}, {}          # settings changed: recompute everything
    await asyncio.to_thread(refresh)
    resp = RedirectResponse("/", 303)
    if new_pw:
        start_session(resp, request)                      # old sessions stop working, so re-issue ours
    return resp


# --------------------------------------------------------------------------- #
# Installable app + push notifications
# --------------------------------------------------------------------------- #
@app.get("/manifest.webmanifest")
def manifest():
    data = {"name": "Leave for work", "short_name": "Leave", "start_url": "/", "scope": "/",
            "display": "standalone", "background_color": "#0d1824", "theme_color": "#0d1824",
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"}]}
    return Response(json.dumps(data), media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return Response(pages.SW_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/static/{name}")
def static_file(name: str):
    if name not in ("icon-180.png", "icon-192.png", "icon-512.png"):
        raise HTTPException(404)
    return FileResponse(os.path.join(STATIC_DIR, name), media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.post("/api/push/subscribe")
async def push_subscribe(request: Request):
    if not logged_in(request):
        return JSONResponse({"error": "Not signed in"}, 401)
    try:
        sub = (await request.json()).get("subscription", {})
    except ValueError:
        sub = {}
    if not valid_subscription(sub):
        return JSONResponse({"error": "That device could not be registered."}, 400)
    push.add(sub)
    return JSONResponse({"devices": len(push.subs)})


@app.post("/api/push/unsubscribe")
async def push_unsubscribe(request: Request):
    if not logged_in(request):
        return JSONResponse({"error": "Not signed in"}, 401)
    try:
        endpoint = (await request.json()).get("endpoint", "")
    except ValueError:
        endpoint = ""
    push.remove(endpoint)
    return JSONResponse({"devices": len(push.subs)})


@app.post("/api/push/test")
async def push_test(request: Request):
    if not logged_in(request):
        return JSONResponse({"error": "Not signed in"}, 401)
    if not push.subs:
        return JSONResponse({"sent": 0, "error": "no device is turned on yet"})
    result = await asyncio.to_thread(
        push.send_all, {"title": "Leave for work", "body": "Notifications are working on this device.",
                        "tag": "test", "url": "/"}, 300)
    return JSONResponse(result)


@app.get("/{token}/")
def legacy_link(token: str):
    """Old secret-link addresses now just lead to the sign-in page."""
    return RedirectResponse("/", 303)